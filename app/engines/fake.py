"""Deterministic engine for tests and local UI work: no model, no download."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from app.domain.models import Segment, Transcript, Word
from app.engines.base import OnSegment, ShouldStop, TranscriptionStopped


class FakeEngine:
    def __init__(
        self,
        model_name: str = "fake",
        *,
        segment_count: int = 3,
        segment_seconds: float = 1.0,
        delay: float = 0.0,
        detected: tuple[str, float] = ("en", 0.99),
        load_error: Exception | None = None,
        transcribe_error: Exception | None = None,
        load_delay: float = 0.0,
        load_gate: threading.Event | None = None,
        low_confidence_words: bool = False,
        script: list[Segment] | None = None,
    ) -> None:
        self.model_name = model_name
        self.segment_count = segment_count
        self.segment_seconds = segment_seconds
        self.delay = delay
        self.detected = detected
        self.load_error = load_error
        self.transcribe_error = transcribe_error
        self.load_delay = load_delay
        self.load_gate = load_gate
        self.low_confidence_words = low_confidence_words
        self.script = script  # segments to return instead of generated ones
        self.loaded = False
        self.calls: list[tuple[str | None, str | None]] = []
        self.prompts: list[str | None] = []
        self.detect_calls = 0

    @property
    def model_names(self) -> list[str]:
        return [self.model_name]

    def load(self) -> None:
        if self.load_gate is not None:
            # A test holds the model "loading" until it releases the gate; the timeout stops a
            # test that raised before releasing it from hanging the run.
            self.load_gate.wait(timeout=30)
        time.sleep(self.load_delay)
        if self.load_error is not None:
            raise self.load_error
        self.loaded = True

    def detect_language(self, audio: Path) -> tuple[str, float]:
        self.detect_calls += 1
        return self.detected

    def transcribe(
        self,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        assert self.loaded, "load() must run before transcribe()"
        self.calls.append((language, hotwords))
        self.prompts.append(prompt)
        if self.transcribe_error is not None:
            raise self.transcribe_error
        planned = self.script if self.script is not None else self._generated()
        segments: list[Segment] = []
        for index, scripted in enumerate(planned):
            time.sleep(self.delay)
            segment = scripted.model_copy(update={"id": index})
            segments.append(segment)
            on_segment(segment)
            if should_stop():
                raise TranscriptionStopped
        return Transcript(
            language=language or self.detected[0],
            language_probability=1.0 if language else self.detected[1],
            duration=segments[-1].end if segments else 0.0,
            model=self.model_name,
            routed_by="requested" if language else "detected",
            segments=segments,
        )

    def _generated(self) -> list[Segment]:
        segments: list[Segment] = []
        for index in range(self.segment_count):
            start = index * self.segment_seconds
            end = start + self.segment_seconds
            if self.low_confidence_words:
                middle = start + self.segment_seconds / 2
                words = [
                    Word(word=" Segment", start=start, end=middle, probability=0.9),
                    Word(word=f" {index + 1}.", start=middle, end=end, probability=0.2),
                ]
            else:
                words = [Word(word=f" Segment {index + 1}.", start=start, end=end, probability=0.9)]
            segments.append(
                Segment(
                    id=index,
                    start=start,
                    end=end,
                    text=f"Segment {index + 1}.",
                    avg_logprob=-0.2,
                    words=words,
                )
            )
        return segments
