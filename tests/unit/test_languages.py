from __future__ import annotations

from faster_whisper.tokenizer import _LANGUAGE_CODES

from app.domain.languages import LANGUAGES, is_supported


def test_local_list_matches_faster_whisper() -> None:
    assert set(LANGUAGES) == set(_LANGUAGE_CODES)


def test_names_are_human_readable() -> None:
    assert LANGUAGES["he"] == "Hebrew"
    assert LANGUAGES["en"] == "English"


def test_is_supported() -> None:
    assert is_supported("he")
    assert not is_supported("xx")
