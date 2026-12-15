"""The engine seam: everything model-specific lives behind this contract.

Adapters: `FasterWhisperEngine` (real), `FakeEngine` (tests), `RoutingEngine` (ADR 0013),
`CascadeEngine` (ADR 0018).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.models import Segment, Transcript

OnSegment = Callable[[Segment], None]
ShouldStop = Callable[[], bool]


class TranscriptionStopped(Exception):
    """Raised by an engine when `should_stop()` returned true between segments (ADR 0007)."""


class Engine(Protocol):
    @property
    def model_names(self) -> list[str]:
        """Models this engine runs, for `/config` and logs."""
        ...

    def load(self) -> None:
        """Load weights. Slow: callers run it in a thread."""
        ...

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
        """Transcribe normalized audio. Calls `on_segment` after each segment, then
        `should_stop`; raises `TranscriptionStopped` if it returns true. `prompt` is text that
        precedes the audio (faster-whisper `initial_prompt`)."""
        ...


class LanguageDetector(Protocol):
    def detect_language(self, audio: Path) -> tuple[str, float]:
        """Language code and probability from the first 30 s of speech."""
        ...


class DetectingEngine(Engine, LanguageDetector, Protocol):
    """An engine that can also detect the language (the general model in ADR 0013)."""
