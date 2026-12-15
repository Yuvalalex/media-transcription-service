"""FasterWhisperEngine window methods, with a stub in place of the CTranslate2 model."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np

from app.engines.faster_whisper_engine import FasterWhisperEngine


def raw_segment(start: float, end: float, text: str, probability: float) -> SimpleNamespace:
    word = SimpleNamespace(word=text, start=start, end=end, probability=probability)
    return SimpleNamespace(
        start=start, end=end, text=f" {text} ", avg_logprob=-0.2, no_speech_prob=0.0,
        compression_ratio=1.0, words=[word],
    )  # fmt: skip


class StubModel:
    def __init__(self, segments: list[SimpleNamespace]) -> None:
        self.segments = segments
        self.options: dict[str, Any] = {}

    def transcribe(self, samples: Any, **options: Any) -> tuple[Any, SimpleNamespace]:
        self.options = options
        info = SimpleNamespace(language="he", language_probability=0.97)
        return iter(self.segments), info


def test_window_segments_carry_absolute_times_the_model_and_flags() -> None:
    engine = FasterWhisperEngine("tiny")
    engine._model = StubModel(
        [raw_segment(0.0, 2.0, "shalom", 0.2), raw_segment(2.0, 3.0, " ", 0.9)]
    )

    segments, language, probability = engine.transcribe_window(
        np.zeros(48000, dtype=np.float32), 10.0, None, "names"
    )

    assert [(s.id, s.start, s.end, s.text, s.model) for s in segments] == [
        (0, 10.0, 12.0, "shalom", "tiny")
    ]
    assert (segments[0].words[0].start, segments[0].words[0].end) == (10.0, 12.0)
    assert segments[0].flags == ["low_confidence"]
    assert (language, probability) == ("he", 0.97)
    options = engine._model.options
    assert options["vad_filter"] is False
    assert options["condition_on_previous_text"] is False
    assert options["hotwords"] == "names"


def test_find_speech_on_silence_finds_none() -> None:
    engine = FasterWhisperEngine("tiny")

    assert engine.find_speech(np.zeros(16000 * 3, dtype=np.float32)) == []
