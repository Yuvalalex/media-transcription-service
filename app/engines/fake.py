"""Deterministic engine for tests and local UI work: no model, no download."""

from __future__ import annotations

import math
import threading
import time
import wave
from pathlib import Path

import numpy as np

from app.domain.models import Segment, Transcript, Word
from app.domain.quality import flag_segment
from app.engines.base import OnSegment, Samples, ShouldStop, TranscriptionStopped

SAMPLE_RATE = 16000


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
        speech: list[tuple[float, float]] | None = None,
        unsure_offsets: set[int] | None = None,
        unsure_probability: float = 0.3,
        window_delay: float = 0.0,
        window_delays: dict[int, float] | None = None,
        window_error: Exception | None = None,
    ) -> None:
        # Window options (ADR 0020). Offsets are window starts rounded to whole seconds.
        self.speech = speech
        self.unsure_offsets = unsure_offsets or set()
        self.unsure_probability = unsure_probability
        self.window_delay = window_delay
        self.window_delays = window_delays or {}
        self.window_error = window_error
        self.window_offsets: list[float] = []
        self.window_threads: set[str] = set()
        self.max_active = 0  # high-water mark of windows running at once
        self._active = 0
        self._lock = threading.Lock()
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
        self.loaded = False
        self.calls: list[tuple[str | None, str | None]] = []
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

    def read_audio(self, audio: Path) -> Samples:
        """Silence as long as the WAV, or as long as the configured segments."""
        try:
            with wave.open(str(audio)) as wav:
                frames = wav.getnframes()
        except (OSError, EOFError, wave.Error):  # no real file: the test only wants a duration
            frames = round(self.segment_count * self.segment_seconds * SAMPLE_RATE)
        return np.zeros(frames, dtype=np.float32)

    def find_speech(self, samples: Samples) -> list[tuple[float, float]]:
        if self.speech is not None:
            return self.speech
        duration = samples.size / SAMPLE_RATE
        count = math.ceil(duration / self.segment_seconds - 1e-9)
        return [
            (i * self.segment_seconds, min((i + 1) * self.segment_seconds, duration))
            for i in range(count)
        ]

    def transcribe_window(
        self, samples: Samples, offset: float, language: str | None, hotwords: str | None
    ) -> tuple[list[Segment], str, float]:
        assert self.loaded, "load() must run before transcribe_window()"
        with self._lock:
            self.window_offsets.append(offset)
            self.window_threads.add(threading.current_thread().name)
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        try:
            time.sleep(self.window_delays.get(round(offset), self.window_delay))
            if self.window_error is not None:
                raise self.window_error
        finally:
            with self._lock:
                self._active -= 1
        probability = self.unsure_probability if round(offset) in self.unsure_offsets else 0.9
        count = max(1, round(samples.size / SAMPLE_RATE / self.segment_seconds))
        segments = []
        for index in range(count):
            start = offset + index * self.segment_seconds
            end = start + self.segment_seconds
            word = Word(word=f" At {start:g}.", start=start, end=end, probability=probability)
            segment = Segment(
                id=index, start=start, end=end, text=f"At {start:g}.", avg_logprob=-0.2,
                words=[word], model=self.model_name,
            )  # fmt: skip
            segments.append(flag_segment(segment))
        return segments, language or self.detected[0], 1.0 if language else self.detected[1]

    def transcribe(
        self,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None = None,
    ) -> Transcript:
        assert self.loaded, "load() must run before transcribe()"
        self.calls.append((language, hotwords))
        if self.transcribe_error is not None:
            raise self.transcribe_error
        segments: list[Segment] = []
        for index in range(self.segment_count):
            time.sleep(self.delay)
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
            segment = Segment(
                id=index,
                start=start,
                end=end,
                text=f"Segment {index + 1}.",
                avg_logprob=-0.2,
                words=words,
                model=self.model_name,
            )
            segments.append(segment)
            on_segment(segment)
            if should_stop():
                raise TranscriptionStopped
        return Transcript(
            language=language or self.detected[0],
            language_probability=1.0 if language else self.detected[1],
            duration=self.segment_count * self.segment_seconds,
            model=self.model_name,
            routed_by="requested" if language else "detected",
            segments=segments,
        )
