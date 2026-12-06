"""Final recommendation schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference
from procureai.schemas.compliance import SpecComplianceOutput
from procureai.schemas.leveling import BidLevelingOutput
from procureai.schemas.prequalification import VendorPrequalOutput
from procureai.schemas.requirement import ProcurementRequirement
from procureai.schemas.risk import DeliveryRiskOutput


class RankedVendor(BaseModel):
    rank: int
    vendor_id: str
    vendor_name: str
    eligible: bool
    overall_score: float
    technical_score: float
    commercial_score: float
    delivery_score: float
    qualification_score: float
    comparable_total: Optional[float] = None
    currency: Optional[str] = None
    reasons_for: list[str] = Field(default_factory=list)
    reasons_against: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)


class RecommendationInput(BaseModel):
    requirement: ProcurementRequirement
    bid_leveling: BidLevelingOutput
    compliance: SpecComplianceOutput
    prequalification: VendorPrequalOutput
    delivery_risk: DeliveryRiskOutput
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "technical": 0.40,
            "commercial": 0.30,
            "delivery": 0.20,
            "qualification": 0.10,
        }
    )


class RecommendationOutput(BaseModel):
    ranked_vendors: list[RankedVendor]
    recommended_vendor_id: Optional[str] = None
    recommended_vendor_name: Optional[str] = None
    ineligible_vendor_ids: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    summary: str = ""
    evidence: list[EvidenceReference] = Field(default_factory=list)
    human_approval_required: bool = True
    details: dict[str, Any] = Field(default_factory=dict)
