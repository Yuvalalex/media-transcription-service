"""The real engine on real speech: Whisper `tiny` (downloads ~75 MB once). Run with `make e2e`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.domain.formats import to_srt
from app.domain.models import Segment
from app.engines.faster_whisper_engine import FasterWhisperEngine
from app.engines.routing import RoutingEngine
from app.services.media import Media
from tests import media_fixtures as fx

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def engine() -> RoutingEngine:
    routing = RoutingEngine(FasterWhisperEngine("tiny"), None)
    routing.load()
    return routing


def _normalized(source: Path, tmp_path: Path) -> tuple[Path, float]:
    media = Media()
    info = media.probe(source)
    wav = tmp_path / "audio.wav"
    media.to_wav16k_mono(source, wav, info.duration)
    return wav, info.duration


def test_jfk_short(engine: RoutingEngine, tmp_path: Path) -> None:
    wav, _ = _normalized(fx.JFK, tmp_path)

    transcript = engine.transcribe(wav, None, lambda _: None, lambda: False)

    text = transcript.text.lower()
    assert "ask not" in text
    assert "your country" in text
    assert transcript.language == "en"
    assert transcript.routed_by == "detected"
    assert all(segment.words for segment in transcript.segments)


def test_three_minutes_crosses_whisper_windows(engine: RoutingEngine, tmp_path: Path) -> None:
    source = fx.repeated_jfk(tmp_path / "long.wav", times=8, gap_seconds=10.0)
    wav, duration = _normalized(source, tmp_path)
    progress: list[float] = []

    def on_segment(segment: Segment) -> None:
        progress.append(segment.end / duration)

    transcript = engine.transcribe(wav, "en", on_segment, lambda: False)

    # tiny's temperature fallback sometimes hears "asked not": the claim is 8 repetitions.
    assert len(re.findall(r"\bask(?:ed)? not\b", transcript.text.lower())) == 8
    starts = [s.start for s in transcript.segments]
    assert starts == sorted(starts)
    # The file ends with 10 s of silence, so the last segment ends about 10 s before the end.
    assert progress[-1] == pytest.approx(1.0 - 10 / duration, abs=0.05)
    # Each repetition is jfk + 10 s of silence: the word "ask" must recur at that period (±1 s).
    period = Media().probe(fx.JFK).duration + 10.0
    # "ask" is said twice per repetition ("ask not ... ask what"): take the first of each pair.
    words = [w for s in transcript.segments for w in s.words]
    asks = [w.start for w in words if w.word.strip(" ,.").lower() in {"ask", "asked"}][::2]
    assert len(asks) == 8
    for k, start in enumerate(asks):
        assert start == pytest.approx(asks[0] + k * period, abs=1.0)
    assert to_srt(transcript).count(" --> ") == len(transcript.segments)
