from __future__ import annotations

import threading
from pathlib import Path

import pytest

from app.domain.models import Segment
from app.engines.base import TranscriptionStopped
from app.engines.fake import FakeEngine


def test_load_waits_for_the_gate() -> None:
    gate = threading.Event()
    engine = FakeEngine(load_gate=gate)
    loader = threading.Thread(target=engine.load)
    loader.start()

    loader.join(timeout=0.1)
    assert engine.loaded is False

    gate.set()
    loader.join(timeout=2)
    assert engine.loaded is True


def test_reports_each_segment_and_returns_transcript() -> None:
    seen: list[Segment] = []
    engine = FakeEngine(segment_count=3, segment_seconds=2.0)
    engine.load()

    transcript = engine.transcribe(Path("a.wav"), "en", seen.append, lambda: False)

    assert [s.end for s in seen] == [2.0, 4.0, 6.0]
    assert transcript.segments == seen


def test_low_confidence_words_split_each_segment_in_two() -> None:
    engine = FakeEngine(segment_count=1, segment_seconds=2.0, low_confidence_words=True)
    engine.load()

    segment = engine.transcribe(Path("a.wav"), "en", lambda _: None, lambda: False).segments[0]

    assert segment.text == "Segment 1."
    assert [(w.word, w.start, w.end, w.probability) for w in segment.words] == [
        (" Segment", 0.0, 1.0, 0.9),
        (" 1.", 1.0, 2.0, 0.2),
    ]


def test_words_default_to_one_confident_word_per_segment() -> None:
    engine = FakeEngine(segment_count=1)
    engine.load()

    segment = engine.transcribe(Path("a.wav"), "en", lambda _: None, lambda: False).segments[0]

    assert [w.probability for w in segment.words] == [0.9]


def test_should_stop_interrupts_between_segments() -> None:
    seen: list[Segment] = []
    engine = FakeEngine(segment_count=5)
    engine.load()

    with pytest.raises(TranscriptionStopped):
        engine.transcribe(Path("a.wav"), "en", seen.append, lambda: len(seen) >= 2)

    assert len(seen) == 2


def test_configured_failure_is_raised() -> None:
    engine = FakeEngine(transcribe_error=RuntimeError("boom"))
    engine.load()

    with pytest.raises(RuntimeError, match="boom"):
        engine.transcribe(Path("a.wav"), None, lambda _: None, lambda: False)
