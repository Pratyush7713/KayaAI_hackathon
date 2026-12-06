"""Application configuration – private/local-first defaults."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ProcureAI"
    app_env: Literal["private", "dev", "benchmark"] = "private"
    offline_mode: bool = True

    llm_provider: Literal["ollama", "cloud", "heuristic"] = "ollama"
    llm_model: str = "qwen2.5:3b"
    llm_base_url: str = "http://localhost:11434"
    llm_temperature: float = 0.1
    llm_timeout_seconds: int = 120

    cloud_benchmark_enabled: bool = False
    cloud_api_key: str = ""
    cloud_model: str = "gpt-4o-mini"
    cloud_base_url: str = "https://api.openai.com/v1"

    embedding_model: str = "nomic-embed-text"
    embedding_base_url: str = "http://localhost:11434"

    database_url: str = f"sqlite+aiosqlite:///{ROOT_DIR / 'storage' / 'procureai.db'}"

    upload_dir: Path = ROOT_DIR / "data" / "uploads"
    processed_dir: Path = ROOT_DIR / "data" / "processed"
    sample_data_dir: Path = ROOT_DIR / "data" / "sample"

    confidence_high: float = 0.85
    confidence_medium: float = 0.65
    human_review_threshold: float = 0.65

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    streamlit_port: int = 8501

    # Hardware reported for competition docs
    hardware_notes: str = Field(
        default="Pop!_OS / Linux laptop, NVIDIA RTX 4050 6GB (when available), CPU fallback"
    )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    (ROOT_DIR / "storage").mkdir(parents=True, exist_ok=True)
    return settings
