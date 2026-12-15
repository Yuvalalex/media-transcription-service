"""Engine adapters and the factory that picks them from settings."""

from __future__ import annotations

import os
from pathlib import Path

from huggingface_hub import constants as hf_constants

from app.config import Settings
from app.engines.base import Engine
from app.engines.faster_whisper_engine import FasterWhisperEngine
from app.engines.pool import Breaker, WindowPoolEngine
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
    # One model serves WINDOW_WORKERS windows of each of WORKER_CONCURRENCY jobs at once, and
    # the cores are split between those windows so the calls run in parallel, not in turn.
    cpu_threads = settings.cpu_threads or max(1, (os.cpu_count() or 1) // settings.window_workers)

    def whisper(model_name: str) -> FasterWhisperEngine:
        return FasterWhisperEngine(
            model_name,
            device=settings.device,
            compute_type=settings.compute_type,
            cpu_threads=cpu_threads,
            num_workers=settings.window_workers * settings.worker_concurrency,
            beam_size=settings.beam_size,
            batch_size=settings.batch_size,
        )

    def pooled(fast_name: str, strong_name: str) -> WindowPoolEngine:
        return WindowPoolEngine(
            whisper(fast_name),
            whisper(strong_name) if strong_name else None,
            workers=settings.window_workers,
            first_window_sec=settings.first_window_sec,
            window_sec=settings.window_sec,
            escalate_below=settings.escalate_below,
            budget_sec=settings.window_budget_sec,
            breaker=Breaker(settings.breaker_cooldown_sec),  # one per strong model, all jobs
        )

    hebrew = (
        pooled(settings.hebrew_model_name, settings.hebrew_strong_model_name)
        if settings.hebrew_model_name
        else None
    )
    return RoutingEngine(pooled(settings.model_name, settings.strong_model_name), hebrew)
