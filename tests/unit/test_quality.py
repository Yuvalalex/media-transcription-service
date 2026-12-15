from __future__ import annotations

from app.domain.models import Segment, Word
from app.domain.quality import flag_segment


def _segment(**fields: object) -> Segment:
    return Segment.model_validate({"id": 0, "start": 0, "end": 1, "text": "hi", **fields})


def test_clean_segment_has_no_flags() -> None:
    assert flag_segment(_segment(avg_logprob=-0.2, words=[])).flags == []


def test_repetitive_text_is_possible_hallucination() -> None:
    assert "possible_hallucination" in flag_segment(_segment(compression_ratio=2.6)).flags


def test_quiet_and_unsure_is_possible_hallucination() -> None:
    flagged = flag_segment(_segment(no_speech_prob=0.7, avg_logprob=-1.2))

    assert flagged.flags == ["possible_hallucination", "low_confidence"]


def test_speech_probability_alone_is_not_a_hallucination() -> None:
    assert flag_segment(_segment(no_speech_prob=0.7, avg_logprob=-0.3)).flags == []


def test_low_word_probability_is_low_confidence() -> None:
    words = [Word(word="x", start=0, end=1, probability=0.3)] * 3

    assert flag_segment(_segment(words=words)).flags == ["low_confidence"]


def test_flagging_does_not_change_the_text() -> None:
    original = _segment(compression_ratio=3.0)

    assert flag_segment(original).text == original.text
