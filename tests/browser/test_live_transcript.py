"""The live transcript UI (ADR 0017) driven in headless Chromium against a real server.

Needs the Playwright Chromium (`uv run playwright install chromium`); run with `make browser`.
"""

from __future__ import annotations

import os
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from playwright.sync_api import Browser, Page, Playwright, expect, sync_playwright

from app.config import Settings
from app.engines.fake import FakeEngine
from app.main import create_app
from tests.media_fixtures import tone

pytestmark = pytest.mark.browser

SEGMENTS = 8
PLAIN = re.compile(r"\bplain\b")
# Set UI_SHOTS=<dir> to save README screenshots from the run.
SHOTS = os.environ.get("UI_SHOTS")


def shot(page: Page, name: str) -> None:
    if SHOTS:
        page.screenshot(path=Path(SHOTS) / name)


@pytest.fixture(scope="module")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    settings = Settings(
        data_dir=tmp_path_factory.mktemp("data"), log_json=False, log_level="WARNING"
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
        args=["--autoplay-policy=no-user-gesture-required"]
    )
    yield chromium
    chromium.close()


@pytest.fixture
def console_errors() -> list[str]:
    return []


@pytest.fixture
def page(browser: Browser, base_url: str, console_errors: list[str]) -> Iterator[Page]:
    context = browser.new_context(device_scale_factor=2, viewport={"width": 900, "height": 900})
    page = context.new_page()
    page.on("pageerror", lambda error: console_errors.append(str(error)))
    page.on(
        "console",
        lambda message: console_errors.append(message.text) if message.type == "error" else None,
    )
    page.goto(base_url)
    expect(page.locator("#language option[value='he']")).to_have_count(1)
    yield page
    context.close()


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tone(tmp_path_factory.mktemp("media") / "tone.wav", seconds=10)


def transcribe(page: Page, media: Path, language: str = "") -> None:
    page.locator("#language").select_option(language)
    page.locator("#file").set_input_files(media)
    page.get_by_role("button", name="Transcribe").click()


def test_segments_appear_while_the_job_is_still_processing(page: Page, media: Path) -> None:
    transcribe(page, media)

    expect(page.locator("#job-status")).to_contain_text("Transcribing")
    expect(page.locator("#segments .segment").first).to_be_visible()
    expect(page.locator("#job-status")).to_contain_text("Transcribing")
    expect(page.locator("#audio")).to_be_visible()
    shot(page, "ui-live.png")
    expect(page.locator("#job-status")).to_have_text("Done")
    expect(page.locator("#segments .segment")).to_have_count(SEGMENTS)


def test_clicking_a_word_seeks_the_player(page: Page, media: Path) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")

    page.locator("#segments .segment").nth(2).locator(".word").first.click()

    current = page.locator("#audio")
    expect(current).to_have_js_property("paused", False)
    assert current.evaluate("a => a.currentTime") >= 2.0
    expect(page.locator("#segments .segment.current")).to_have_count(1)
    expect(page.locator("#segments .segment.current")).to_have_attribute("aria-current", "true")


def test_clicking_a_segment_time_seeks_to_the_segment_start(page: Page, media: Path) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")
    page.locator("#audio").evaluate("a => a.pause()")

    page.locator("#segments .segment").nth(5).get_by_role("button").first.click()

    expect(page.locator("#segments .segment").nth(5)).to_have_class(re.compile(r"\bcurrent\b"))
    assert abs(page.locator("#audio").evaluate("a => a.currentTime") - 5.0) < 1.0


def test_low_confidence_words_are_marked(page: Page, media: Path) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")

    expect(page.locator("#segments .word.low").first).to_have_attribute("title", "Confidence 20%")
    expect(page.locator("#segments .word.low")).to_have_count(SEGMENTS)
    expect(page.locator("#meta")).to_contain_text(f"{SEGMENTS} unsure words")
    expect(page.locator("#segments")).not_to_have_class(PLAIN)

    page.get_by_label("Highlight unsure words").uncheck()

    expect(page.locator("#segments")).to_have_class(PLAIN)
    page.get_by_label("Highlight unsure words").check()
    expect(page.locator("#segments")).not_to_have_class(PLAIN)


def test_hebrew_transcript_is_right_to_left(page: Page, media: Path) -> None:
    transcribe(page, media, language="he")
    expect(page.locator("#segments")).to_have_attribute("dir", "rtl")  # while processing
    expect(page.locator("#job-status")).to_have_text("Done")

    expect(page.locator("#segments")).to_have_attribute("dir", "rtl")
    expect(page.locator("#segments")).to_have_attribute("lang", "he")
    expect(page.locator("#segments .segment").first).to_have_css("direction", "rtl")
    page.locator("#segments .segment").nth(3).locator(".word").first.click()
    expect(page.locator("#segments .segment.current")).to_have_count(1)
    shot(page, "ui-done.png")


def test_english_transcript_is_left_to_right(page: Page, media: Path) -> None:
    transcribe(page, media, language="en")
    expect(page.locator("#job-status")).to_have_text("Done")

    expect(page.locator("#segments")).to_have_attribute("dir", "ltr")
    expect(page.locator("#segments")).to_have_attribute("lang", "en")


def test_cancel_during_processing_shows_each_segment_once(page: Page, tmp_path: Path) -> None:
    # Fresh bytes: a file uploaded before would come back completed from the content cache.
    transcribe(page, tone(tmp_path / "other.wav", seconds=9))
    expect(page.locator("#segments .segment").nth(1)).to_be_visible()

    page.get_by_role("button", name="Cancel").click()

    expect(page.locator("#job-status")).to_have_text("Cancelled")
    starts = page.locator("#segments .segment").evaluate_all(
        "items => items.map(item => item.dataset.start)"
    )
    assert len(starts) == len(set(starts))


def test_no_console_errors_during_a_full_run(
    page: Page, media: Path, console_errors: list[str]
) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")
    page.locator("#segments .segment").nth(1).locator(".word").first.click()
    page.get_by_label("Follow playback").uncheck()

    assert console_errors == []
