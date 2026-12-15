from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engines.fake import FakeEngine
from app.main import create_app
from tests.conftest import wait_ready


def test_health_is_ok_and_carries_request_id(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert len(response.headers["x-request-id"]) == 32


def test_ready_while_the_model_loads_is_503_with_downloaded_mb(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.jobs.LOAD_HEARTBEAT_SEC", 0.05)
    gate = threading.Event()
    with TestClient(create_app(settings, FakeEngine(load_gate=gate))) as client:
        loading = client.get("/ready")
        time.sleep(0.3)
        later = client.get("/ready")
        gate.set()
        wait_ready(client)
        done = client.get("/ready")

    assert loading.status_code == 503
    assert loading.json()["reason"] == "model_loading"
    assert loading.json()["downloaded_mb"] == 0
    assert isinstance(later.json()["downloaded_mb"], int)
    assert done.status_code == 200
    assert done.json().get("downloaded_mb") is None


def test_incoming_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "abc-123"})

    assert response.headers["x-request-id"] == "abc-123"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "<script>"})

    assert response.headers["x-request-id"] != "<script>"


def test_unknown_route_uses_the_error_envelope(client: TestClient) -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    body = response.json()["error"]
    assert body["code"] == "not_found"
    assert body["request_id"] == response.headers["x-request-id"]
