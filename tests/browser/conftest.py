"""Shared browser-test fixtures: a real server with `FakeEngine`, headless Chromium, a page."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, expect, sync_playwright

from app.config import Settings
from app.engines.fake import FakeEngine
from app.main import create_app
from tests.media_fixtures import tone

SEGMENTS = 8


@pytest.fixture(scope="module")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    settings = Settings(
        data_dir=tmp_path_factory.mktemp("data"),
        log_json=False,
        log_level="WARNING",
        rate_limit_per_minute=1000,  # one browser, many uploads per module
    )
    engine = FakeEngine(segment_count=SEGMENTS, delay=0.3, low_confidence_words=True)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings, engine), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}/ready").status_code == 200:
                break
        except httpx.TransportError:
            # The server thread is still binding the port: retry until the deadline.
            pass
        time.sleep(0.05)
    else:
        raise AssertionError("server never became ready")
    yield url
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def playwright_instance() -> Iterator[Playwright]:
    with sync_playwright() as playwright:
        yield playwright


@pytest.fixture(scope="module")
def browser(playwright_instance: Playwright) -> Iterator[Browser]:
    chromium = playwright_instance.chromium.launch(
        args=[
            "--autoplay-policy=no-user-gesture-required",
            "--use-fake-device-for-media-stream",  # a synthetic microphone for the Record button
            "--use-fake-ui-for-media-stream",
        ]
    )
    yield chromium
    chromium.close()


@pytest.fixture
def console_errors() -> list[str]:
    return []


OpenPage = Callable[..., Page]


@pytest.fixture
def open_page(browser: Browser, base_url: str, console_errors: list[str]) -> Iterator[OpenPage]:
    """Factory: a fresh browser context (own localStorage) loaded on the app."""
    contexts: list[BrowserContext] = []

    def make(*, locale: str = "en-US", init_script: str | None = None, width: int = 900) -> Page:
        context = browser.new_context(
            device_scale_factor=2,
            viewport={"width": width, "height": 900},
            locale=locale,
            permissions=["clipboard-read", "clipboard-write", "microphone"],
        )
        contexts.append(context)
        if init_script:
            context.add_init_script(init_script)
        page = context.new_page()
        page.on("pageerror", lambda error: console_errors.append(str(error)))
        page.on(
            "console",
            lambda message: (
                console_errors.append(message.text) if message.type == "error" else None
            ),
        )
        page.goto(base_url)
        expect(page.locator("#language option[value='he']")).to_have_count(1)
        return page

    yield make
    for context in contexts:
        context.close()


@pytest.fixture
def page(open_page: OpenPage) -> Page:
    return open_page()


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tone(tmp_path_factory.mktemp("media") / "tone.wav", seconds=10)
