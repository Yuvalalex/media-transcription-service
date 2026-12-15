"""Service configuration, read once from environment variables.

`.env.example` lists every variable with its default; this file is the source of truth.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_EXTENSIONS: tuple[str, ...] = (
    ".mp3",
    ".wav",
    ".m4a",
    ".ogg",
    ".flac",
    ".webm",
    ".mp4",
    ".mov",
    ".mkv",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)

    # Engine
    model_name: str = "large-v3-turbo"
    # ADR 0013: Hebrew goes to this model; empty turns routing off.
    hebrew_model_name: str = "ivrit-ai/whisper-large-v3-turbo-ct2"
    device: Literal["cpu", "cuda", "auto"] = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = Field(default=0, ge=0)
    default_language: str = ""
    beam_size: int = Field(default=5, ge=1, le=10)
    # ADR 0014: 0 = sequential "quality" decoding; >0 = BatchedInferencePipeline.
    batch_size: int = Field(default=0, ge=0, le=64)

    # ADR 0020: window pool. An empty strong model name turns escalation off.
    window_workers: int = Field(default=3, ge=1, le=8)
    first_window_sec: float = Field(default=8.0, gt=0, le=30)
    window_sec: float = Field(default=28.0, gt=0, le=30)
    escalate_below: float = Field(default=0.6, ge=0, le=1)
    window_budget_sec: float = Field(default=8.0, gt=0)
    breaker_cooldown_sec: float = Field(default=300.0, ge=0)
    strong_model_name: str = ""
    hebrew_strong_model_name: str = ""

    # Limits
    max_upload_mb: int = Field(default=500, ge=1)
    max_duration_sec: int = Field(default=7200, ge=1)
    max_queue_size: int = Field(default=20, ge=1)
    worker_concurrency: int = Field(default=1, ge=1, le=8)
    rate_limit_per_minute: int = Field(default=10, ge=1)
    result_ttl_hours: int = Field(default=24, ge=1)
    min_free_disk_mb: int = Field(default=1024, ge=0)

    # Paths and logging
    data_dir: Path = Path("/data")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("default_language")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jobs.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
