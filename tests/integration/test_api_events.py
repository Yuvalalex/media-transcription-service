"""Live segments over server-sent events (ADR 0019)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.models import JobStatus
from app.engines.fake import FakeEngine
from tests import media_fixtures as fx
from tests.conftest import wait_status

URL = "/api/v1/transcriptions"


def _create(client: TestClient, tmp_path: Path) -> str:
    path = fx.tone(tmp_path / "upload.mp3")
    with path.open("rb") as handle:
        response = client.post(URL, files={"file": ("talk.mp3", handle)})
    assert response.status_code == 202, response.text
    return response.json()["id"]  # type: ignore[no-any-return]


def _events(client: TestClient, job_id: str, **params: int) -> list[dict]:  # type: ignore[type-arg]
    with client.stream("GET", f"{URL}/{job_id}/events", params=params) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-accel-buffering"] == "no"
        return [
            json.loads(line.removeprefix("data: "))
            for line in response.iter_lines()
            if line.startswith("data: ")
        ]


@pytest.mark.parametrize("engine", [FakeEngine(segment_count=6, delay=0.05)])
def test_stream_delivers_every_segment_once_and_ends_completed(
    client: TestClient, tmp_path: Path
) -> None:
    job_id = _create(client, tmp_path)

    events = _events(client, job_id)

    live = [s["id"] for e in events if e["partial_segments"] for s in e["partial_segments"]]
    assert live == sorted(set(live))  # in order, none twice
    assert events[-1]["status"] == "completed"
    assert len(events[-1]["transcript"]["segments"]) == 6


@pytest.mark.parametrize("engine", [FakeEngine(segment_count=6, delay=0.05)])
def test_segments_from_skips_segments_already_seen(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path)

    events = _events(client, job_id, segments_from=2)

    live = [s["id"] for e in events if e["partial_segments"] for s in e["partial_segments"]]
    assert all(segment_id >= 2 for segment_id in live)


def test_stream_of_unknown_job_is_the_404_envelope(client: TestClient) -> None:
    response = client.get(f"{URL}/does-not-exist/events")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("engine", [FakeEngine(segment_count=200, delay=0.02)])
def test_cancelled_job_ends_the_stream_with_status_cancelled(
    client: TestClient, tmp_path: Path
) -> None:
    job_id = _create(client, tmp_path)

    def cancel_once_processing() -> None:
        wait_status(client, job_id, JobStatus.PROCESSING)
        client.post(f"{URL}/{job_id}/cancel")

    thread = threading.Thread(target=cancel_once_processing)
    thread.start()
    events = _events(client, job_id)
    thread.join()

    assert events[-1]["status"] == "cancelled"
