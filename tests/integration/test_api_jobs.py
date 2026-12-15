"""GET, download, cancel and delete over HTTP."""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app.domain.models import JobStatus
from app.domain.quality import WORD_PROBABILITY_THRESHOLD
from app.engines.fake import FakeEngine
from tests import media_fixtures as fx
from tests.conftest import wait_status

URL = "/api/v1/transcriptions"


def _create(client: TestClient, tmp_path: Path, name: str = "talk.mp3") -> str:
    path = fx.tone(tmp_path / "upload.mp3")
    with path.open("rb") as handle:
        response = client.post(URL, files={"file": (name, handle)})
    assert response.status_code == 202, response.text
    return response.json()["id"]  # type: ignore[no-any-return]


def test_404_unknown_id(client: TestClient) -> None:
    response = client.get(f"{URL}/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("fmt", "media_type", "marker"),
    [("txt", "text/plain", "Segment 1."), ("srt", "application/x-subrip", "00:00:00,000 -->"),
     ("vtt", "text/vtt", "WEBVTT"), ("json", "application/json", '"segments"')],
)  # fmt: skip
def test_download_formats(client: TestClient, tmp_path: Path, fmt: str, media_type: str,
                          marker: str) -> None:  # fmt: skip
    job_id = _create(client, tmp_path)
    wait_status(client, job_id, JobStatus.COMPLETED)

    response = client.get(f"{URL}/{job_id}/download", params={"format": fmt})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media_type)
    assert marker in response.text


def test_hebrew_filename_survives_content_disposition(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path, name="ראיון עבודה.mp3")
    wait_status(client, job_id, JobStatus.COMPLETED)

    disposition = client.get(f"{URL}/{job_id}/download?format=srt").headers["content-disposition"]

    assert 'filename="transcript.srt"' in disposition
    assert unquote(disposition.split("UTF-8''")[1]) == "ראיון עבודה.srt"


def test_400_unknown_format(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path)

    response = client.get(f"{URL}/{job_id}/download?format=docx")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("engine", [FakeEngine(segment_count=200, delay=0.02)])
def test_409_download_before_done_then_cancel(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path)
    wait_status(client, job_id, JobStatus.PROCESSING)

    early = client.get(f"{URL}/{job_id}/download")
    cancel = client.post(f"{URL}/{job_id}/cancel")
    final = wait_status(client, job_id, JobStatus.CANCELLED)

    assert (early.status_code, early.json()["error"]["code"]) == (409, "not_ready")
    assert cancel.status_code == 200
    assert final["partial_segments"] is None
    again = client.post(f"{URL}/{job_id}/cancel")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "conflict")


@pytest.mark.parametrize("engine", [FakeEngine(segment_count=200, delay=0.02)])
def test_partial_segments_while_processing(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path)
    wait_status(client, job_id, JobStatus.PROCESSING)

    body = client.get(f"{URL}/{job_id}").json()
    for _ in range(100):
        if body["partial_segments"]:
            break
        body = client.get(f"{URL}/{job_id}").json()

    assert body["partial_segments"][0]["text"] == "Segment 1."
    client.post(f"{URL}/{job_id}/cancel")


def test_delete(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path)
    wait_status(client, job_id, JobStatus.COMPLETED)

    deleted = client.delete(f"{URL}/{job_id}")
    assert deleted.status_code == 204
    assert client.get(f"{URL}/{job_id}").status_code == 404


def test_config_lists_limits_and_models(client: TestClient) -> None:
    body = client.get("/api/v1/config").json()

    assert body["limits"]["max_upload_mb"] == 500
    assert "mp3" in body["extensions"]
    assert body["languages"]["he"] == "Hebrew"
    assert body["models"]["state"] == "ready"


def test_config_tells_the_ui_which_languages_are_rtl_and_the_confidence_threshold(
    client: TestClient,
) -> None:
    body = client.get("/api/v1/config").json()

    assert body["rtl_languages"] == ["ar", "fa", "he", "ps", "sd", "ur", "yi"]
    assert body["low_confidence_word_probability"] == WORD_PROBABILITY_THRESHOLD


def test_ready_and_openapi(client: TestClient) -> None:
    assert client.get("/ready").json() == {
        "status": "ready",
        "reason": None,
        "downloaded_mb": None,
    }
    assert "/api/v1/transcriptions" in client.get("/openapi.json").json()["paths"]


def _processing_with_segments(client: TestClient, job_id: str, minimum: int) -> list[dict]:  # type: ignore[type-arg]
    # Progress is written at most once per second, so wait for the second write.
    for _ in range(300):
        segments = client.get(f"{URL}/{job_id}").json()["partial_segments"] or []
        if len(segments) >= minimum:
            return segments
        time.sleep(0.02)
    raise AssertionError("no partial segments appeared")


@pytest.mark.parametrize("engine", [FakeEngine(segment_count=300, delay=0.02)])
def test_segments_from_returns_only_segments_after_the_cursor(
    client: TestClient, tmp_path: Path
) -> None:
    job_id = _create(client, tmp_path)
    full = _processing_with_segments(client, job_id, minimum=3)

    tail = client.get(f"{URL}/{job_id}", params={"segments_from": 2}).json()["partial_segments"]
    past_end = client.get(f"{URL}/{job_id}", params={"segments_from": 100000}).json()
    client.post(f"{URL}/{job_id}/cancel")

    assert tail[0]["id"] == 2
    assert tail[: len(full) - 2] == full[2:]
    assert past_end["partial_segments"] == []


def test_negative_segments_from_is_rejected(client: TestClient, tmp_path: Path) -> None:
    job_id = _create(client, tmp_path)

    response = client.get(f"{URL}/{job_id}", params={"segments_from": -1})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


def test_a_completed_job_reports_first_words_time_and_the_model_of_each_segment(
    client: TestClient, tmp_path: Path
) -> None:
    job_id = _create(client, tmp_path)

    body = wait_status(client, job_id, JobStatus.COMPLETED)

    transcript = body["transcript"]
    assert transcript["metrics"]["first_segment_sec"] > 0
    assert transcript["metrics"]["models"] == {"fake": 3}
    assert {segment["model"] for segment in transcript["segments"]} == {"fake"}
