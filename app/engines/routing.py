"""Language routing (ADR 0013): Hebrew to the Hebrew model, all else to the general one."""

from __future__ import annotations

from pathlib import Path

from app.domain.models import Transcript
from app.engines.base import DetectingEngine, Engine, OnSegment, ShouldStop
from app.logging import get_logger

log = get_logger("app.engines.routing")

HEBREW = "he"


class RoutingEngine:
    def __init__(self, general: DetectingEngine, hebrew: Engine | None) -> None:
        self.general = general
        self.hebrew = hebrew

    @property
    def model_names(self) -> list[str]:
        names = list(self.general.model_names)
        if self.hebrew is not None:
            names += self.hebrew.model_names
        return names

    def load(self) -> None:
        self.general.load()  # a failure here is model_unavailable: let it propagate
        if self.hebrew is None:
            return
        try:
            self.hebrew.load()
        except Exception:
            log.exception("model.load_failed", model=self.hebrew.model_names, fallback="general")
            self.hebrew = None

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
        if language:
            code, probability, routed_by = language, 1.0, "requested"
        else:
            code, probability = self.general.detect_language(audio)
            routed_by = "detected"
        target: Engine = self.hebrew if code == HEBREW and self.hebrew else self.general
        log.info(
            "engine.routed",
            language=code,
            probability=round(probability, 3),
            routed_by=routed_by,
            model=target.model_names[0],
        )
        transcript = target.transcribe(
            audio, code, on_segment, should_stop, hotwords=hotwords, prompt=prompt
        )
        return transcript.model_copy(
            update={"language": code, "language_probability": probability, "routed_by": routed_by}
        )
