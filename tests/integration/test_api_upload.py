"""One test per HTTP status of POST /transcriptions: checks the error mapping, not the rules."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import JobStatus
from app.engines.fake import FakeEngine
from app.main import create_app
from tests import media_fixtures as fx
from tests.conftest import wait_ready, wait_status

URL = "/api/v1/transcriptions"


def _upload(client: TestClient, path: Path, name: str | None = None, **form: str):  # type: ignore[no-untyped-def]
    with path.open("rb") as handle:
        return client.post(URL, files={"file": (name or path.name, handle)}, data=form)


def _error(response) -> str:  # type: ignore[no-untyped-def]
    body = response.json()["error"]
    assert body["request_id"] == response.headers["x-request-id"]
    return body["code"]  # type: ignore[no-any-return]


def test_202_then_completed(client: TestClient, tmp_path: Path) -> None:
    response = _upload(client, fx.tone(tmp_path / "talk.mp3"), language="en")

    assert response.status_code == 202
    job = response.json()
    assert response.headers["location"] == f"{URL}/{job['id']}"
    # An idle worker can pick the job up before the 202 body is read back.
    assert job["status"] in ("queued", "processing")
    done = wait_status(client, job["id"], JobStatus.COMPLETED)
    assert done["transcript"]["text"].startswith("Segment 1.")
    assert done["progress"] == 1.0


def test_400_without_file(client: TestClient) -> None:
    response = client.post(URL, data={"language": "en"})

    assert response.status_code == 400
    assert _error(response) == "invalid_request"


def test_400_unknown_language(client: TestClient, tmp_path: Path) -> None:
    response = _upload(client, fx.tone(tmp_path / "a.wav"), language="klingon")

    assert response.status_code == 400
    assert _error(response) == "invalid_request"


@pytest.fixture
def small_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(data_dir=tmp_path / "data", max_upload_mb=1, max_duration_sec=4,
                        rate_limit_per_minute=2, log_json=False, log_level="WARNING")  # fmt: skip
    with TestClient(create_app(settings, FakeEngine())) as client:
        wait_ready(client)
        yield client


def test_413_file_too_large_with_content_length(small_client: TestClient, tmp_path: Path) -> None:
    big = tmp_path / "big.wav"
    big.write_bytes(b"\0" * (3 * 1024 * 1024))

    response = _upload(small_client, big)

    assert response.status_code == 413
    assert _error(response) == "file_too_large"


def test_413_file_too_large_chunked(small_client: TestClient) -> None:
    boundary = "b0undary"

    def body() -> Iterator[bytes]:
        yield (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
               f'filename="big.wav"\r\n\r\n').encode()  # fmt: skip
        for _ in range(3):
            yield b"\0" * (1024 * 1024)
        yield f"\r\n--{boundary}--\r\n".encode()

    response = small_client.post(
        URL, content=body(), headers={"content-type": f"multipart/form-data; boundary={boundary}"}
    )

    assert response.status_code == 413
    assert _error(response) == "file_too_large"


def test_413_media_too_long(small_client: TestClient, tmp_path: Path) -> None:
    response = _upload(small_client, fx.tone(tmp_path / "long.wav", seconds=5))

    assert response.status_code == 413
    assert _error(response) == "media_too_long"


def test_415_wrong_extension(client: TestClient, tmp_path: Path) -> None:
    response = _upload(client, fx.not_media(tmp_path / "notes.txt"))

    assert response.status_code == 415
    assert _error(response) == "unsupported_media"


def test_415_video_without_audio(client: TestClient, tmp_path: Path) -> None:
    response = _upload(client, fx.video_without_audio(tmp_path / "v.mp4"))

    assert response.status_code == 415
    assert _error(response) == "unsupported_media"


def test_422_unreadable(client: TestClient, tmp_path: Path) -> None:
    response = _upload(client, fx.not_media(tmp_path / "fake.mp3"))

    assert response.status_code == 422
    assert _error(response) == "media_unreadable"


def test_429_rate_limited(small_client: TestClient, tmp_path: Path) -> None:
    text = fx.not_media(tmp_path / "x.txt")
    for _ in range(2):
        _upload(small_client, text)

    response = _upload(small_client, text)

    assert response.status_code == 429
    assert _error(response) == "rate_limited"
    assert int(response.headers["retry-after"]) > 0


def test_503_queue_full(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", max_queue_size=1, log_json=False,
                        log_level="WARNING")  # fmt: skip
    gate = threading.Event()
    with TestClient(create_app(settings, FakeEngine(load_gate=gate))) as client:
        assert _upload(client, fx.tone(tmp_path / "a.wav")).status_code == 202

        response = _upload(client, fx.tone(tmp_path / "b.wav"))
        gate.set()

    assert response.status_code == 503
    assert _error(response) == "queue_full"
    assert response.headers["retry-after"] == "60"


def test_503_model_unavailable(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", log_json=False, log_level="WARNING")
    engine = FakeEngine(load_error=RuntimeError("weights missing"))
    with TestClient(create_app(settings, engine)) as client:
        for _ in range(100):
            if client.get("/ready").json().get("reason") == "model_failed":
                break

        response = _upload(client, fx.tone(tmp_path / "a.wav"))
        ready = client.get("/ready")

    assert response.status_code == 503
    assert _error(response) == "model_unavailable"
    assert (ready.status_code, ready.json()["reason"]) == (503, "model_failed")


def test_500_hides_details(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: object, **__: object) -> None:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr("app.services.media.Media.probe", explode)
    client_500 = TestClient(client.app, raise_server_exceptions=False)

    response = _upload(client_500, fx.tone(tmp_path / "a.wav"))

    assert response.status_code == 500
    assert _error(response) == "internal_error"
    assert "secret" not in response.text
