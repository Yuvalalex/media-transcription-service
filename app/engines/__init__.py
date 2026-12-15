"""Engine adapters and the factory that picks them from settings."""

from __future__ import annotations

import os
from pathlib import Path

from huggingface_hub import constants as hf_constants

from app.config import Settings
from app.engines.base import DetectingEngine, Engine
from app.engines.cascade import CascadeEngine
from app.engines.faster_whisper_engine import FasterWhisperEngine
from app.engines.routing import RoutingEngine


def hub_cache_size_mb(cache_dir: Path | None = None) -> int:
    """Size of the Hugging Face hub cache in MB, for the model-load heartbeat (walks the disk)."""
    # TRADE-OFF: counts every cached model, not just the one downloading, and gives no total;
    # production would ask the hub for the file sizes (upgrade when a real percentage is needed).
    root = cache_dir or Path(hf_constants.HF_HUB_CACHE)
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = Path(dirpath, name)
            # snapshots/ symlink to blobs/: count each blob once.
            if path.is_symlink():
                continue
            try:
                total += path.stat().st_size
            except FileNotFoundError:  # renamed mid-walk (`.incomplete`); next beat counts it
                continue
    return total // (1024 * 1024)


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

    general: DetectingEngine = whisper(settings.model_name)
    if settings.draft_model_name:  # ADR 0018: the general route only; Hebrew stays single-model
        general = CascadeEngine(
            draft=whisper(settings.draft_model_name),
            refine=general,
            word_probability=settings.cascade_word_probability,
        )
    hebrew = whisper(settings.hebrew_model_name) if settings.hebrew_model_name else None
    return RoutingEngine(general, hebrew)
