"""Base specialist agent with logging, confidence and timing."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from procureai.config import get_settings
from procureai.llm.provider import LLMProvider, get_llm_provider
from procureai.schemas.common import (
    AgentConfidence,
    AgentMeta,
    AgentRunResult,
    EvidenceReference,
    HumanReviewRequest,
    utc_now,
)

InT = TypeVar("InT", bound=BaseModel)
OutT = TypeVar("OutT", bound=BaseModel)


class BaseAgent(ABC, Generic[InT, OutT]):
    name: str = "BaseAgent"
    version: str = "0.1.0"

    def __init__(self, llm: LLMProvider | None = None):
        self.settings = get_settings()
        self.llm = llm or get_llm_provider()
        self._tool_calls: list[dict[str, Any]] = []

    def log_tool(self, tool: str, detail: dict[str, Any] | None = None) -> None:
        self._tool_calls.append({"tool": tool, "detail": detail or {}, "at": utc_now().isoformat()})

    @abstractmethod
    def run_logic(self, payload: InT) -> tuple[OutT, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        """Return output, evidence, missing info, human reviews, confidence score."""

    def run(self, payload: InT) -> AgentRunResult:
        self._tool_calls = []
        started = utc_now()
        t0 = time.perf_counter()
        errors: list[str] = []
        try:
            output, evidence, missing, reviews, conf_score = self.run_logic(payload)
            force_review = bool(reviews) or bool(missing)
            confidence = AgentConfidence.from_score(
                conf_score,
                high=self.settings.confidence_high,
                medium=self.settings.confidence_medium,
                review_threshold=self.settings.human_review_threshold,
                reasons=[r.reason for r in reviews] + ([f"Missing: {m}" for m in missing[:5]]),
                force_review=force_review and conf_score < self.settings.confidence_high,
            )
            if missing and conf_score < self.settings.human_review_threshold:
                status = "needs_human_review"
            elif confidence.human_review_required:
                status = "needs_human_review"
            else:
                status = "completed"
            result_data = output.model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001 – surface to caller as structured failure
            errors.append(str(exc))
            confidence = AgentConfidence.from_score(0.0, reasons=[str(exc)], force_review=True)
            status = "failed"
            result_data = {}
            evidence = []
            missing = []
            reviews = [HumanReviewRequest(reason=str(exc), severity="critical")]

        completed = utc_now()
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        meta = AgentMeta(
            agent=self.name,
            agent_version=self.version,
            model_name=self.llm.model_name,
            model_runtime=self.llm.runtime,
            started_at=started,
            completed_at=completed,
            duration_ms=duration_ms,
            offline=self.settings.offline_mode or self.llm.name != "cloud",
            tool_calls=list(self._tool_calls),
        )
        return AgentRunResult(
            status=status,
            meta=meta,
            confidence=confidence,
            evidence=evidence,
            human_review=reviews,
            missing_information=missing,
            errors=errors,
            result=result_data,
        )
