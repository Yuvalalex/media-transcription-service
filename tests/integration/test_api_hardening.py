"""Error-table gaps, the deadline over HTTP, and startup recovery through the app lifespan."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import Job, JobStatus
from app.engines.fake import FakeEngine
from app.main import create_app
from app.services import jobs as jobs_module
from app.services.clock import system_clock
from app.storage.repository import JobRepository
from tests import media_fixtures as fx
from tests.conftest import wait_ready, wait_status

URL = "/api/v1/transcriptions"


def _upload(client: TestClient, path: Path, **form: str):  # type: ignore[no-untyped-def]
    with path.open("rb") as handle:
        return client.post(URL, files={"file": (path.name, handle)}, data=form)


def test_400_hotwords_too_long(client: TestClient, tmp_path: Path) -> None:
    response = _upload(client, fx.tone(tmp_path / "a.wav"), hotwords="word " * 200)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(("method", "suffix"), [("post", "/cancel"), ("delete", "")])
def test_404_on_cancel_and_delete_of_unknown_id(
    client: TestClient, method: str, suffix: str
) -> None:
    response = getattr(client, method)(f"{URL}/nope{suffix}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_405_uses_the_error_envelope(client: TestClient) -> None:
    response = client.put(URL)

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "invalid_request"


def test_job_over_its_deadline_fails_with_timeout_and_the_next_job_runs(
    client: TestClient, engine: FakeEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.segment_count, engine.delay = 100, 0.02
    monkeypatch.setattr(jobs_module, "DEADLINE_FLOOR_SEC", 0.0)
    monkeypatch.setattr(jobs_module, "DEADLINE_FACTOR", 0.0)  # deadline: now
    slow = _upload(client, fx.tone(tmp_path / "slow.wav")).json()["id"]

    failed = wait_status(client, slow, JobStatus.FAILED)

    assert failed["error"]["code"] == "timeout"
    monkeypatch.undo()
    engine.segment_count = 3
    ok = _upload(client, fx.tone(tmp_path / "next.wav", seconds=3)).json()["id"]
    assert wait_status(client, ok, JobStatus.COMPLETED)["error"] is None


def test_startup_recovery_fails_processing_and_requeues_queued(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", log_json=False, log_level="WARNING")
    repo = JobRepository(settings.db_path)
    (settings.data_dir / "uploads").mkdir(parents=True)
    repo.init_schema()
    media = fx.tone(settings.data_dir / "uploads" / "queued-job.wav")
    for job_id in ("stuck-job", "queued-job"):
        repo.insert(
            Job(
                id=job_id,
                status=JobStatus.QUEUED,
                filename="a.wav",
                stored_name=f"{job_id}.wav",
                size_bytes=media.stat().st_size,
                duration_sec=2.0,
                requested_language=None,
                content_key=job_id,
                created_at=system_clock.now(),
            )
        )
    repo.transition("stuck-job", JobStatus.QUEUED, JobStatus.PROCESSING)

    with TestClient(create_app(settings, FakeEngine())) as client:
        wait_ready(client)
        stuck = client.get(f"{URL}/stuck-job").json()
        done = wait_status(client, "queued-job", JobStatus.COMPLETED)

    assert (stuck["status"], stuck["error"]["code"]) == ("failed", "interrupted")
    assert done["transcript"]["text"].startswith("Segment 1.")
