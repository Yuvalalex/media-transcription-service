"""Zero-touch default screen: only the drop zone and Transcribe show; the rest hides in Advanced."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.browser


def test_default_screen_hides_language_and_context_behind_advanced(page: Page) -> None:
    expect(page.locator("#advanced")).not_to_have_attribute("open", "")
    expect(page.locator("#language")).to_be_hidden()
    expect(page.locator("#hotwords")).to_be_hidden()
    expect(page.locator("#submit")).to_be_visible()


def test_opening_advanced_shows_language_and_context_fields(page: Page) -> None:
    page.locator("#advanced summary").click()

    expect(page.locator("#advanced")).to_have_attribute("open", "")
    expect(page.locator("#language")).to_be_visible()
    expect(page.locator("#hotwords")).to_be_visible()


def test_hebrew_ui_labels_the_advanced_drawer(page: Page) -> None:
    expect(page.locator("#advanced summary")).to_have_text("Advanced")

    page.locator("#lang-toggle").click()

    expect(page.locator("#advanced summary")).to_have_text("מתקדם")


def test_upload_with_drawer_closed_still_transcribes(page: Page, media: Path) -> None:
    page.locator("#file").set_input_files(media)
    page.get_by_role("button", name="Transcribe", exact=True).click()

    expect(page.locator("#job-status")).to_have_text("Done")
    expect(page.locator("#advanced")).not_to_have_attribute("open", "")
