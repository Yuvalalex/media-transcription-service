"""UI round 2: recent jobs, keyboard shortcuts, find in transcript, Hebrew / English UI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests.media_fixtures import tone

from .conftest import SEGMENTS, OpenPage

pytestmark = pytest.mark.browser

GHOST = json.dumps(
    [{"id": "no-such-job", "name": "ghost.wav", "size": 1, "created_at": "2026-01-01T00:00:00Z"}]
)
SEED_GHOST = (
    f"if (localStorage.getItem('jobs') === null) localStorage.setItem('jobs', {json.dumps(GHOST)});"
)
HEBREW_UI = "localStorage.setItem('ui-lang', 'he');"


def transcribe(page: Page, media: Path, name: str = "Transcribe") -> None:
    page.locator("#file").set_input_files(media)
    page.get_by_role("button", name=name, exact=True).click()


def finish(page: Page, media: Path) -> None:
    transcribe(page, media)
    expect(page.locator("#job-status")).to_have_text("Done")
    page.evaluate("document.activeElement.blur()")


# ---------- recent jobs ----------


def test_an_accepted_upload_appears_in_recent_and_survives_a_reload(
    page: Page, media: Path
) -> None:
    expect(page.locator("#history-empty")).to_have_text("No transcriptions yet")

    finish(page, media)

    item = page.locator("#history .history-item")
    expect(item).to_have_count(1)
    expect(item).to_contain_text("tone.wav")
    expect(item).to_have_attribute("aria-current", "true")
    expect(page.locator("#history-empty")).to_be_hidden()

    page.reload()

    expect(page.locator("#history .history-item")).to_have_count(1)
    expect(page.locator("#history .pill")).to_have_text("Done")
    expect(page.locator("#job")).to_be_hidden()


def test_reopening_a_recent_job_shows_the_transcript_and_the_playback_note(
    page: Page, media: Path
) -> None:
    finish(page, media)
    page.reload()

    page.locator("#history .history-item").click()

    expect(page.locator("#job-status")).to_have_text("Done")
    expect(page.locator("#job-file")).to_have_text("tone.wav")
    expect(page.locator("#segments .segment")).to_have_count(SEGMENTS)
    expect(page.locator("#playback-note")).to_have_text(
        "Playback is available only in the tab you uploaded from"
    )
    expect(page.locator("#audio")).to_be_hidden()
    expect(page.locator("#playhead")).to_be_hidden()
    expect(page.locator("#history .history-item")).to_have_attribute("aria-current", "true")
    page.locator("#segments .word").first.click()  # no player: nothing happens, no error


def test_deleting_a_job_removes_it_from_recent(page: Page, media: Path) -> None:
    finish(page, media)

    page.get_by_role("button", name="Delete").click()

    expect(page.locator("#history .history-item")).to_have_count(0)
    expect(page.locator("#history-empty")).to_be_visible()
    assert json.loads(page.evaluate("localStorage.getItem('jobs')")) == []


def test_a_job_the_server_no_longer_knows_is_dropped_from_recent_silently(
    open_page: OpenPage,
) -> None:
    page = open_page(init_script=SEED_GHOST)

    expect(page.locator("#history-empty")).to_be_visible()
    expect(page.locator("#history .history-item")).to_have_count(0)
    expect(page.locator("#error")).to_be_hidden()
    assert json.loads(page.evaluate("localStorage.getItem('jobs')")) == []


def test_recent_keeps_the_newest_first(page: Page, media: Path, tmp_path: Path) -> None:
    finish(page, media)
    finish(page, tone(tmp_path / "second.wav", seconds=3))

    items = page.locator("#history .history-name")
    expect(items).to_have_text(["second.wav", "tone.wav"])


# ---------- keyboard ----------


def test_space_toggles_playback_and_arrow_right_seeks_forward(page: Page, media: Path) -> None:
    finish(page, media)
    audio = page.locator("#audio")

    page.keyboard.press("Space")
    expect(audio).to_have_js_property("paused", False)
    page.keyboard.press("Space")
    expect(audio).to_have_js_property("paused", True)

    before = audio.evaluate("a => a.currentTime")
    page.keyboard.press("ArrowRight")
    page.wait_for_function(
        "t => document.getElementById('audio').currentTime > t", arg=before + 4.5
    )
    page.keyboard.press("j")
    page.wait_for_function(
        "t => document.getElementById('audio').currentTime < t", arg=before + 1.5
    )


def test_typing_a_space_in_the_hotwords_field_does_not_toggle_playback(
    page: Page, media: Path
) -> None:
    finish(page, media)

    page.locator("#advanced summary").click()
    page.locator("#hotwords").click()
    page.keyboard.type("Ada Lovelace")

    expect(page.locator("#hotwords")).to_have_value("Ada Lovelace")
    expect(page.locator("#audio")).to_have_js_property("paused", True)


def test_question_mark_opens_the_shortcuts_dialog_and_escape_closes_it(page: Page) -> None:
    dialog = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(dialog).to_be_hidden()

    page.keyboard.press("?")
    expect(dialog).to_be_visible()

    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def test_the_header_button_opens_the_dialog_and_focus_returns_to_it(page: Page) -> None:
    opener = page.get_by_role("button", name="Keyboard shortcuts")
    opener.click()
    expect(page.get_by_role("dialog")).to_be_visible()

    page.get_by_role("button", name="Close").click()

    expect(page.get_by_role("dialog")).to_be_hidden()
    expect(opener).to_be_focused()


# ---------- find ----------


def test_find_highlights_matches_reports_the_count_and_enter_moves_the_active_one(
    page: Page, media: Path
) -> None:
    finish(page, media)
    page.keyboard.press("/")
    find = page.get_by_role("searchbox", name="Find in transcript")
    expect(find).to_be_focused()

    find.fill("SEGMENT")

    expect(page.locator("#segments .word.match")).to_have_count(SEGMENTS)
    expect(page.locator("#find-count")).to_have_text(f"{SEGMENTS} matches")

    page.keyboard.press("Enter")
    active = page.locator("#segments .word.match.active")
    expect(active).to_have_count(1)
    expect(page.locator("#segments .segment").nth(0).locator(".active")).to_have_count(1)
    page.keyboard.press("Enter")
    expect(page.locator("#segments .segment").nth(1).locator(".active")).to_have_count(1)
    page.keyboard.press("Shift+Enter")
    expect(page.locator("#segments .segment").nth(0).locator(".active")).to_have_count(1)

    find.fill("")
    expect(page.locator("#segments .word.match")).to_have_count(0)
    expect(page.locator("#find-count")).to_have_text("")


def test_find_says_when_nothing_matches(page: Page, media: Path) -> None:
    finish(page, media)

    page.get_by_role("searchbox", name="Find in transcript").fill("zzz")

    expect(page.locator("#find-count")).to_have_text("No matches")


# ---------- Hebrew / English UI ----------


def test_switching_to_hebrew_mirrors_the_page_translates_it_and_persists(page: Page) -> None:
    html = page.locator("html")
    expect(html).to_have_attribute("lang", "en")

    page.get_by_role("button", name="עברית").click()

    expect(html).to_have_attribute("dir", "rtl")
    expect(html).to_have_attribute("lang", "he")
    expect(page.get_by_role("button", name="תמלול", exact=True)).to_be_visible()
    expect(page.locator("#history-empty")).to_have_text("עדיין אין תמלולים")
    assert page.evaluate("localStorage.getItem('ui-lang')") == "he"

    page.reload()
    expect(html).to_have_attribute("dir", "rtl")
    expect(page.get_by_role("button", name="תמלול", exact=True)).to_be_visible()

    page.get_by_role("button", name="English").click()

    expect(html).to_have_attribute("lang", "en")
    expect(html).not_to_have_attribute("dir", "rtl")
    expect(page.get_by_role("button", name="Transcribe", exact=True)).to_be_visible()


def test_a_hebrew_browser_gets_the_hebrew_ui_by_default(open_page: OpenPage) -> None:
    page = open_page(locale="he-IL")

    expect(page.locator("html")).to_have_attribute("lang", "he")


def test_a_saved_english_choice_beats_a_hebrew_browser(open_page: OpenPage) -> None:
    page = open_page(locale="he-IL", init_script="localStorage.setItem('ui-lang', 'en');")

    expect(page.locator("html")).to_have_attribute("lang", "en")


def test_the_transcript_direction_follows_the_transcript_not_the_ui_language(
    page: Page, media: Path
) -> None:
    page.get_by_role("button", name="עברית").click()
    page.locator("#advanced summary").click()
    page.locator("#language").select_option("en")
    transcribe(page, media, name="תמלול")

    expect(page.locator("#job-status")).to_have_text("הושלם")
    expect(page.locator("#segments")).to_have_attribute("dir", "ltr")
    expect(page.locator("#segments")).to_have_attribute("lang", "en")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")


def test_no_console_errors_during_a_full_run_in_the_hebrew_ui(
    open_page: OpenPage, media: Path, console_errors: list[str]
) -> None:
    page = open_page(init_script=HEBREW_UI)
    page.locator("#advanced summary").click()
    page.locator("#language").select_option("he")
    transcribe(page, media, name="תמלול")
    expect(page.locator("#job-status")).to_have_text("הושלם")

    page.locator("#segments .word").first.click()
    page.get_by_role("searchbox").fill("segment")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="קיצורי מקלדת").click()
    page.keyboard.press("Escape")
    page.reload()
    page.locator("#history .history-item").click()
    expect(page.locator("#job-status")).to_have_text("הושלם")

    assert console_errors == []


# ---------- header on a phone ----------


@pytest.mark.parametrize("lang", ["en", "he"])
def test_the_header_buttons_fit_a_390px_screen_with_slack_for_wider_fonts(
    open_page: OpenPage, lang: str
) -> None:
    page = open_page(init_script=f"localStorage.setItem('ui-lang', '{lang}');", width=390)

    used = page.evaluate(
        """() => [...document.querySelectorAll('.topbar-inner > *')]
            .reduce((sum, el) => sum + el.getBoundingClientRect().width, 0)"""
    )
    assert used <= 390 - 2 * 16 - 30  # padding, plus slack for wider CI fonts
    assert page.evaluate("document.scrollingElement.scrollWidth") <= 390


def test_the_page_never_scrolls_sideways_in_hebrew_on_a_phone(
    open_page: OpenPage, media: Path
) -> None:
    page = open_page(init_script=HEBREW_UI, width=390)
    transcribe(page, media, name="תמלול")
    expect(page.locator("#job-status")).to_have_text("הושלם")

    assert page.evaluate("document.scrollingElement.scrollWidth") <= 390
