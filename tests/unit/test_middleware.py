from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.config import Settings
from app.engines.fake import FakeEngine
from app.main import create_app


def _app_with_echo(settings: Settings) -> FastAPI:
    app = create_app(settings, FakeEngine())

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    return app


def test_body_under_limit_passes(settings: Settings) -> None:
    with TestClient(_app_with_echo(settings.model_copy(update={"max_upload_mb": 1}))) as client:
        response = client.post("/echo", content=b"x" * 1024)

    assert response.status_code == 200


def test_declared_length_over_limit_is_413(settings: Settings) -> None:
    with TestClient(_app_with_echo(settings.model_copy(update={"max_upload_mb": 1}))) as client:
        response = client.post("/echo", content=b"x" * (3 * 1024 * 1024))

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_chunked_body_over_limit_is_413(settings: Settings) -> None:
    def chunks() -> object:
        for _ in range(3):
            yield b"x" * (1024 * 1024)

    with TestClient(_app_with_echo(settings.model_copy(update={"max_upload_mb": 1}))) as client:
        response = client.post("/echo", content=chunks())  # type: ignore[arg-type]

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
