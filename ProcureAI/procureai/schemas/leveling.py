"""Bid leveling schemas."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference, new_id
from procureai.schemas.requirement import ProcurementRequirement


class QuoteLineItem(BaseModel):
    description: str
    quantity: Optional[float] = None
    unit: Optional[str] = None
    unit_price: Optional[float] = None
    total_price: Optional[float] = None
    model_number: Optional[str] = None
    evidence: Optional[EvidenceReference] = None


class Quotation(BaseModel):
    quotation_id: str = Field(default_factory=lambda: new_id("QUO"))
    vendor_id: str
    vendor_name: str
    currency: str = "INR"
    unit_price: Optional[float] = None
    quantity: Optional[float] = None
    base_total: Optional[float] = None
    taxes: Optional[float] = None
    tax_rate_pct: Optional[float] = None
    transportation: Optional[float] = None
    installation: Optional[float] = None
    installation_included: Optional[bool] = None
    transportation_included: Optional[bool] = None
    warranty_months: Optional[int] = None
    payment_terms: Optional[str] = None
    delivery_days: Optional[int] = None
    validity_days: Optional[int] = None
    product_model: Optional[str] = None
    exclusions: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    line_items: list[QuoteLineItem] = Field(default_factory=list)
    source_document: Optional[str] = None
    evidence: list[EvidenceReference] = Field(default_factory=list)
    raw_fields: dict[str, Any] = Field(default_factory=dict)


class CommercialDeviation(BaseModel):
    field: str
    vendor_id: str
    vendor_name: str
    description: str
    severity: Literal["info", "warning", "critical"] = "warning"
    evidence: Optional[EvidenceReference] = None


class LeveledBid(BaseModel):
    vendor_id: str
    vendor_name: str
    quotation_id: str
    currency: str
    unit_price: Optional[float] = None
    quantity: Optional[float] = None
    base_total: Optional[float] = None
    taxes: Optional[float] = None
    transportation: Optional[float] = None
    installation: Optional[float] = None
    comparable_total: Optional[float] = None
    comparable_total_known: bool = False
    unknown_cost_components: list[str] = Field(default_factory=list)
    warranty_months: Optional[int] = None
    payment_terms: Optional[str] = None
    delivery_days: Optional[int] = None
    exclusions: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    scope_notes: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)


class BidLevelingInput(BaseModel):
    requirement: ProcurementRequirement
    quotations: list[Quotation]
    currency: Optional[str] = None
    assume_zero_for_missing: bool = False  # NEVER invent costs; False by default


class BidLevelingOutput(BaseModel):
    leveled_bids: list[LeveledBid]
    deviations: list[CommercialDeviation]
    scope_matrix: dict[str, dict[str, Any]] = Field(default_factory=dict)
    ranking_by_comparable_cost: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    award_recommendation: Optional[str] = None
    award_rationale: list[str] = Field(default_factory=list)
