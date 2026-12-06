"""Vendor & product discovery schemas."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference, new_id
from procureai.schemas.requirement import ProcurementRequirement


class MatchLevel(str, Enum):
    EQUIVALENT = "EQUIVALENT"
    PARTIAL = "PARTIAL"
    UNSUITABLE = "UNSUITABLE"
    UNKNOWN = "UNKNOWN"


class VendorProfile(BaseModel):
    vendor_id: str = Field(default_factory=lambda: new_id("VEN"))
    company_name: str
    website: Optional[str] = None
    role: Literal["manufacturer", "distributor", "both", "unknown"] = "unknown"
    categories: list[str] = Field(default_factory=list)
    location: Optional[str] = None
    country: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    certifications: list[str] = Field(default_factory=list)
    verification_status: Literal["verified", "unverified", "local_db"] = "local_db"
    sources: list[EvidenceReference] = Field(default_factory=list)


class ProductProfile(BaseModel):
    product_id: str = Field(default_factory=lambda: new_id("PRD"))
    vendor_id: str
    manufacturer: Optional[str] = None
    model_number: str
    product_name: str
    category: Optional[str] = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    certifications: list[str] = Field(default_factory=list)
    datasheet_ref: Optional[str] = None
    sources: list[EvidenceReference] = Field(default_factory=list)


class ProductMatch(BaseModel):
    product: ProductProfile
    match_level: MatchLevel
    matched_parameters: list[str] = Field(default_factory=list)
    shortfalls: list[str] = Field(default_factory=list)
    explanation: str
    evidence: list[EvidenceReference] = Field(default_factory=list)


class VendorDiscoveryInput(BaseModel):
    requirement: ProcurementRequirement
    mode: Literal["offline", "online"] = "offline"
    max_results: int = 20
    include_product_alternatives: bool = True
    unavailable_model: Optional[str] = None


class VendorDiscoveryOutput(BaseModel):
    search_mode: Literal["offline", "online"]
    vendors: list[VendorProfile]
    products: list[ProductProfile]
    product_matches: list[ProductMatch]
    duplicates_removed: int = 0
    limitations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
