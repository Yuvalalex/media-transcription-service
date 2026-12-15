"""Engine adapters and the factory that picks them from settings."""

from __future__ import annotations

from app.config import Settings
from app.engines.base import Engine
from app.engines.faster_whisper_engine import FasterWhisperEngine
from app.engines.routing import RoutingEngine


def build_engine(settings: Settings) -> Engine:
    def whisper(model_name: str) -> FasterWhisperEngine:
        return FasterWhisperEngine(
            model_name,
            device=settings.device,
            compute_type=settings.compute_type,
            cpu_threads=settings.cpu_threads,
            num_workers=settings.worker_concurrency,
            beam_size=settings.beam_size,
            batch_size=settings.batch_size,
        )

    hebrew = whisper(settings.hebrew_model_name) if settings.hebrew_model_name else None
    return RoutingEngine(whisper(settings.model_name), hebrew)
