"""The live transcript UI (ADR 0017) driven in headless Chromium against a real server.

Needs the Playwright Chromium (`uv run playwright install chromium`); run with `make browser`.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests.media_fixtures import tone

from .conftest import SEGMENTS

pytestmark = pytest.mark.browser

PLAIN = re.compile(r"\bplain\b")
# Set UI_SHOTS=<dir> to save README screenshots from the run.
SHOTS = os.environ.get("UI_SHOTS")


def shot(page: Page, name: str) -> None:
    if SHOTS:
        page.screenshot(path=Path(SHOTS) / name)


def transcribe(page: Page, media: Path, language: str = "") -> None:
    if language:
        page.locator("#advanced summary").click()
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


def test_a_finished_job_shows_one_speed_line_and_the_model_of_each_segment(
    page: Page, tmp_path: Path
) -> None:
    # Fresh bytes: a cache hit ran no model, so it shows no speed line.
    transcribe(page, tone(tmp_path / "speed.wav", seconds=5))

    expect(page.locator("#job-status")).to_have_text("Done")
    expect(page.locator("#run-speed")).to_contain_text("real time")
    expect(page.locator("#run-speed")).to_contain_text("first words in")
    expect(page.locator("#run-speed")).to_contain_text("models: fake")
    expect(page.locator("#segments .segment").first).to_have_attribute("title", "Model: fake")


def test_live_segments_arrive_over_the_events_stream(page: Page, tmp_path: Path) -> None:
    requested: list[str] = []
    page.on("request", lambda request: requested.append(request.url))

    transcribe(page, tone(tmp_path / "streamed.wav", seconds=7))
    expect(page.locator("#segments .segment").nth(1)).to_be_visible()
    expect(page.locator("#job-status")).to_have_text("Done")

    assert any("/events?segments_from=" in url for url in requested)
    polls = [url for url in requested if "/transcriptions/" in url and "segments_from" in url]
    assert not any("/events" not in url for url in polls)  # no polling while the stream is up
    expect(page.locator("#segments .segment")).to_have_count(SEGMENTS)


def test_context_field_is_labelled_for_names_and_terms(page: Page) -> None:
    page.locator("#advanced summary").click()
    expect(page.locator("label[for=hotwords]")).to_have_text("Context / special words (optional)")
    expect(page.locator("#hotwords")).to_have_attribute(
        "placeholder", "Names, acronyms and terms, e.g. Verbatim, GIS, ArcGIS"
    )
