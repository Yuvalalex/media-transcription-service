"""UI round 1: theme, file chip, error dismiss, confidence timeline, empty state, copy, mobile."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from .conftest import SEGMENTS

pytestmark = pytest.mark.browser


def transcribe(page: Page, media: Path) -> None:
    page.locator("#file").set_input_files(media)
    page.get_by_role("button", name="Transcribe").click()


def test_theme_toggle_cycles_and_persists_across_reload(page: Page) -> None:
    html = page.locator("html")
    toggle = page.get_by_role("button", name=re.compile("Theme"))
    expect(html).not_to_have_attribute("data-theme", re.compile(".+"))

    toggle.click()
    expect(html).to_have_attribute("data-theme", "light")
    toggle.click()
    expect(html).to_have_attribute("data-theme", "dark")
    assert page.evaluate("localStorage.getItem('theme')") == "dark"

    page.reload()
    expect(html).to_have_attribute("data-theme", "dark")
    expect(page.get_by_role("button", name=re.compile("Theme: Dark"))).to_be_visible()

    page.get_by_role("button", name=re.compile("Theme")).click()
    expect(html).not_to_have_attribute("data-theme", re.compile(".+"))
    assert page.evaluate("localStorage.getItem('theme')") is None


def test_model_chip_says_ready_once_the_model_is_loaded(page: Page) -> None:
    expect(page.locator("#model-chip")).to_have_text("Ready")


def test_choosing_a_file_shows_a_chip_and_remove_clears_it(page: Page, media: Path) -> None:
    chip = page.locator("#file-chip")
    expect(chip).to_be_hidden()

    page.locator("#file").set_input_files(media)

    expect(chip).to_be_visible()
    expect(chip).to_contain_text("tone.wav")
    expect(chip).to_contain_text(re.compile(r"\d+(\.\d)? (KB|MB)"))

    page.get_by_role("button", name="Remove file").click()

    expect(chip).to_be_hidden()
    assert page.locator("#file").evaluate("input => input.files.length") == 0


def test_an_error_can_be_dismissed(page: Page) -> None:
    page.get_by_role("button", name="Transcribe").click()

    expect(page.get_by_role("alert")).to_contain_text("Choose a file first")

    page.get_by_role("button", name="Dismiss").click()

    expect(page.locator("#error")).to_be_hidden()


def test_confidence_timeline_has_a_slice_per_segment_and_slices_seek(
    page: Page, media: Path
) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")

    timeline = page.locator("#timeline")
    expect(timeline).to_have_attribute("role", "img")
    expect(timeline).to_have_attribute("aria-label", re.compile(rf"{SEGMENTS} segments"))
    expect(timeline.locator(".slice")).to_have_count(SEGMENTS)
    expect(timeline.locator(".slice.unsure")).to_have_count(SEGMENTS)  # every fake segment has one

    page.locator("#audio").evaluate("a => a.pause()")
    timeline.locator(".slice").nth(5).click()

    expect(page.locator("#segments .segment").nth(5)).to_have_class(re.compile(r"\bcurrent\b"))
    assert abs(page.locator("#audio").evaluate("a => a.currentTime") - 5.0) < 1.0


def test_empty_state_shows_before_a_job_and_hides_once_one_starts(page: Page, media: Path) -> None:
    expect(page.locator("#empty")).to_be_visible()
    expect(page.locator("#empty")).to_contain_text("Your transcript appears here")
    expect(page.locator("#job")).to_be_hidden()

    transcribe(page, media)

    expect(page.locator("#job")).to_be_visible()
    expect(page.locator("#empty")).to_be_hidden()


def test_copy_text_puts_the_plain_transcript_on_the_clipboard(page: Page, media: Path) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")

    page.get_by_role("button", name="Copy text").click()

    expect(page.locator("#copy-status")).to_have_text("Copied")
    copied = page.evaluate("navigator.clipboard.readText()")
    lines = copied.split("\n")
    assert len(lines) == SEGMENTS
    first = page.locator("#segments .segment .text").first.text_content() or ""
    assert " ".join(lines[0].split()) == " ".join(first.split())


@pytest.mark.parametrize("finished", [False, True])
def test_no_horizontal_overflow_on_a_phone_sized_screen(
    page: Page, media: Path, finished: bool
) -> None:
    page.set_viewport_size({"width": 390, "height": 800})
    if finished:
        transcribe(page, media)
        expect(page.locator("#job-status")).to_have_text("Done")

    assert page.evaluate("document.scrollingElement.scrollWidth") <= 390
