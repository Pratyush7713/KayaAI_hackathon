"""Schedule & Delivery Risk Agent – transparent rules + honest lead-time ranges."""

from __future__ import annotations

from statistics import mean
from typing import Optional

from procureai.agents.base import BaseAgent
from procureai.schemas.common import EvidenceReference, HumanReviewRequest, SourceType
from procureai.schemas.risk import (
    DeliveryRiskInput,
    DeliveryRiskOutput,
    LeadTimeEstimate,
    RiskCategory,
    RiskItem,
)


class DeliveryRiskAgent(BaseAgent[DeliveryRiskInput, DeliveryRiskOutput]):
    name = "DeliveryRiskAgent"
    version = "0.1.0"

    def run_logic(
        self, payload: DeliveryRiskInput
    ) -> tuple[DeliveryRiskOutput, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        evidence: list[EvidenceReference] = []
        missing: list[str] = []
        reviews: list[HumanReviewRequest] = []
        risks: list[RiskItem] = []

        required_days = payload.requirement.delivery_deadline_days
        required_date = payload.requirement.required_on_site_date
        critical = any(s.is_critical for s in payload.schedule_items) or True  # electrical often critical

        self.log_tool("assess_delivery_risk", {"quotations": len(payload.quotations)})

        for q in payload.quotations:
            promised = q.delivery_days
            hist = payload.historical_lead_times.get(q.vendor_id, [])
            lead = self._lead_time_estimate(promised, hist, q.vendor_id)
            if lead.evidence:
                evidence.extend(lead.evidence)

            if promised is None and not hist:
                category = RiskCategory.INSUFFICIENT_DATA
                explanation = "No promised delivery days and no historical lead times"
                missing.append(f"{q.vendor_name}: delivery commitment missing")
                actions = ["Request firm delivery commitment before award"]
                reviews.append(
                    HumanReviewRequest(
                        reason=explanation,
                        fields=["delivery_days"],
                        severity="high",
                        suggested_action=actions[0],
                    )
                )
                schedule_impact = "Unknown — cannot assess schedule impact"
            elif required_days is None and required_date is None:
                category = RiskCategory.INSUFFICIENT_DATA
                explanation = "Project required delivery date/days not specified"
                missing.append("requirement.delivery_deadline_days missing")
                actions = ["Confirm required-on-site date with project controls"]
                schedule_impact = "Cannot compare against project need"
            else:
                compare_to = required_days
                high = lead.expected_days_high if lead.expected_days_high is not None else promised
                low = lead.expected_days_low if lead.expected_days_low is not None else promised
                assert high is not None and low is not None and compare_to is not None
                slack = compare_to - high
                if high > compare_to:
                    overrun = high - compare_to
                    if overrun >= 14 or (critical and overrun >= 7):
                        category = RiskCategory.CRITICAL
                    else:
                        category = RiskCategory.HIGH
                    explanation = (
                        f"Upper lead-time estimate {high} days exceeds required {compare_to} days"
                    )
                    schedule_impact = f"Potential delay of ~{overrun} days on critical procurement"
                    actions = [
                        "Negotiate expedited manufacturing/shipping",
                        "Identify alternate compliant vendor with shorter lead time",
                        "Update project schedule contingency",
                    ]
                elif compare_to - low <= 5:
                    category = RiskCategory.MEDIUM
                    explanation = f"Delivery window {low}-{high} days is tight vs required {compare_to}"
                    schedule_impact = "Limited float; monitor manufacturing milestones"
                    actions = ["Require weekly manufacturing updates", "Pre-book logistics"]
                else:
                    category = RiskCategory.LOW
                    explanation = f"Delivery window {low}-{high} days within required {compare_to} (slack {slack} days)"
                    schedule_impact = "No apparent schedule conflict from quoted lead time"
                    actions = ["Track order acknowledgment and ex-works date"]

                if q.source_document:
                    evidence.append(
                        EvidenceReference(
                            source_type=SourceType.DOCUMENT,
                            file_name=q.source_document,
                            record_id=q.quotation_id,
                            excerpt=f"Promised delivery: {promised} days" if promised else None,
                        )
                    )

            risks.append(
                RiskItem(
                    vendor_id=q.vendor_id,
                    vendor_name=q.vendor_name,
                    quotation_id=q.quotation_id,
                    promised_delivery_days=promised,
                    required_delivery_days=required_days,
                    required_on_site_date=required_date,
                    risk_category=category,
                    schedule_impact=schedule_impact,
                    critical_path_item=critical,
                    lead_time=lead,
                    recommended_actions=actions,
                    explanation=explanation,
                    evidence=list(q.evidence),
                )
            )

        severity_order = {
            RiskCategory.CRITICAL: 0,
            RiskCategory.HIGH: 1,
            RiskCategory.MEDIUM: 2,
            RiskCategory.LOW: 3,
            RiskCategory.INSUFFICIENT_DATA: 4,
        }
        ranked = [
            r.vendor_id
            for r in sorted(risks, key=lambda x: severity_order[x.risk_category])
        ]
        critical_items = [
            r.vendor_id
            for r in risks
            if r.risk_category in {RiskCategory.CRITICAL, RiskCategory.HIGH}
        ]

        known = sum(
            1 for r in risks if r.risk_category != RiskCategory.INSUFFICIENT_DATA
        )
        conf = known / max(1, len(risks))

        summary = (
            f"{len(critical_items)} high/critical delivery risks of {len(risks)} vendors. "
            "Lead times reported as ranges; single-point guesses avoided."
        )
        calc_ev = EvidenceReference(
            source_type=SourceType.CALCULATION,
            notes="Rule-based delivery risk using promised days and optional historical ranges",
        )
        evidence.append(calc_ev)

        output = DeliveryRiskOutput(
            risks=risks,
            ranked_by_severity=ranked,
            critical_items=critical_items,
            summary=summary,
        )
        return output, evidence, sorted(set(missing)), reviews, conf

    def _lead_time_estimate(
        self, promised: Optional[int], hist: list[int], vendor_id: str
    ) -> LeadTimeEstimate:
        drivers: list[str] = []
        evidence: list[EvidenceReference] = []
        if hist:
            low = int(min(hist))
            high = int(max(hist))
            drivers.append(f"Historical deliveries n={len(hist)} mean={mean(hist):.1f}")
            evidence.append(
                EvidenceReference(
                    source_type=SourceType.DATABASE,
                    record_id=vendor_id,
                    excerpt=f"Historical lead times (days): {hist}",
                )
            )
            method = "historical"
            if promised is not None:
                low = min(low, promised)
                high = max(high, promised)
                drivers.append(f"Vendor promise {promised} days merged into range")
                method = "hybrid"
            return LeadTimeEstimate(
                expected_days_low=low,
                expected_days_high=high,
                expected_arrival_window=f"{low}-{high} days",
                drivers=drivers,
                method=method,
                evidence=evidence,
            )
        if promised is not None:
            # Honest uncertainty band around a single promise (±20%, min ±3 days)
            pad = max(3, int(round(promised * 0.2)))
            drivers.append("No historical data; applied ±20% uncertainty band around promise")
            return LeadTimeEstimate(
                expected_days_low=max(1, promised - pad),
                expected_days_high=promised + pad,
                expected_arrival_window=f"{max(1, promised - pad)}-{promised + pad} days",
                drivers=drivers,
                method="rule_based",
                evidence=evidence,
            )
        return LeadTimeEstimate(
            expected_days_low=None,
            expected_days_high=None,
            expected_arrival_window=None,
            drivers=["Insufficient data for estimate"],
            method="rule_based",
            evidence=evidence,
        )
