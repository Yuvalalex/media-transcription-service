"""The first-start model banner: shown while `/ready` is `model_loading`, hidden once ready."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator

import pytest
import uvicorn
from playwright.sync_api import Browser, Playwright, expect, sync_playwright

from app.config import Settings
from app.engines.fake import FakeEngine
from app.main import create_app

pytestmark = pytest.mark.browser

LOAD_SECONDS = 6.0


@pytest.fixture(scope="module")
def slow_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    settings = Settings(
        data_dir=tmp_path_factory.mktemp("data"), log_json=False, log_level="WARNING"
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, FakeEngine(load_delay=LOAD_SECONDS)),
            host="127.0.0.1",
            port=port,
            log_level="error",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=15)


@pytest.fixture(scope="module")
def playwright_instance() -> Iterator[Playwright]:
    with sync_playwright() as playwright:
        yield playwright


@pytest.fixture(scope="module")
def browser(playwright_instance: Playwright) -> Iterator[Browser]:
    chromium = playwright_instance.chromium.launch()
    yield chromium
    chromium.close()


def test_loading_banner_shows_while_the_model_loads_and_hides_when_ready(
    browser: Browser, slow_server: str
) -> None:
    page = browser.new_page()
    page.goto(slow_server)

    banner = page.locator("#model-status")
    expect(banner).to_be_visible()
    expect(banner).to_contain_text("Loading the transcription model")
    expect(banner).to_have_attribute("role", "status")
    expect(page.locator("#file")).to_be_enabled()
    expect(page.locator("#error")).to_be_hidden()

    expect(banner).to_be_hidden(timeout=(LOAD_SECONDS + 10) * 1000)
    page.close()
