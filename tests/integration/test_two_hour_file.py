"""`make test-long`: a 2-hour upload must not block `/health` (architecture invariant, < 200 ms)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import JobStatus
from app.engines.fake import FakeEngine
from app.main import create_app
from tests import media_fixtures as fx
from tests.conftest import wait_ready

HEALTH_BUDGET_SEC = 0.2

pytestmark = pytest.mark.slow


def test_health_stays_fast_while_a_two_hour_file_is_processed(tmp_path: Path) -> None:
    media = fx.long_silence(tmp_path / "two-hours.mp3")
    settings = Settings(
        data_dir=tmp_path / "data", max_duration_sec=7500, log_json=False, log_level="WARNING"
    )
    # 72 segments x 100 s = 2 hours of fake transcript, ~7 s of engine time.
    engine = FakeEngine(segment_count=72, segment_seconds=100.0, delay=0.1)
    with TestClient(create_app(settings, engine)) as client:
        wait_ready(client)
        with media.open("rb") as handle:
            response = client.post(
                "/api/v1/transcriptions", files={"file": ("two-hours.mp3", handle)}
            )
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]

        slowest, checks, status = 0.0, 0, ""
        deadline = time.monotonic() + 600
        while status not in (JobStatus.COMPLETED, JobStatus.FAILED) and time.monotonic() < deadline:
            started = time.perf_counter()
            assert client.get("/health").status_code == 200
            slowest = max(slowest, time.perf_counter() - started)
            checks += 1
            status = client.get(f"/api/v1/transcriptions/{job_id}").json()["status"]
            time.sleep(0.05)

    assert status == JobStatus.COMPLETED
    assert checks > 20  # /health was sampled throughout the conversion and transcription
    assert slowest < HEALTH_BUDGET_SEC
