from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("MODEL_NAME", "DRAFT_MODEL_NAME", "DATA_DIR", "MAX_UPLOAD_MB"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)

    assert settings.model_name == "large-v3-turbo"
    assert settings.draft_model_name == ""  # the cascade is off by default (ADR 0018)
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
    [
        ("MAX_UPLOAD_MB", "0"),
        ("WORKER_CONCURRENCY", "0"),
        ("DEVICE", "tpu"),
        ("LOG_LEVEL", "loud"),
        ("CASCADE_WORD_PROBABILITY", "0"),
        ("CASCADE_WORD_PROBABILITY", "1.5"),
    ],
)
def test_invalid_values_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
