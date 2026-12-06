"""End-to-end procurement workflow that chains specialists with structured handoffs."""

from __future__ import annotations

from typing import Any, Optional

from procureai.agents.bid_leveling.agent import BidLevelingAgent
from procureai.agents.delivery_risk.agent import DeliveryRiskAgent
from procureai.agents.technical_compliance.agent import SpecComplianceAgent
from procureai.agents.vendor_discovery.agent import VendorDiscoveryAgent
from procureai.agents.vendor_prequalification.agent import VendorPrequalificationAgent
from procureai.recommendation.engine import RecommendationEngine
from procureai.schemas.common import AgentRunResult, utc_now
from procureai.schemas.compliance import SpecComplianceInput, SpecComplianceOutput, VendorSubmittal
from procureai.schemas.discovery import VendorDiscoveryInput, VendorProfile
from procureai.schemas.leveling import BidLevelingInput, BidLevelingOutput, Quotation
from procureai.schemas.prequalification import VendorPrequalInput, VendorPrequalOutput
from procureai.schemas.recommendation import RecommendationInput
from procureai.schemas.requirement import ProcurementRequirement
from procureai.schemas.risk import DeliveryRiskInput, DeliveryRiskOutput


class ProcurementPipeline:
    """Orchestrator that records each specialist run for audit and resume."""

    def __init__(self) -> None:
        self.discovery = VendorDiscoveryAgent()
        self.prequal = VendorPrequalificationAgent()
        self.leveling = BidLevelingAgent()
        self.compliance = SpecComplianceAgent()
        self.risk = DeliveryRiskAgent()
        self.recommend = RecommendationEngine()
        self.history: list[dict[str, Any]] = []

    def _record(self, step: str, result: AgentRunResult) -> AgentRunResult:
        self.history.append(
            {
                "step": step,
                "run_id": result.run_id,
                "status": result.status,
                "confidence": result.confidence.model_dump(),
                "at": utc_now().isoformat(),
                "duration_ms": result.meta.duration_ms,
                "model": result.meta.model_name,
            }
        )
        return result

    def run(
        self,
        requirement: ProcurementRequirement,
        quotations: list[Quotation],
        submittals: list[VendorSubmittal],
        *,
        discovery_mode: str = "offline",
        historical_lead_times: Optional[dict[str, list[int]]] = None,
    ) -> dict[str, Any]:
        discovery_res = self._record(
            "vendor_discovery",
            self.discovery.run(
                VendorDiscoveryInput(requirement=requirement, mode=discovery_mode)  # type: ignore[arg-type]
            ),
        )
        vendor_models = [
            VendorProfile.model_validate(v) for v in discovery_res.result.get("vendors", [])
        ]

        prequal_res = self._record(
            "vendor_prequalification",
            self.prequal.run(VendorPrequalInput(requirement=requirement, vendors=vendor_models)),
        )
        leveling_res = self._record(
            "bid_leveling",
            self.leveling.run(BidLevelingInput(requirement=requirement, quotations=quotations)),
        )
        compliance_res = self._record(
            "technical_compliance",
            self.compliance.run(
                SpecComplianceInput(requirement=requirement, submittals=submittals)
            ),
        )
        risk_res = self._record(
            "delivery_risk",
            self.risk.run(
                DeliveryRiskInput(
                    requirement=requirement,
                    quotations=quotations,
                    historical_lead_times=historical_lead_times or {},
                )
            ),
        )

        rec_res = self._record(
            "recommendation",
            self.recommend.run(
                RecommendationInput(
                    requirement=requirement,
                    bid_leveling=BidLevelingOutput.model_validate(leveling_res.result),
                    compliance=SpecComplianceOutput.model_validate(compliance_res.result),
                    prequalification=VendorPrequalOutput.model_validate(prequal_res.result),
                    delivery_risk=DeliveryRiskOutput.model_validate(risk_res.result),
                )
            ),
        )

        return {
            "requirement_id": requirement.requirement_id,
            "steps": {
                "vendor_discovery": discovery_res.model_dump(mode="json"),
                "vendor_prequalification": prequal_res.model_dump(mode="json"),
                "bid_leveling": leveling_res.model_dump(mode="json"),
                "technical_compliance": compliance_res.model_dump(mode="json"),
                "delivery_risk": risk_res.model_dump(mode="json"),
                "recommendation": rec_res.model_dump(mode="json"),
            },
            "history": self.history,
        }
