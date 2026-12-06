"""Spec & submittal compliance schemas."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference
from procureai.schemas.requirement import ProcurementRequirement


class ComplianceStatus(str, Enum):
    COMPLIANT = "COMPLIANT"
    DEVIATION = "DEVIATION"
    MISSING = "MISSING"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class OfferedParameter(BaseModel):
    name: str
    value: Any = None
    unit: Optional[str] = None
    raw_text: Optional[str] = None
    evidence: Optional[EvidenceReference] = None


class VendorSubmittal(BaseModel):
    vendor_id: str
    vendor_name: str
    quotation_id: Optional[str] = None
    product_model: Optional[str] = None
    offered_parameters: dict[str, OfferedParameter] = Field(default_factory=dict)
    certifications: list[str] = Field(default_factory=list)
    source_document: Optional[str] = None
    evidence: list[EvidenceReference] = Field(default_factory=list)


class ComplianceParameterResult(BaseModel):
    parameter: str
    required_value: Any
    required_unit: Optional[str] = None
    offered_value: Any = None
    offered_unit: Optional[str] = None
    comparison_rule: str
    status: ComplianceStatus
    explanation: str
    mandatory: bool = True
    evidence: list[EvidenceReference] = Field(default_factory=list)


class VendorComplianceReport(BaseModel):
    vendor_id: str
    vendor_name: str
    product_model: Optional[str] = None
    overall_status: ComplianceStatus
    parameters: list[ComplianceParameterResult]
    mandatory_failures: list[str] = Field(default_factory=list)
    missing_parameters: list[str] = Field(default_factory=list)
    eligible: bool = False


class SpecComplianceInput(BaseModel):
    requirement: ProcurementRequirement
    submittals: list[VendorSubmittal]


class SpecComplianceOutput(BaseModel):
    reports: list[VendorComplianceReport]
    eligible_vendor_ids: list[str] = Field(default_factory=list)
    summary: str = ""
