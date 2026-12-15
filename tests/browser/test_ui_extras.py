"""UI extras: record from the microphone, a saved term dictionary, playback speed."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from .conftest import OpenPage

pytestmark = pytest.mark.browser

TRACK_SPY = """
window.__streams = [];
const realGetUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
navigator.mediaDevices.getUserMedia = async (constraints) => {
  const stream = await realGetUserMedia(constraints);
  window.__streams.push(stream);
  return stream;
};
"""
DENY_MICROPHONE = """
navigator.mediaDevices.getUserMedia = () =>
  Promise.reject(new DOMException("denied", "NotAllowedError"));
"""
NO_RECORDER = "delete window.MediaRecorder;"


def seed(key: str, value: object) -> str:
    literal = json.dumps(json.dumps(value))  # a JS string literal holding the JSON
    return f"if (localStorage.getItem('{key}') === null) localStorage.setItem('{key}', {literal});"


def saved_terms(page: Page) -> list[str]:
    stored = page.evaluate("localStorage.getItem('hotwordsDictionary')") or "[]"
    terms: list[str] = json.loads(stored)
    return terms


def transcribe(page: Page, media: Path) -> None:
    page.locator("#file").set_input_files(media)
    page.get_by_role("button", name="Transcribe", exact=True).click()
    expect(page.locator("#job-status")).to_have_text("Done", timeout=15000)


# ---------- record from the microphone ----------


def test_recording_fills_the_file_chip_and_the_recording_uploads(open_page: OpenPage) -> None:
    page = open_page(init_script=TRACK_SPY)

    page.get_by_role("button", name="Record", exact=True).click()
    stop = page.get_by_role("button", name="Stop", exact=True)
    expect(stop).to_be_visible()
    expect(page.locator("#record-time")).to_have_text("00:01", timeout=5000)
    stop.click()

    expect(page.locator("#file-name")).to_have_text(re.compile(r"^recording-.+\.(webm|ogg)$"))
    expect(page.get_by_role("button", name="Record", exact=True)).to_be_visible()
    page.get_by_role("button", name="Transcribe", exact=True).click()
    expect(page.locator("#job-status")).to_have_text("Done", timeout=15000)
    expect(page.locator("#job-file")).to_contain_text("recording-")


def test_stopping_a_recording_releases_the_microphone(open_page: OpenPage) -> None:
    page = open_page(init_script=TRACK_SPY)

    page.get_by_role("button", name="Record", exact=True).click()
    expect(page.get_by_role("button", name="Stop", exact=True)).to_be_visible()
    page.get_by_role("button", name="Stop", exact=True).click()
    expect(page.locator("#file-name")).to_contain_text("recording-")

    states = page.evaluate(
        "window.__streams.flatMap((s) => s.getTracks().map((t) => t.readyState))"
    )
    assert states
    assert set(states) == {"ended"}


def test_a_denied_microphone_shows_a_clear_error_and_keeps_the_button(
    open_page: OpenPage,
) -> None:
    page = open_page(init_script=DENY_MICROPHONE)

    page.get_by_role("button", name="Record", exact=True).click()

    expect(page.locator("#error-message")).to_contain_text("Microphone access was denied")
    expect(page.get_by_role("button", name="Record", exact=True)).to_be_visible()
    expect(page.locator("#file-chip")).to_be_hidden()


def test_the_record_button_is_hidden_when_the_browser_cannot_record(
    open_page: OpenPage,
) -> None:
    page = open_page(init_script=NO_RECORDER)

    expect(page.locator("#record")).to_be_hidden()


# ---------- saved terms ----------


def open_advanced(page: Page) -> None:
    """Saved terms live in the closed Advanced drawer with the hotwords field."""
    page.locator("#advanced summary").click()


def test_saved_terms_prefill_an_empty_field_after_a_reload(page: Page) -> None:
    open_advanced(page)
    page.locator("#hotwords").fill("ArcGIS, Verbatim")
    page.get_by_role("button", name="Save terms").click()

    expect(page.locator("#terms .term")).to_have_text(["ArcGIS", "Verbatim"])
    assert saved_terms(page) == ["ArcGIS", "Verbatim"]

    page.reload()

    expect(page.locator("#hotwords")).to_have_value("ArcGIS, Verbatim")
    expect(page.locator("#terms .term")).to_have_count(2)


def test_saving_terms_splits_trims_and_dedupes_without_regard_to_case(page: Page) -> None:
    open_advanced(page)
    page.locator("#hotwords").fill("GIS,  gis , ArcGIS ,, Gis")
    page.get_by_role("button", name="Save terms").click()

    assert saved_terms(page) == ["GIS", "ArcGIS"]


def test_saving_terms_keeps_at_most_forty(page: Page) -> None:
    open_advanced(page)
    page.locator("#hotwords").fill(", ".join(f"t{n}" for n in range(60)))
    page.get_by_role("button", name="Save terms").click()

    assert len(saved_terms(page)) == 40


def test_saving_terms_keeps_the_joined_list_within_the_field_limit(page: Page) -> None:
    open_advanced(page)
    page.locator("#hotwords").fill(", ".join(f"word-{n:03d}-{'x' * 20}" for n in range(30)))
    page.get_by_role("button", name="Save terms").click()

    assert len(", ".join(saved_terms(page))) <= 500


def test_removing_a_chip_updates_storage_and_survives_a_reload(open_page: OpenPage) -> None:
    page = open_page(init_script=seed("hotwordsDictionary", ["ArcGIS", "Verbatim"]))
    expect(page.locator("#terms .term")).to_have_count(2)
    open_advanced(page)

    page.get_by_role("button", name="Remove ArcGIS").click()

    expect(page.locator("#terms .term")).to_have_text(["Verbatim"])
    assert saved_terms(page) == ["Verbatim"]
    page.reload()
    expect(page.locator("#terms .term")).to_have_text(["Verbatim"])


def test_a_saved_term_chip_adds_the_term_to_the_field_once(open_page: OpenPage) -> None:
    page = open_page(init_script=seed("hotwordsDictionary", ["ArcGIS", "Verbatim"]))
    open_advanced(page)
    page.locator("#hotwords").fill("")

    page.get_by_role("button", name="Add ArcGIS").click()
    page.get_by_role("button", name="Add ArcGIS").click()

    expect(page.locator("#hotwords")).to_have_value("ArcGIS")


def test_prefill_never_overwrites_what_the_user_already_typed(open_page: OpenPage) -> None:
    page = open_page(init_script=seed("hotwordsDictionary", ["ArcGIS"]))
    open_advanced(page)

    # The field is prefilled on load; clearing and typing is the user's choice and sticks.
    page.locator("#hotwords").fill("Mine")
    page.get_by_role("button", name="Save terms").click()

    assert saved_terms(page) == ["ArcGIS", "Mine"]
    expect(page.locator("#hotwords")).to_have_value("Mine")


def test_a_term_that_looks_like_markup_is_shown_as_text(open_page: OpenPage) -> None:
    page = open_page(init_script=seed("hotwordsDictionary", ["<img src=x onerror=alert(1)>"]))

    expect(page.locator("#terms .term")).to_have_text(["<img src=x onerror=alert(1)>"])
    expect(page.locator("#terms img")).to_have_count(0)


def test_saved_terms_are_sent_with_the_upload(page: Page, media: Path) -> None:
    open_advanced(page)
    page.locator("#hotwords").fill("ArcGIS")
    page.get_by_role("button", name="Save terms").click()
    page.reload()  # the drawer is closed again: saved terms are sent without opening it

    with page.expect_response("**/api/v1/transcriptions") as response_info:
        page.locator("#file").set_input_files(media)
        page.get_by_role("button", name="Transcribe", exact=True).click()

    job_id = response_info.value.json()["id"]
    job = page.evaluate(
        "(id) => fetch(`/api/v1/transcriptions/${id}`).then((r) => r.json())", job_id
    )
    assert job["hotwords"] == "ArcGIS"


# ---------- playback speed ----------


def test_the_speed_selector_sets_the_playback_rate_and_remembers_it(
    page: Page, media: Path
) -> None:
    transcribe(page, media)

    page.locator("#speed").select_option("1.5")

    assert page.evaluate("document.getElementById('audio').playbackRate") == 1.5
    assert page.evaluate("localStorage.getItem('playbackRate')") == "1.5"


def test_a_new_upload_starts_at_the_chosen_speed(page: Page, media: Path) -> None:
    transcribe(page, media)
    page.locator("#speed").select_option("2")

    page.locator("#delete").click()
    transcribe(page, media)

    expect(page.locator("#speed")).to_have_value("2")
    assert page.evaluate("document.getElementById('audio').playbackRate") == 2


def test_the_chosen_speed_is_selected_again_after_a_reload(open_page: OpenPage) -> None:
    page = open_page(init_script=seed("playbackRate", 0.75))

    expect(page.locator("#speed")).to_have_value("0.75")


def test_an_unknown_stored_speed_falls_back_to_normal(open_page: OpenPage) -> None:
    page = open_page(init_script="localStorage.setItem('playbackRate', '9');")

    expect(page.locator("#speed")).to_have_value("1")


def test_the_speed_selector_has_hebrew_labels(open_page: OpenPage) -> None:
    page = open_page(init_script="localStorage.setItem('ui-lang', 'he');")

    expect(page.locator("label.speed > span")).to_have_text("מהירות")  # inside the hidden job panel
    expect(page.get_by_role("button", name="הקלטה")).to_be_visible()
    open_advanced(page)
    expect(page.get_by_role("button", name="שמירת מונחים")).to_be_visible()
