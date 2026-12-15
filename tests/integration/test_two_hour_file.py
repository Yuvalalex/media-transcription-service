"""`make test-long`: what the service promises for a 2-hour file (architecture invariants).

- `/health` answers in < 200 ms while it is converted and transcribed.
- The server's peak RSS grows by < 500 MB (the file is streamed to disk, never held in memory).
- The duration limit is exact: 7200 s is accepted, 7201 s is `media_too_long`.
- A running job is `cancelled` within 10 s of the cancel request.

It runs with `FakeEngine`, so it measures the service (upload, queue, health, cancel), not the
real model's memory; that number is in the README Prerequisites.
"""

from __future__ import annotations

import resource
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import JobStatus
from app.engines.fake import FakeEngine
from app.main import create_app
from app.services.media import Media
from tests import media_fixtures as fx
from tests.conftest import wait_ready, wait_status

HEALTH_BUDGET_SEC = 0.2
CANCEL_BUDGET_SEC = 10.0
RSS_GROWTH_BUDGET_MB = 500
MAX_DURATION_SEC = 7200

pytestmark = pytest.mark.slow


def _peak_rss_mb() -> float:
    """High-water mark of this process; macOS reports bytes, Linux kilobytes.

    Measured on a Mac (7.2 MB upload, FakeEngine): 100 MB -> 129 MB, growth 29 MB, so the
    500 MB bound leaves room for noise yet fails if the file is read into memory.
    """
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


def test_health_stays_fast_and_memory_bounded_while_a_two_hour_file_is_processed(
    tmp_path: Path,
) -> None:
    media = fx.long_silence(tmp_path / "two-hours.mp3")
    settings = Settings(
        data_dir=tmp_path / "data", max_duration_sec=7500, log_json=False, log_level="WARNING"
    )
    # 72 segments x 100 s = 2 hours of fake transcript, ~7 s of engine time.
    engine = FakeEngine(segment_count=72, segment_seconds=100.0, delay=0.1)
    rss_before = _peak_rss_mb()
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
    rss_after = _peak_rss_mb()

    growth = rss_after - rss_before
    print(
        f"\n[two-hour] file={media.stat().st_size / 1e6:.1f} MB health_checks={checks} "
        f"slowest_health={slowest * 1000:.1f} ms peak_rss_before={rss_before:.0f} MB "
        f"peak_rss_after={rss_after:.0f} MB growth={growth:.0f} MB"
    )
    assert status == JobStatus.COMPLETED
    assert checks > 20  # /health was sampled throughout the conversion and transcription
    assert slowest < HEALTH_BUDGET_SEC
    assert growth < RSS_GROWTH_BUDGET_MB


def test_duration_limit_is_exact_at_the_boundary(tmp_path: Path) -> None:
    at_limit = fx.exact_silence(tmp_path / "at-limit.flac", MAX_DURATION_SEC)
    over_limit = fx.exact_silence(tmp_path / "over-limit.flac", MAX_DURATION_SEC + 1)
    media = Media()
    # The boundary is only real if ffprobe reports exactly these durations.
    assert media.probe(at_limit).duration == MAX_DURATION_SEC
    assert media.probe(over_limit).duration == MAX_DURATION_SEC + 1

    settings = Settings(data_dir=tmp_path / "data", log_json=False, log_level="WARNING")
    assert settings.max_duration_sec == MAX_DURATION_SEC
    with TestClient(create_app(settings, FakeEngine())) as client:
        wait_ready(client)
        with at_limit.open("rb") as handle:
            accepted = client.post("/api/v1/transcriptions", files={"file": ("a.flac", handle)})
        with over_limit.open("rb") as handle:
            rejected = client.post("/api/v1/transcriptions", files={"file": ("b.flac", handle)})

    assert accepted.status_code == 202, accepted.text
    assert rejected.status_code == 413, rejected.text
    assert rejected.json()["error"]["code"] == "media_too_long"


def test_cancel_stops_a_running_job_within_ten_seconds(tmp_path: Path) -> None:
    media = fx.silence(tmp_path / "short.wav", seconds=2)
    settings = Settings(data_dir=tmp_path / "data", log_json=False, log_level="WARNING")
    # 2000 segments x 0.05 s = 100 s of engine time: it can only end early by being cancelled.
    engine = FakeEngine(segment_count=2000, segment_seconds=1.0, delay=0.05)
    with TestClient(create_app(settings, engine)) as client:
        wait_ready(client)
        with media.open("rb") as handle:
            response = client.post("/api/v1/transcriptions", files={"file": ("s.wav", handle)})
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]

        deadline = time.monotonic() + 30
        body = client.get(f"/api/v1/transcriptions/{job_id}").json()
        while not (body["status"] == JobStatus.PROCESSING and body["progress"] > 0):
            assert time.monotonic() < deadline, f"never made progress: {body}"
            time.sleep(0.02)
            body = client.get(f"/api/v1/transcriptions/{job_id}").json()

        started = time.monotonic()
        assert client.post(f"/api/v1/transcriptions/{job_id}/cancel").status_code == 200
        final = wait_status(client, job_id, JobStatus.CANCELLED, JobStatus.COMPLETED, timeout=30)
        elapsed = time.monotonic() - started

    print(f"\n[cancel] cancelled_after={elapsed:.2f} s")
    assert final["status"] == JobStatus.CANCELLED
    assert elapsed < CANCEL_BUDGET_SEC
