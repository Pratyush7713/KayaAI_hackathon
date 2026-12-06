"""Combines specialist outputs into an evidence-backed award recommendation."""

from __future__ import annotations

from procureai.agents.base import BaseAgent
from procureai.schemas.common import EvidenceReference, HumanReviewRequest, SourceType
from procureai.schemas.recommendation import (
    RankedVendor,
    RecommendationInput,
    RecommendationOutput,
)
from procureai.schemas.risk import RiskCategory


class RecommendationEngine(BaseAgent[RecommendationInput, RecommendationOutput]):
    name = "RecommendationEngine"
    version = "0.1.0"

    def run_logic(
        self, payload: RecommendationInput
    ) -> tuple[RecommendationOutput, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        evidence: list[EvidenceReference] = []
        missing: list[str] = []
        reviews: list[HumanReviewRequest] = []

        weights = payload.weights
        wsum = sum(weights.values()) or 1.0
        weights = {k: v / wsum for k, v in weights.items()}

        compliance_map = {r.vendor_id: r for r in payload.compliance.reports}
        bid_map = {b.vendor_id: b for b in payload.bid_leveling.leveled_bids}
        qual_map = {s.vendor_id: s for s in payload.prequalification.scorecards}
        risk_map = {r.vendor_id: r for r in payload.delivery_risk.risks}

        vendor_ids = set(compliance_map) | set(bid_map) | set(qual_map) | set(risk_map)
        ranked: list[RankedVendor] = []
        ineligible: list[str] = []

        # Commercial normalization
        known_totals = [
            b.comparable_total
            for b in bid_map.values()
            if b.comparable_total_known and b.comparable_total is not None
        ]
        min_total = min(known_totals) if known_totals else None
        max_total = max(known_totals) if known_totals else None

        risk_score_map = {
            RiskCategory.LOW: 1.0,
            RiskCategory.MEDIUM: 0.7,
            RiskCategory.HIGH: 0.35,
            RiskCategory.CRITICAL: 0.1,
            RiskCategory.INSUFFICIENT_DATA: 0.4,
        }

        for vid in vendor_ids:
            comp = compliance_map.get(vid)
            bid = bid_map.get(vid)
            qual = qual_map.get(vid)
            risk = risk_map.get(vid)
            name = (
                (comp.vendor_name if comp else None)
                or (bid.vendor_name if bid else None)
                or (qual.vendor_name if qual else None)
                or (risk.vendor_name if risk else None)
                or vid
            )

            reasons_for: list[str] = []
            reasons_against: list[str] = []
            eligible = True

            # Technical eligibility is a gate, not just a score
            if comp is None or not comp.eligible:
                eligible = False
                reasons_against.append("Not technically eligible / compliance incomplete")
                ineligible.append(vid)
                technical_score = 0.0
            else:
                technical_score = 1.0
                reasons_for.append("Technically compliant on evidenced mandatory parameters")

            if qual is not None and not qual.eligible_to_bid:
                eligible = False
                reasons_against.append(f"Prequalification status: {qual.overall_status.value}")
                if vid not in ineligible:
                    ineligible.append(vid)

            if bid is None or not bid.comparable_total_known:
                commercial_score = 0.4
                reasons_against.append("Comparable commercial total incomplete")
                missing.append(f"{name}: incomplete commercial leveling")
            elif min_total is not None and max_total is not None and bid.comparable_total is not None:
                if max_total == min_total:
                    commercial_score = 1.0
                else:
                    # lower cost => higher score
                    commercial_score = 1.0 - (bid.comparable_total - min_total) / (max_total - min_total)
                reasons_for.append(f"Comparable total {bid.currency} {bid.comparable_total}")
            else:
                commercial_score = 0.5

            if risk is None:
                delivery_score = 0.4
                missing.append(f"{name}: delivery risk not assessed")
            else:
                delivery_score = risk_score_map.get(risk.risk_category, 0.4)
                if risk.risk_category in {RiskCategory.HIGH, RiskCategory.CRITICAL}:
                    reasons_against.append(f"Delivery risk: {risk.risk_category.value}")
                elif risk.risk_category == RiskCategory.LOW:
                    reasons_for.append("Low apparent delivery risk")

            qualification_score = (qual.score / 100.0) if qual else 0.4

            overall = (
                weights.get("technical", 0.4) * technical_score
                + weights.get("commercial", 0.3) * commercial_score
                + weights.get("delivery", 0.2) * delivery_score
                + weights.get("qualification", 0.1) * qualification_score
            )

            vendor_evidence: list[EvidenceReference] = []
            if bid:
                vendor_evidence.extend(bid.evidence)
            if risk:
                vendor_evidence.extend(risk.evidence)

            ranked.append(
                RankedVendor(
                    rank=0,
                    vendor_id=vid,
                    vendor_name=name,
                    eligible=eligible,
                    overall_score=round(overall * 100, 2),
                    technical_score=round(technical_score * 100, 2),
                    commercial_score=round(commercial_score * 100, 2),
                    delivery_score=round(delivery_score * 100, 2),
                    qualification_score=round(qualification_score * 100, 2),
                    comparable_total=bid.comparable_total if bid else None,
                    currency=bid.currency if bid else None,
                    reasons_for=reasons_for,
                    reasons_against=reasons_against,
                    evidence=vendor_evidence,
                )
            )
            evidence.extend(vendor_evidence)

        # Sort: eligible first, then score
        ranked.sort(key=lambda r: (not r.eligible, -r.overall_score))
        for i, r in enumerate(ranked, start=1):
            r.rank = i

        recommended = next((r for r in ranked if r.eligible), None)
        if recommended is None:
            reviews.append(
                HumanReviewRequest(
                    reason="No fully eligible vendor after combining specialist outputs",
                    severity="critical",
                    suggested_action="Clarify deviations, missing costs or invite more vendors",
                )
            )

        evidence.append(
            EvidenceReference(
                source_type=SourceType.CALCULATION,
                notes="Weighted recommendation with technical eligibility gate",
            )
        )

        conf = 0.85 if recommended else 0.35
        if missing:
            conf *= 0.9

        summary = (
            f"Recommended: {recommended.vendor_name} (score {recommended.overall_score})"
            if recommended
            else "No recommendation — human decision required"
        )

        output = RecommendationOutput(
            ranked_vendors=ranked,
            recommended_vendor_id=recommended.vendor_id if recommended else None,
            recommended_vendor_name=recommended.vendor_name if recommended else None,
            ineligible_vendor_ids=sorted(set(ineligible)),
            missing_information=sorted(set(missing)),
            summary=summary,
            evidence=evidence,
            human_approval_required=True,
            details={"weights": weights},
        )
        return output, evidence, sorted(set(missing)), reviews, conf
