"""Evidence, confidence and agent metadata schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str = "id") -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


class SourceType(str, Enum):
    DOCUMENT = "document"
    WEBSITE = "website"
    DATABASE = "database"
    CALCULATION = "calculation"
    USER_INPUT = "user_input"
    SCHEDULE = "schedule"


class EvidenceReference(BaseModel):
    """Traceable source for every important finding."""

    evidence_id: str = Field(default_factory=lambda: new_id("ev"))
    source_type: SourceType
    document_id: Optional[str] = None
    file_name: Optional[str] = None
    page: Optional[int] = None
    section: Optional[str] = None
    table_or_row: Optional[str] = None
    url: Optional[str] = None
    page_title: Optional[str] = None
    retrieved_at: Optional[datetime] = None
    record_id: Optional[str] = None
    excerpt: Optional[str] = None
    notes: Optional[str] = None


class ConfidenceLevel(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class AgentConfidence(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    level: ConfidenceLevel
    human_review_required: bool = False
    reasons: list[str] = Field(default_factory=list)

    @classmethod
    def from_score(
        cls,
        score: float,
        *,
        high: float = 0.85,
        medium: float = 0.65,
        review_threshold: float = 0.65,
        reasons: Optional[list[str]] = None,
        force_review: bool = False,
    ) -> "AgentConfidence":
        score = max(0.0, min(1.0, score))
        if score >= high:
            level = ConfidenceLevel.HIGH
        elif score >= medium:
            level = ConfidenceLevel.MEDIUM
        elif score > 0:
            level = ConfidenceLevel.LOW
        else:
            level = ConfidenceLevel.INSUFFICIENT
        review = force_review or score < review_threshold or level in {
            ConfidenceLevel.LOW,
            ConfidenceLevel.INSUFFICIENT,
        }
        return cls(
            score=round(score, 3),
            level=level,
            human_review_required=review,
            reasons=reasons or [],
        )


class HumanReviewRequest(BaseModel):
    reason: str
    fields: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    suggested_action: Optional[str] = None


class AgentMeta(BaseModel):
    agent: str
    agent_version: str = "0.1.0"
    model_name: Optional[str] = None
    model_runtime: Optional[str] = None
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = None
    duration_ms: Optional[float] = None
    offline: bool = True
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)


class AgentRunResult(BaseModel):
    """Envelope returned by every specialist."""

    run_id: str = Field(default_factory=lambda: new_id("run"))
    status: Literal["completed", "needs_human_review", "failed", "insufficient_data"] = "completed"
    meta: AgentMeta
    confidence: AgentConfidence
    evidence: list[EvidenceReference] = Field(default_factory=list)
    human_review: list[HumanReviewRequest] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)
