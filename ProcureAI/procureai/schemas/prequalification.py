"""Vendor prequalification schemas."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference
from procureai.schemas.discovery import VendorProfile
from procureai.schemas.requirement import ProcurementRequirement


class QualificationStatus(str, Enum):
    VERIFIED = "VERIFIED"
    NOT_VERIFIED = "NOT_VERIFIED"
    MISSING_INFORMATION = "MISSING_INFORMATION"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"
    FAILED_REQUIREMENT = "FAILED_REQUIREMENT"


class VendorDocumentEvidence(BaseModel):
    doc_type: str  # registration | license | certification | safety | financial | legal | experience
    title: str
    issuer: Optional[str] = None
    valid_until: Optional[str] = None
    status: QualificationStatus = QualificationStatus.NOT_VERIFIED
    evidence: Optional[EvidenceReference] = None
    notes: Optional[str] = None


class QualificationCriterionResult(BaseModel):
    criterion: str
    required: bool = True
    status: QualificationStatus
    score_contribution: float = 0.0
    explanation: str
    evidence: list[EvidenceReference] = Field(default_factory=list)


class VendorScorecard(BaseModel):
    vendor_id: str
    vendor_name: str
    overall_status: QualificationStatus
    score: float = Field(ge=0.0, le=100.0)
    eligible_to_bid: bool = False
    criteria: list[QualificationCriterionResult]
    documents: list[VendorDocumentEvidence] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)


class VendorPrequalInput(BaseModel):
    requirement: ProcurementRequirement
    vendors: list[VendorProfile]
    vendor_documents: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    project_criteria: list[str] = Field(
        default_factory=lambda: [
            "company_registration",
            "relevant_product_category",
            "required_certifications",
            "safety_credentials",
            "financial_capacity",
            "prior_project_experience",
        ]
    )


class VendorPrequalOutput(BaseModel):
    scorecards: list[VendorScorecard]
    eligible_vendor_ids: list[str] = Field(default_factory=list)
    summary: str = ""
