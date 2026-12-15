from __future__ import annotations

from pathlib import Path

import pytest

from app.domain.models import Segment
from app.engines.base import TranscriptionStopped
from app.engines.fake import FakeEngine


def test_reports_each_segment_and_returns_transcript() -> None:
    seen: list[Segment] = []
    engine = FakeEngine(segment_count=3, segment_seconds=2.0)
    engine.load()

    transcript = engine.transcribe(Path("a.wav"), "en", seen.append, lambda: False)

    assert [s.end for s in seen] == [2.0, 4.0, 6.0]
    assert transcript.segments == seen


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
