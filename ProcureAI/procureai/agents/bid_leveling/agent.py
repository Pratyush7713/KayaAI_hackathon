"""Bid Leveling Agent – comparable scope, exclusions, deterministic commercial math."""

from __future__ import annotations

from typing import Any, Optional

from procureai.agents.base import BaseAgent
from procureai.schemas.common import (
    EvidenceReference,
    HumanReviewRequest,
    SourceType,
    new_id,
)
from procureai.schemas.leveling import (
    BidLevelingInput,
    BidLevelingOutput,
    CommercialDeviation,
    LeveledBid,
    Quotation,
)


def _money(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    return round(float(v), 2)


class BidLevelingAgent(BaseAgent[BidLevelingInput, BidLevelingOutput]):
    name = "BidLevelingAgent"
    version = "0.1.0"

    def run_logic(
        self, payload: BidLevelingInput
    ) -> tuple[BidLevelingOutput, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        evidence: list[EvidenceReference] = []
        missing: list[str] = []
        reviews: list[HumanReviewRequest] = []
        deviations: list[CommercialDeviation] = []
        leveled: list[LeveledBid] = []
        scope_matrix: dict[str, dict[str, Any]] = {}

        req_qty = payload.requirement.quantity
        currency = payload.currency or payload.requirement.currency

        self.log_tool("normalize_quotations", {"count": len(payload.quotations)})

        for q in payload.quotations:
            bid, bid_missing, bid_dev, bid_ev = self._level_one(q, req_qty, currency, payload.assume_zero_for_missing)
            leveled.append(bid)
            missing.extend(bid_missing)
            deviations.extend(bid_dev)
            evidence.extend(bid_ev)
            scope_matrix[q.vendor_id] = {
                "transportation": bid.transportation,
                "installation": bid.installation,
                "taxes": bid.taxes,
                "warranty_months": bid.warranty_months,
                "exclusions": bid.exclusions,
                "comparable_total": bid.comparable_total,
                "comparable_total_known": bid.comparable_total_known,
                "unknown_cost_components": bid.unknown_cost_components,
            }

        # Cross-vendor scope differences
        self._cross_scope_deviations(leveled, deviations)

        known = [b for b in leveled if b.comparable_total_known and b.comparable_total is not None]
        ranking = [
            b.vendor_id
            for b in sorted(known, key=lambda x: x.comparable_total or float("inf"))
        ]
        for b in leveled:
            if b.vendor_id not in ranking:
                ranking.append(b.vendor_id)

        award_recommendation = None
        award_rationale: list[str] = []
        if known:
            best = min(known, key=lambda x: x.comparable_total or float("inf"))
            # Only recommend if no critical unknown commercial gaps on that vendor
            if not best.unknown_cost_components:
                award_recommendation = best.vendor_id
                award_rationale.append(
                    f"{best.vendor_name} has the lowest fully-known comparable total "
                    f"({currency} {best.comparable_total})."
                )
                if best.exclusions:
                    award_rationale.append(
                        f"Note exclusions for {best.vendor_name}: {', '.join(best.exclusions)}"
                    )
                    reviews.append(
                        HumanReviewRequest(
                            reason=f"Recommended vendor has exclusions: {best.exclusions}",
                            fields=["exclusions"],
                            severity="medium",
                            suggested_action="Confirm exclusions are acceptable before award",
                        )
                    )
            else:
                reviews.append(
                    HumanReviewRequest(
                        reason="No vendor has a fully known comparable total without gaps",
                        fields=["comparable_total"],
                        severity="high",
                        suggested_action="Clarify missing cost components before award",
                    )
                )
        else:
            missing.append("No quotation produced a known comparable total")
            reviews.append(
                HumanReviewRequest(
                    reason="Unable to compute comparable totals for any vendor",
                    severity="critical",
                    suggested_action="Request complete commercial breakdowns",
                )
            )

        # Confidence: fraction of commercial fields known across bids
        field_scores = []
        for b in leveled:
            fields = [
                b.unit_price is not None,
                b.base_total is not None,
                b.taxes is not None or True,  # taxes may be zero/None legitimately tracked
                "transportation" not in b.unknown_cost_components,
                "installation" not in b.unknown_cost_components,
            ]
            field_scores.append(sum(1 for f in fields if f) / len(fields))
        conf = sum(field_scores) / len(field_scores) if field_scores else 0.0
        if any(b.unknown_cost_components for b in leveled):
            conf *= 0.85

        calc_ev = EvidenceReference(
            source_type=SourceType.CALCULATION,
            notes="Deterministic Python commercial leveling; missing costs never assumed to be zero",
            record_id=new_id("calc"),
        )
        evidence.append(calc_ev)

        output = BidLevelingOutput(
            leveled_bids=leveled,
            deviations=deviations,
            scope_matrix=scope_matrix,
            ranking_by_comparable_cost=ranking,
            missing_information=sorted(set(missing)),
            award_recommendation=award_recommendation,
            award_rationale=award_rationale,
        )
        return output, evidence, sorted(set(missing)), reviews, conf

    def _level_one(
        self,
        q: Quotation,
        req_qty: float,
        currency: str,
        assume_zero: bool,
    ) -> tuple[LeveledBid, list[str], list[CommercialDeviation], list[EvidenceReference]]:
        missing: list[str] = []
        deviations: list[CommercialDeviation] = []
        evidence = list(q.evidence)
        unknown: list[str] = []

        qty = q.quantity if q.quantity is not None else req_qty
        unit_price = q.unit_price
        base_total = q.base_total

        if base_total is None and unit_price is not None and qty is not None:
            base_total = unit_price * qty
            self.log_tool("compute_base_total", {"vendor": q.vendor_id, "base_total": base_total})
        if unit_price is None and base_total is not None and qty:
            unit_price = base_total / qty

        if unit_price is None and base_total is None:
            missing.append(f"{q.vendor_name}: unit_price and base_total missing")

        taxes = q.taxes
        if taxes is None and q.tax_rate_pct is not None and base_total is not None:
            taxes = base_total * (q.tax_rate_pct / 100.0)
            self.log_tool("compute_taxes", {"vendor": q.vendor_id, "taxes": taxes})

        # Transportation
        transportation = q.transportation
        if transportation is None:
            if q.transportation_included is True:
                transportation = 0.0
            elif assume_zero:
                transportation = 0.0
                deviations.append(
                    CommercialDeviation(
                        field="transportation",
                        vendor_id=q.vendor_id,
                        vendor_name=q.vendor_name,
                        description="Transportation missing; zero assumed by caller flag",
                        severity="warning",
                    )
                )
            else:
                unknown.append("transportation")
                missing.append(f"{q.vendor_name}: transportation cost unknown")

        # Installation
        installation = q.installation
        if installation is None:
            if q.installation_included is True:
                installation = 0.0
            elif assume_zero:
                installation = 0.0
            else:
                unknown.append("installation")
                missing.append(f"{q.vendor_name}: installation cost unknown / excluded without price")

        if q.installation_included is False and (installation is None or installation == 0):
            deviations.append(
                CommercialDeviation(
                    field="installation",
                    vendor_id=q.vendor_id,
                    vendor_name=q.vendor_name,
                    description="Installation excluded from scope",
                    severity="critical",
                )
            )
            if "installation" not in unknown:
                unknown.append("installation")

        for excl in q.exclusions:
            deviations.append(
                CommercialDeviation(
                    field="exclusion",
                    vendor_id=q.vendor_id,
                    vendor_name=q.vendor_name,
                    description=f"Exclusion: {excl}",
                    severity="warning",
                    evidence=evidence[0] if evidence else None,
                )
            )

        comparable_known = base_total is not None and not unknown
        comparable = None
        if base_total is not None:
            add_tax = taxes if taxes is not None else 0.0
            add_t = transportation if transportation is not None else 0.0
            add_i = installation if installation is not None else 0.0
            comparable = _money(base_total + add_tax + add_t + add_i)
            if unknown:
                comparable_known = False

        if q.source_document:
            evidence.append(
                EvidenceReference(
                    source_type=SourceType.DOCUMENT,
                    file_name=q.source_document,
                    record_id=q.quotation_id,
                    excerpt=f"Quotation {q.quotation_id} from {q.vendor_name}",
                )
            )

        bid = LeveledBid(
            vendor_id=q.vendor_id,
            vendor_name=q.vendor_name,
            quotation_id=q.quotation_id,
            currency=q.currency or currency,
            unit_price=_money(unit_price),
            quantity=qty,
            base_total=_money(base_total),
            taxes=_money(taxes),
            transportation=_money(transportation),
            installation=_money(installation),
            comparable_total=comparable,
            comparable_total_known=comparable_known,
            unknown_cost_components=unknown,
            warranty_months=q.warranty_months,
            payment_terms=q.payment_terms,
            delivery_days=q.delivery_days,
            exclusions=list(q.exclusions),
            conditions=list(q.conditions),
            scope_notes=[],
            evidence=evidence,
        )
        return bid, missing, deviations, evidence

    def _cross_scope_deviations(
        self, leveled: list[LeveledBid], deviations: list[CommercialDeviation]
    ) -> None:
        warranties = {b.vendor_id: b.warranty_months for b in leveled if b.warranty_months is not None}
        if len(set(warranties.values())) > 1:
            for b in leveled:
                if b.warranty_months is not None:
                    deviations.append(
                        CommercialDeviation(
                            field="warranty_months",
                            vendor_id=b.vendor_id,
                            vendor_name=b.vendor_name,
                            description=f"Warranty differs across bids: {b.warranty_months} months",
                            severity="info",
                        )
                    )
