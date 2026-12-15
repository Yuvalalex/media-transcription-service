"""AUTO_CONTEXT: a quick draft of the first minute feeds its names to the real pass (ADR 0020)."""

from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from app.engines.base import TranscriptionStopped
from app.engines.faster_whisper_engine import (
    AUTO_CONTEXT_SECONDS,
    SAMPLE_RATE,
    FasterWhisperEngine,
)


class StubModel:
    """Stands in for WhisperModel: records calls, answers the draft and the real pass."""

    def __init__(self, draft_text: str) -> None:
        self.draft_text = draft_text
        self.calls: list[dict[str, Any]] = []

    def transcribe(self, samples: np.ndarray, **options: Any) -> tuple[Any, Any]:
        self.calls.append({"samples": samples.size, **options})
        is_draft = not options["word_timestamps"]
        text = self.draft_text if is_draft else "final text"
        segment = SimpleNamespace(
            start=0.0,
            end=1.0,
            text=text,
            avg_logprob=-0.1,
            no_speech_prob=0.0,
            compression_ratio=1.0,
            words=[],
        )
        info = SimpleNamespace(language="en", language_probability=0.99, duration=70.0)
        return iter([segment]), info


@pytest.fixture
def wav(tmp_path: Path) -> Path:
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(np.zeros(70 * SAMPLE_RATE, dtype=np.int16).tobytes())
    return path


def engine_with(model: StubModel, *, auto_context: bool) -> FasterWhisperEngine:
    engine = FasterWhisperEngine("stub", auto_context=auto_context)
    engine._model = engine._pipeline = model
    return engine


def run(engine: FasterWhisperEngine, wav: Path, *, hotwords: str | None = None, stop=lambda: False):  # type: ignore[no-untyped-def]
    return engine.transcribe(wav, "en", lambda _: None, stop, hotwords=hotwords)


def test_auto_context_feeds_draft_terms_as_hotwords(wav: Path) -> None:
    model = StubModel("We deploy ArcGIS next to Kubernetes today")
    run(engine_with(model, auto_context=True), wav)

    draft, final = model.calls
    assert draft["samples"] == AUTO_CONTEXT_SECONDS * SAMPLE_RATE
    assert draft["beam_size"] == 1
    assert draft["hotwords"] is None
    assert final["samples"] == 70 * SAMPLE_RATE
    assert final["hotwords"] == "ArcGIS, Kubernetes"


def test_user_hotwords_skip_the_auto_context_draft(wav: Path) -> None:
    model = StubModel("ArcGIS")
    run(engine_with(model, auto_context=True), wav, hotwords="Knesset")

    assert len(model.calls) == 1
    assert model.calls[0]["hotwords"] == "Knesset"


def test_auto_context_off_runs_no_draft(wav: Path) -> None:
    model = StubModel("ArcGIS")
    run(engine_with(model, auto_context=False), wav)

    assert len(model.calls) == 1
    assert model.calls[0]["hotwords"] is None


def test_a_draft_without_terms_leaves_hotwords_empty(wav: Path) -> None:
    model = StubModel("nothing special here")
    run(engine_with(model, auto_context=True), wav)

    assert model.calls[1]["hotwords"] is None


def test_stopping_during_the_draft_skips_the_real_pass(wav: Path) -> None:
    model = StubModel("ArcGIS")
    with pytest.raises(TranscriptionStopped):
        run(engine_with(model, auto_context=True), wav, stop=lambda: True)

    assert len(model.calls) == 1
