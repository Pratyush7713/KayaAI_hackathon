"""Extract structured procurement requirements from text specs (regex + optional LLM)."""

from __future__ import annotations

import re
from typing import Optional

from procureai.document_processing.parser import DocumentParser, find_param_in_text
from procureai.llm.provider import get_llm_provider
from procureai.schemas.common import EvidenceReference, SourceType
from procureai.schemas.requirement import ProcurementRequirement, SpecParameter, SpecValue


PARAM_PATTERNS = {
    "voltage": [r"(?:rated\s+)?(?:operational\s+)?voltage[^0-9]{0,20}(\d+(?:\.\d+)?)\s*(V|volts?)"],
    "current_rating": [r"(?:rated\s+)?current[^0-9]{0,20}(\d+(?:\.\d+)?)\s*(A|amps?)"],
    "poles": [r"(?:number\s+of\s+)?poles?[^0-9]{0,20}(\d+)\s*(P)?"],
    "breaking_capacity": [
        r"(?:breaking\s+capacity|Icu)[^0-9]{0,30}(?:minimum\s+)?(\d+(?:\.\d+)?)\s*(kA)"
    ],
}

QTY_PATTERNS = [r"Quantity:\s*(\d+)", r"(\d+)\s*units"]
DEADLINE_PATTERNS = [r"within\s+(\d+)\s*days", r"delivery[^0-9]{0,20}(\d+)\s*days"]


def extract_requirement_from_file(path: str, product_hint: Optional[str] = None) -> ProcurementRequirement:
    parsed = DocumentParser().parse(path)
    text = parsed.full_text
    specs: dict[str, SpecParameter] = {}

    for name, patterns in PARAM_PATTERNS.items():
        hit = find_param_in_text(text, patterns)
        if not hit:
            continue
        raw, value = hit
        unit = None
        m = re.search(patterns[0], text, re.IGNORECASE)
        if m and m.lastindex and m.lastindex >= 2:
            unit = m.group(2)
            value = m.group(1)
        num: float | int | str
        try:
            num = int(float(value)) if float(value).is_integer() else float(value)
        except ValueError:
            num = value
        page = next((p.page for p in parsed.pages if raw.split()[0].lower() in p.text.lower()), 1)
        ev = parsed.evidence(page=page, excerpt=raw, section=name)
        rule = "min" if name == "breaking_capacity" else "exact"
        specs[name] = SpecParameter(
            name=name,
            value=SpecValue(
                value=num,
                unit=unit if unit and unit.lower() not in {"p"} else ("kA" if name == "breaking_capacity" else unit),
                raw_text=raw,
                evidence=ev,
                extraction_confidence=0.9,
                validated=False,
            ),
            comparison_rule=rule,
            mandatory=True,
        )

    qty = 1.0
    for pat in QTY_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            qty = float(m.group(1))
            break

    deadline = None
    for pat in DEADLINE_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            deadline = int(m.group(1))
            break

    # Optional LLM enrichment. The model may only propose values for parameters the
    # regex pass missed, and a proposal is kept only when the source text it quotes
    # really appears in the document. Kept values are marked unvalidated, low confidence.
    llm = get_llm_provider()
    if llm.name == "ollama" and llm.available() and len(specs) < len(PARAM_PATTERNS):
        try:
            proposed = llm.generate_json(
                "From the specification below, extract these parameters: "
                + ", ".join(k for k in PARAM_PATTERNS if k not in specs)
                + '. Return JSON: {"<name>": {"value": number, "unit": str, "quote": "<exact text copied from the document>"}}. '
                "Use null when the document does not state it. Do not invent.\n\n"
                + text[:4000]
            )
        except Exception:  # model failure must never block extraction
            proposed = {}
        for name, item in (proposed or {}).items():
            if name not in PARAM_PATTERNS or name in specs or not isinstance(item, dict):
                continue
            quote = str(item.get("quote") or "").strip()
            if not quote or item.get("value") is None or quote.lower() not in text.lower():
                continue  # unverifiable: discard rather than guess
            page = next((pg.page for pg in parsed.pages if quote.lower() in pg.text.lower()), 1)
            specs[name] = SpecParameter(
                name=name,
                value=SpecValue(
                    value=item.get("value"),
                    unit=item.get("unit"),
                    raw_text=quote,
                    evidence=parsed.evidence(page=page, excerpt=quote, section=name),
                    extraction_confidence=0.6,
                    validated=False,
                ),
                comparison_rule="min" if name == "breaking_capacity" else "exact",
                mandatory=True,
            )

    product, category = _find_product(text)
    location = _first_group(text, LOCATION_PATTERNS)
    certs = sorted(set(m.group(0).replace("  ", " ") for m in re.finditer(CERT_PATTERN, text)))

    uncertain = any(not sp.value.validated for sp in specs.values()) or not specs or product is None
    return ProcurementRequirement(
        product=product_hint or product or "Unspecified product (confirm)",
        product_category=category,
        quantity=qty,
        unit="units",
        specifications=specs,
        required_certifications=certs,
        delivery_deadline_days=deadline,
        delivery_location=location,
        human_confirmation_required=uncertain,
        evidence=[
            EvidenceReference(
                source_type=SourceType.DOCUMENT,
                document_id=parsed.document_id,
                file_name=parsed.file_name,
                page=1,
                excerpt=text[:240],
            )
        ],
        source_documents=[parsed.file_path],
    )


PRODUCT_PATTERNS = [
    r"^\s*(?:Package|Product|Item|Equipment|Description|Subject)\s*[:\-–]\s*(.+)$",
]
LOCATION_PATTERNS = [r"Delivery\s+(?:location|address|to)\s*[:\-–]\s*(.+)$", r"Ship\s+to\s*[:\-–]\s*(.+)$"]
CERT_PATTERN = r"\b(?:IEC|IS|EN|UL|BS|IEEE)\s?\d{2,6}(?:[-:]\d+)*\b"

# Category is only assigned from keywords that appear in the document itself.
CATEGORY_KEYWORDS = [
    ("mccb", "electrical switch"), ("mcb", "electrical switch"), ("switch", "electrical switch"),
    ("circuit breaker", "circuit breaker"), ("acb", "circuit breaker"), ("ups", "ups"), ("cable", "cable"),
    ("transformer", "transformer"), ("distribution board", "distribution board"), ("panel", "panel"),
]


def _first_group(text: str, patterns: list[str]) -> Optional[str]:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1).strip().rstrip(".")
    return None


def _find_product(text: str) -> tuple[Optional[str], Optional[str]]:
    product = _first_group(text, PRODUCT_PATTERNS)
    haystack = (product or text).lower()
    category = next((c for k, c in CATEGORY_KEYWORDS if re.search(rf"\b{re.escape(k)}\b", haystack)), None)
    return product, category
