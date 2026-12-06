"""Procurement requirement schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference, new_id


class SpecValue(BaseModel):
    value: Any
    unit: Optional[str] = None
    raw_text: Optional[str] = None
    evidence: Optional[EvidenceReference] = None
    extraction_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    validated: bool = False


class SpecParameter(BaseModel):
    name: str
    display_name: Optional[str] = None
    value: SpecValue
    comparison_rule: str = "exact"  # exact | min | max | tolerance | cert | compatibility
    tolerance: Optional[float] = None
    mandatory: bool = True


class ProcurementRequirement(BaseModel):
    requirement_id: str = Field(default_factory=lambda: new_id("REQ"))
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    product: str
    product_category: Optional[str] = None
    quantity: float
    unit: str = "units"
    specifications: dict[str, SpecParameter] = Field(default_factory=dict)
    required_certifications: list[str] = Field(default_factory=list)
    delivery_deadline_days: Optional[int] = None
    required_on_site_date: Optional[str] = None
    budget: Optional[float] = None
    currency: str = "INR"
    delivery_location: Optional[str] = None
    additional_instructions: Optional[str] = None
    human_confirmation_required: bool = False
    evidence: list[EvidenceReference] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
