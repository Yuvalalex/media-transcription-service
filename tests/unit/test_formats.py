from __future__ import annotations

import json

import pytest

from app.domain.formats import format_timestamp, render, to_json, to_srt, to_txt, to_vtt
from app.domain.models import Segment, Transcript, Word


def _transcript(*segments: Segment) -> Transcript:
    return Transcript(
        language="en",
        language_probability=0.98,
        duration=12.0,
        model="tiny",
        routed_by="detected",
        segments=list(segments),
    )


ASK = Segment(id=0, start=0.0, end=2.5, text="And so my fellow Americans,")
NOT = Segment(
    id=1,
    start=2.5,
    end=3661.0004,
    text="ask not",
    words=[Word(word=" ask", start=2.5, end=2.9, probability=0.9)],
)


@pytest.mark.parametrize(
    ("seconds", "separator", "expected"),
    [
        (0, ",", "00:00:00,000"),
        (1.5, ".", "00:00:01.500"),
        (59.9996, ",", "00:01:00,000"),
        (3661.25, ",", "01:01:01,250"),
        (360000.0, ".", "100:00:00.000"),
        (-1, ",", "00:00:00,000"),
    ],
)
def test_format_timestamp(seconds: float, separator: str, expected: str) -> None:
    assert format_timestamp(seconds, separator) == expected


def test_txt_joins_segment_text() -> None:
    assert to_txt(_transcript(ASK, NOT)) == "And so my fellow Americans, ask not\n"


def test_srt_numbers_cues_from_one_with_comma_milliseconds() -> None:
    assert to_srt(_transcript(ASK, NOT)) == (
        "1\n00:00:00,000 --> 00:00:02,500\nAnd so my fellow Americans,\n\n"
        "2\n00:00:02,500 --> 01:01:01,000\nask not\n"
    )


def test_vtt_has_header_and_dot_milliseconds() -> None:
    assert to_vtt(_transcript(ASK)) == (
        "WEBVTT\n\n00:00:00.000 --> 00:00:02.500\nAnd so my fellow Americans,\n"
    )


def test_cue_text_cannot_end_a_cue_early() -> None:
    tricky = Segment(id=0, start=0, end=1, text="line one\n\nline --> two")

    assert "line one line -> two" in to_srt(_transcript(tricky))
    assert "line one line -> two" in to_vtt(_transcript(tricky))


def test_empty_transcript() -> None:
    empty = _transcript()

    assert to_txt(empty) == ""
    assert to_srt(empty) == ""
    assert to_vtt(empty) == "WEBVTT\n"


def test_json_keeps_words_and_metadata() -> None:
    data = json.loads(to_json(_transcript(ASK, NOT)))

    assert data["language"] == "en"
    assert data["text"] == "And so my fellow Americans, ask not"
    assert data["segments"][1]["words"][0] == {
        "word": " ask",
        "start": 2.5,
        "end": 2.9,
        "probability": 0.9,
    }


def test_render_dispatches_by_format() -> None:
    transcript = _transcript(ASK)

    assert render(transcript, "srt") == to_srt(transcript)
    with pytest.raises(ValueError, match="docx"):
        render(transcript, "docx")
