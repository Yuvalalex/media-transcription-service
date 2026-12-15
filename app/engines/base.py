"""The engine seam: everything model-specific lives behind this contract.

Adapters: `FasterWhisperEngine` (real), `FakeEngine` (tests), `RoutingEngine` (ADR 0013),
`WindowPoolEngine` (ADR 0020, drives `WindowModel`s).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from app.domain.models import Segment, Transcript

OnSegment = Callable[[Segment], None]
ShouldStop = Callable[[], bool]


class TranscriptionStopped(Exception):
    """Raised by an engine when `should_stop()` returned true between segments (ADR 0007)."""


class Engine(Protocol):
    @property
    def model_names(self) -> list[str]:
        """Models this engine runs, for `/config` and logs."""

    def load(self) -> None:
        """Load weights. Slow: callers run it in a thread."""

    def transcribe(
        self,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None = None,
    ) -> Transcript:
        """Transcribe normalized audio. Calls `on_segment` after each segment, then
        `should_stop`; raises `TranscriptionStopped` if it returns true."""


class LanguageDetector(Protocol):
    def detect_language(self, audio: Path) -> tuple[str, float]:
        """Language code and probability from the first 30 s of speech."""


class DetectingEngine(Engine, LanguageDetector, Protocol):
    """An engine that can also detect the language (the general model in ADR 0013)."""


Samples = np.ndarray[Any, np.dtype[np.float32]]  # 16 kHz mono float32


class WindowModel(Protocol):
    """A model that transcribes one in-memory window at a time (ADR 0020).

    `WindowPoolEngine` drives it from several threads, so the methods must be thread-safe.
    """

    @property
    def model_names(self) -> list[str]: ...

    def load(self) -> None: ...

    def detect_language(self, audio: Path) -> tuple[str, float]: ...

    def read_audio(self, audio: Path) -> Samples:
        """The whole normalized WAV as samples."""

    def find_speech(self, samples: Samples) -> list[tuple[float, float]]:
        """Speech spans in seconds."""

    def transcribe_window(
        self, samples: Samples, offset: float, language: str | None, hotwords: str | None
    ) -> tuple[list[Segment], str, float]:
        """Segments with times in the whole file (window time plus `offset`), flagged, `model`
        set, ids 0..n-1 local to the window; plus the language and its probability."""
