"""Schedule & delivery risk schemas."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from procureai.schemas.common import EvidenceReference
from procureai.schemas.leveling import Quotation
from procureai.schemas.requirement import ProcurementRequirement


class RiskCategory(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class LeadTimeEstimate(BaseModel):
    expected_days_low: Optional[int] = None
    expected_days_high: Optional[int] = None
    expected_arrival_window: Optional[str] = None
    drivers: list[str] = Field(default_factory=list)
    method: str = "rule_based"  # rule_based | historical | hybrid
    evidence: list[EvidenceReference] = Field(default_factory=list)


class RiskItem(BaseModel):
    vendor_id: str
    vendor_name: str
    quotation_id: Optional[str] = None
    promised_delivery_days: Optional[int] = None
    required_delivery_days: Optional[int] = None
    required_on_site_date: Optional[str] = None
    risk_category: RiskCategory
    schedule_impact: str
    critical_path_item: bool = False
    lead_time: Optional[LeadTimeEstimate] = None
    recommended_actions: list[str] = Field(default_factory=list)
    explanation: str
    evidence: list[EvidenceReference] = Field(default_factory=list)


class ScheduleItem(BaseModel):
    activity: str
    required_on_site_date: Optional[str] = None
    predecessors: list[str] = Field(default_factory=list)
    is_critical: bool = False


class DeliveryRiskInput(BaseModel):
    requirement: ProcurementRequirement
    quotations: list[Quotation]
    schedule_items: list[ScheduleItem] = Field(default_factory=list)
    historical_lead_times: dict[str, list[int]] = Field(default_factory=dict)


class DeliveryRiskOutput(BaseModel):
    risks: list[RiskItem]
    ranked_by_severity: list[str] = Field(default_factory=list)
    critical_items: list[str] = Field(default_factory=list)
    summary: str = ""
