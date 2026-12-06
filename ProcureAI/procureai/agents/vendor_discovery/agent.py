"""Vendor & Product Discovery – local catalog first; never invent companies or models."""

from __future__ import annotations

import re

import json
from pathlib import Path
from typing import Any, Optional

from procureai.agents.base import BaseAgent
from procureai.config import get_settings
from procureai.schemas.common import EvidenceReference, HumanReviewRequest, SourceType, utc_now
from procureai.schemas.discovery import (
    MatchLevel,
    ProductMatch,
    ProductProfile,
    VendorDiscoveryInput,
    VendorDiscoveryOutput,
    VendorProfile,
)


class VendorDiscoveryAgent(BaseAgent[VendorDiscoveryInput, VendorDiscoveryOutput]):
    name = "VendorDiscoveryAgent"
    version = "0.1.0"

    def run_logic(
        self, payload: VendorDiscoveryInput
    ) -> tuple[VendorDiscoveryOutput, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        settings = get_settings()
        evidence: list[EvidenceReference] = []
        missing: list[str] = []
        reviews: list[HumanReviewRequest] = []
        limitations: list[str] = []

        mode = payload.mode
        if settings.offline_mode or mode == "offline":
            mode = "offline"
            limitations.append(
                "Offline/private mode: search limited to local vendor database and catalogues. "
                "No live internet search was performed."
            )
        else:
            limitations.append(
                "Online discovery is limited to explicitly allow-listed public sources; "
                "results still require source URLs."
            )

        vendors_raw, products_raw, catalog_path = self._load_local_catalog()
        self.log_tool("load_local_catalog", {"path": str(catalog_path), "vendors": len(vendors_raw)})

        evidence.append(
            EvidenceReference(
                source_type=SourceType.DATABASE,
                file_name=catalog_path.name,
                record_id="vendor_catalog",
                excerpt="Local curated vendor/product catalogue (public/synthetic sample data)",
                notes="Dataset documented in data/sample/vendors/DATASET.md",
            )
        )

        category = (payload.requirement.product_category or payload.requirement.product or "").lower()
        keywords = self._keywords(payload)

        matched_vendors: list[VendorProfile] = []
        seen_names: set[str] = set()
        duplicates = 0

        for row in vendors_raw:
            name = row.get("company_name", "").strip()
            if not name:
                continue
            key = name.lower()
            if key in seen_names:
                duplicates += 1
                continue
            cats = [c.lower() for c in row.get("categories", [])]
            if keywords and not self._matches_keywords(name, cats, keywords, category):
                continue
            seen_names.add(key)
            src = EvidenceReference(
                source_type=SourceType.DATABASE,
                file_name=catalog_path.name,
                record_id=row.get("vendor_id"),
                url=row.get("website"),
                page_title=name,
                retrieved_at=utc_now(),
                excerpt=row.get("source_note"),
            )
            evidence.append(src)
            matched_vendors.append(
                VendorProfile(
                    vendor_id=row.get("vendor_id") or f"VEN-{len(matched_vendors)+1}",
                    company_name=name,
                    website=row.get("website"),
                    role=row.get("role", "unknown"),
                    categories=row.get("categories", []),
                    location=row.get("location"),
                    country=row.get("country"),
                    contact_email=row.get("contact_email"),
                    contact_phone=row.get("contact_phone"),
                    certifications=row.get("certifications", []),
                    verification_status="local_db",
                    sources=[src],
                )
            )
            if len(matched_vendors) >= payload.max_results:
                break

        if mode == "online":
            # Intentional: do not scrape inventively. Only enrich from catalog URLs already present.
            limitations.append(
                "Online enrichment skipped for safety: only catalog-sourced vendors returned. "
                "Amber may supply additional verified URLs."
            )

        vendor_ids = {v.vendor_id for v in matched_vendors}
        products: list[ProductProfile] = []
        for row in products_raw:
            if row.get("vendor_id") not in vendor_ids and matched_vendors:
                # still include products tied to matched vendors only
                continue
            if row.get("vendor_id") not in vendor_ids:
                continue
            src = EvidenceReference(
                source_type=SourceType.DATABASE,
                file_name=catalog_path.name,
                record_id=row.get("product_id"),
                excerpt=row.get("source_note"),
            )
            evidence.append(src)
            products.append(
                ProductProfile(
                    product_id=row.get("product_id") or f"PRD-{len(products)+1}",
                    vendor_id=row["vendor_id"],
                    manufacturer=row.get("manufacturer"),
                    model_number=row["model_number"],
                    product_name=row["product_name"],
                    category=row.get("category"),
                    specifications=row.get("specifications", {}),
                    certifications=row.get("certifications", []),
                    datasheet_ref=row.get("datasheet_ref"),
                    sources=[src],
                )
            )

        product_matches: list[ProductMatch] = []
        if payload.include_product_alternatives:
            product_matches = self._match_products(payload, products)
            self.log_tool("match_products", {"matches": len(product_matches)})

        if not matched_vendors:
            missing.append("No vendors found in local catalogue for this product category")
            reviews.append(
                HumanReviewRequest(
                    reason="Local catalogue returned zero vendors",
                    severity="high",
                    suggested_action="Import additional verified supplier records or enable curated online sources",
                )
            )

        conf = 0.9 if matched_vendors else 0.2
        if mode == "offline":
            conf = min(conf, 0.88)  # honest about limited search scope

        output = VendorDiscoveryOutput(
            search_mode=mode,  # type: ignore[arg-type]
            vendors=matched_vendors,
            products=products,
            product_matches=product_matches,
            duplicates_removed=duplicates,
            limitations=limitations,
            missing_information=missing,
        )
        return output, evidence, missing, reviews, conf

    def _load_local_catalog(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Path]:
        path = get_settings().sample_data_dir / "vendors" / "catalog.json"
        if not path.exists():
            return [], [], path
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("vendors", []), data.get("products", []), path

    def _keywords(self, payload: VendorDiscoveryInput) -> list[str]:
        req = payload.requirement
        words = []
        for part in [req.product, req.product_category]:
            if part:
                words.extend(part.lower().replace("-", " ").split())
        return [w for w in words if len(w) > 2]

    def _matches_keywords(
        self, name: str, cats: list[str], keywords: list[str], category: str
    ) -> bool:
        # Match against the vendor's own name and categories only. (Including the requested
        # category in the haystack made every vendor match every request.) Whole-word prefix
        # match, so "ups" does not hit "supplies".
        blob = " ".join([name.lower(), " ".join(cats)])
        return any(re.search(rf"\b{re.escape(k)}", blob) for k in keywords) or any(
            category and category in c for c in cats
        )

    def _match_products(
        self, payload: VendorDiscoveryInput, products: list[ProductProfile]
    ) -> list[ProductMatch]:
        matches: list[ProductMatch] = []
        req_specs = {
            k: (p.value.value, p.value.unit, p.comparison_rule, p.mandatory)
            for k, p in payload.requirement.specifications.items()
        }
        for product in products:
            matched_params: list[str] = []
            shortfalls: list[str] = []
            for key, (rval, runit, rule, mandatory) in req_specs.items():
                oval = product.specifications.get(key)
                if oval is None and key in product.specifications:
                    oval = product.specifications[key]
                # also allow nested {"value": ...}
                if isinstance(oval, dict):
                    oval = oval.get("value")
                if oval is None:
                    if mandatory:
                        shortfalls.append(f"missing {key}")
                    continue
                ok = self._values_compatible(rval, oval, rule)
                if ok:
                    matched_params.append(key)
                else:
                    shortfalls.append(f"{key}: required {rval}, product {oval}")

            if not shortfalls:
                level = MatchLevel.EQUIVALENT
                explanation = "All mandatory compared parameters match catalog evidence."
            elif matched_params and shortfalls:
                level = MatchLevel.PARTIAL
                explanation = "Some parameters match; shortfalls listed from catalog values only."
            else:
                level = MatchLevel.UNSUITABLE
                explanation = "Does not meet mandatory parameters based on catalog evidence."

            if payload.unavailable_model and product.model_number == payload.unavailable_model:
                explanation = f"Alternative to unavailable model {payload.unavailable_model}. " + explanation

            matches.append(
                ProductMatch(
                    product=product,
                    match_level=level,
                    matched_parameters=matched_params,
                    shortfalls=shortfalls,
                    explanation=explanation,
                    evidence=product.sources,
                )
            )
        # Prefer equivalent then partial
        order = {MatchLevel.EQUIVALENT: 0, MatchLevel.PARTIAL: 1, MatchLevel.UNKNOWN: 2, MatchLevel.UNSUITABLE: 3}
        matches.sort(key=lambda m: (order[m.match_level], m.product.model_number))
        return matches

    def _values_compatible(self, required: Any, offered: Any, rule: str) -> bool:
        def to_f(v: Any) -> Optional[float]:
            try:
                return float(str(v).replace(",", "").split()[0])
            except Exception:
                return None

        if rule == "min":
            rf, of = to_f(required), to_f(offered)
            return rf is not None and of is not None and of >= rf
        if rule == "max":
            rf, of = to_f(required), to_f(offered)
            return rf is not None and of is not None and of <= rf
        rf, of = to_f(required), to_f(offered)
        if rf is not None and of is not None:
            return abs(rf - of) < 1e-9
        return str(required).strip().lower() == str(offered).strip().lower()
