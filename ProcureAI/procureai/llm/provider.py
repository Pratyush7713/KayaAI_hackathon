"""Unified LLM interface – local Ollama first, heuristic fallback, optional cloud benchmark."""

from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Optional

import httpx

from procureai.config import get_settings

logger = logging.getLogger(__name__)


class LLMProvider(ABC):
    name: str = "base"
    model_name: str = "none"
    runtime: str = "none"

    @abstractmethod
    def generate(self, prompt: str, system: Optional[str] = None) -> str:
        raise NotImplementedError

    def generate_json(
        self,
        prompt: str,
        schema_hint: Optional[str] = None,
        system: Optional[str] = None,
    ) -> dict[str, Any]:
        sys = system or (
            "You extract structured data for construction procurement. "
            "Return ONLY valid JSON. Never invent vendors, products, prices, "
            "model numbers or sources. If unknown, use null and list missing fields."
        )
        if schema_hint:
            prompt = f"{prompt}\n\nJSON schema hint:\n{schema_hint}"
        text = self.generate(prompt, system=sys)
        return extract_json_object(text)

    def available(self) -> bool:
        return True


class HeuristicProvider(LLMProvider):
    """Deterministic fallback when no local model is running."""

    name = "heuristic"
    model_name = "rule-based-extractor"
    runtime = "local-python"

    def generate(self, prompt: str, system: Optional[str] = None) -> str:
        # Intentionally minimal – agents should prefer deterministic tools.
        return json.dumps(
            {
                "note": "Heuristic provider active; agents use deterministic extractors.",
                "prompt_chars": len(prompt),
            }
        )

    def generate_json(
        self,
        prompt: str,
        schema_hint: Optional[str] = None,
        system: Optional[str] = None,
    ) -> dict[str, Any]:
        return {"_provider": "heuristic", "extracted": False}


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, model: Optional[str] = None, base_url: Optional[str] = None):
        settings = get_settings()
        self.model_name = model or settings.llm_model
        self.base_url = (base_url or settings.llm_base_url).rstrip("/")
        self.runtime = "ollama"
        self.timeout = settings.llm_timeout_seconds
        self.temperature = settings.llm_temperature

    def available(self) -> bool:
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=3.0)
            return r.status_code == 200
        except Exception:
            return False

    def generate(self, prompt: str, system: Optional[str] = None) -> str:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        if system:
            payload["system"] = system
        start = time.perf_counter()
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/api/generate", json=payload)
            resp.raise_for_status()
            data = resp.json()
        elapsed = (time.perf_counter() - start) * 1000
        logger.info("Ollama generate model=%s duration_ms=%.0f", self.model_name, elapsed)
        return data.get("response", "")


class CloudBenchmarkProvider(LLMProvider):
    """Optional OpenAI-compatible API for accuracy benchmarking only."""

    name = "cloud"

    def __init__(self) -> None:
        settings = get_settings()
        self.model_name = settings.cloud_model
        self.runtime = "cloud-api"
        self.api_key = settings.cloud_api_key
        self.base_url = settings.cloud_base_url.rstrip("/")
        self.timeout = settings.llm_timeout_seconds

    def available(self) -> bool:
        settings = get_settings()
        return bool(settings.cloud_benchmark_enabled and self.api_key)

    def generate(self, prompt: str, system: Optional[str] = None) -> str:
        if not self.available():
            raise RuntimeError("Cloud benchmark disabled or missing API key")
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"model": self.model_name, "messages": messages, "temperature": 0.1}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]["content"]


def extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        try:
            return json.loads(fence.group(1))
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    return {"_raw": text, "_parse_error": True}


def get_llm_provider(force: Optional[str] = None) -> LLMProvider:
    settings = get_settings()
    provider_name = force or settings.llm_provider

    if provider_name == "cloud":
        cloud = CloudBenchmarkProvider()
        if cloud.available():
            return cloud
        logger.warning("Cloud provider unavailable; falling back")

    if provider_name in {"ollama", "cloud", "heuristic"}:
        ollama = OllamaProvider()
        if provider_name != "heuristic" and ollama.available():
            return ollama
        if provider_name == "ollama":
            logger.warning("Ollama unavailable – using heuristic provider")
        return HeuristicProvider()

    return HeuristicProvider()
