"""Load synthetic demo scenario (100 electrical switches)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from procureai.config import get_settings
from procureai.schemas.compliance import OfferedParameter, VendorSubmittal
from procureai.schemas.common import EvidenceReference
from procureai.schemas.leveling import Quotation
from procureai.schemas.requirement import ProcurementRequirement, SpecParameter, SpecValue


def _sample_root() -> Path:
    return get_settings().sample_data_dir


def load_requirement() -> ProcurementRequirement:
    path = _sample_root() / "requirements" / "switch_req.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    specs: dict[str, SpecParameter] = {}
    for key, sp in raw.get("specifications", {}).items():
        val = sp["value"]
        specs[key] = SpecParameter(
            name=sp.get("name", key),
            display_name=sp.get("display_name"),
            value=SpecValue(**val),
            comparison_rule=sp.get("comparison_rule", "exact"),
            tolerance=sp.get("tolerance"),
            mandatory=sp.get("mandatory", True),
        )
    raw["specifications"] = specs
    return ProcurementRequirement.model_validate(raw)


def load_quotations() -> list[Quotation]:
    qdir = _sample_root() / "quotations"
    quotes: list[Quotation] = []
    for path in sorted(qdir.glob("quo_*.json")):
        quotes.append(Quotation.model_validate(json.loads(path.read_text(encoding="utf-8"))))
    return quotes


def load_submittals() -> list[VendorSubmittal]:
    path = _sample_root() / "datasheets" / "submittals.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    out: list[VendorSubmittal] = []
    for row in rows:
        params: dict[str, OfferedParameter] = {}
        for k, v in row.get("offered_parameters", {}).items():
            ev = None
            if v.get("evidence"):
                ev = EvidenceReference.model_validate(v["evidence"])
            params[k] = OfferedParameter(
                name=v.get("name", k),
                value=v.get("value"),
                unit=v.get("unit"),
                raw_text=v.get("raw_text"),
                evidence=ev,
            )
        out.append(
            VendorSubmittal(
                vendor_id=row["vendor_id"],
                vendor_name=row["vendor_name"],
                quotation_id=row.get("quotation_id"),
                product_model=row.get("product_model"),
                offered_parameters=params,
                certifications=row.get("certifications", []),
                source_document=row.get("source_document"),
            )
        )
    return out


def load_demo_bundle() -> dict[str, Any]:
    return {
        "requirement": load_requirement(),
        "quotations": load_quotations(),
        "submittals": load_submittals(),
        "historical_lead_times": {
            "VEN-ALPHA": [18, 21, 19, 22],
            "VEN-BETA": [40, 48, 42],
            "VEN-EPSILON": [20, 24, 23],
        },
    }
