from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("MODEL_NAME", "DATA_DIR", "MAX_UPLOAD_MB"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)

    assert settings.model_name == "large-v3-turbo"
    assert settings.max_upload_bytes == 500 * 1024 * 1024
    assert settings.db_path == Path("/data/jobs.db")


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_NAME", "tiny")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("DEFAULT_LANGUAGE", " HE ")

    settings = Settings(_env_file=None)

    assert settings.model_name == "tiny"
    assert settings.log_level == "DEBUG"
    assert settings.default_language == "he"


@pytest.mark.parametrize(
    ("name", "value"),
    [("MAX_UPLOAD_MB", "0"), ("WORKER_CONCURRENCY", "0"), ("DEVICE", "tpu"), ("LOG_LEVEL", "loud")],
)
def test_invalid_values_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_window_pool_defaults_and_bounds() -> None:
    settings = Settings(_env_file=None)

    assert settings.window_workers == 3
    assert (settings.first_window_sec, settings.window_sec) == (8.0, 28.0)
    assert (settings.escalate_below, settings.window_budget_sec) == (0.6, 8.0)
    assert (settings.breaker_cooldown_sec, settings.strong_model_name) == (300.0, "")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, window_sec=31)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, window_workers=9)
