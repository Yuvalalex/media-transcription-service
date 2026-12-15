"""Window pool engine (ADR 0020): parallel acoustic windows, escalation and a speed breaker.

One job is cut into windows at the silences; a thread pool decodes them at once, the first
window first, and segments reach `on_segment` strictly in window order. Limits: windows are
independent (no text carried across them, as ADR 0014 already had it), and a window already
decoding cannot be interrupted.
"""

from __future__ import annotations

import concurrent.futures as cf
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.domain.models import RoutedBy, Segment, Transcript, TranscriptMetrics
from app.domain.quality import mean_word_probability
from app.engines.base import OnSegment, Samples, ShouldStop, TranscriptionStopped, WindowModel
from app.engines.windows import Window, plan_windows
from app.logging import get_logger

log = get_logger("app.engines.pool")

SAMPLE_RATE = 16000
STOP_POLL_SEC = 0.1  # how often a job waiting for a window re-checks `should_stop`


class Breaker:
    """Opens when the strong model fails or is too slow; closes by itself after the cooldown."""

    def __init__(self, cooldown_sec: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.cooldown_sec = cooldown_sec
        self._clock = clock
        self._opened_at: float | None = None

    def is_open(self) -> bool:
        opened_at = self._opened_at
        return opened_at is not None and self._clock() - opened_at < self.cooldown_sec

    def trip(self) -> None:
        self._opened_at = self._clock()


@dataclass(frozen=True, slots=True)
class _Done:
    segments: list[Segment]
    escalated: bool


@dataclass(frozen=True, slots=True)
class _Run:
    """What every window task of one job shares."""

    samples: Samples
    language: str
    hotwords: str | None
    should_stop: ShouldStop
    cancelled: threading.Event


class WindowPoolEngine:
    def __init__(
        self,
        fast: WindowModel,
        strong: WindowModel | None,
        *,
        workers: int,
        first_window_sec: float,
        window_sec: float,
        escalate_below: float,
        budget_sec: float,
        breaker: Breaker,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.fast = fast
        self.strong = strong
        self.workers = workers
        self.first_window_sec = first_window_sec
        self.window_sec = window_sec
        self.escalate_below = escalate_below
        self.budget_sec = budget_sec
        self.breaker = breaker
        self._clock = clock

    @property
    def model_names(self) -> list[str]:
        names = list(self.fast.model_names)
        if self.strong is not None:
            names += self.strong.model_names
        return names

    def load(self) -> None:
        self.fast.load()  # a failure here is model_unavailable: let it propagate
        if self.strong is None:
            return
        try:
            self.strong.load()
        except Exception:
            log.exception("model.load_failed", model=self.strong.model_names, fallback="fast")
            self.strong = None

    def detect_language(self, audio: Path) -> tuple[str, float]:
        return self.fast.detect_language(audio)

    def transcribe(
        self,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None = None,
    ) -> Transcript:
        samples = self.fast.read_audio(audio)
        routed_by: RoutedBy = "requested"
        if language:
            code, probability = language, 1.0
        else:
            code, probability = self.fast.detect_language(audio)
            routed_by = "detected"
        windows = plan_windows(
            self.fast.find_speech(samples),
            first_max=self.first_window_sec,
            max_len=self.window_sec,
        )
        segments: list[Segment] = []
        escalated = 0
        run = _Run(samples, code, hotwords, should_stop, threading.Event())
        executor = cf.ThreadPoolExecutor(
            max_workers=max(1, min(self.workers, len(windows))), thread_name_prefix="window"
        )
        try:
            # Window 0 first: the pool starts tasks in submission order.
            futures = [executor.submit(self._run_window, window, run) for window in windows]
            for future in futures:
                while not future.done():
                    cf.wait([future], timeout=STOP_POLL_SEC)
                    if not future.done() and should_stop():
                        raise TranscriptionStopped
                done = future.result()
                escalated += done.escalated
                for local in done.segments:
                    segment = local.model_copy(update={"id": len(segments)})
                    segments.append(segment)
                    on_segment(segment)
                if should_stop():
                    raise TranscriptionStopped
        finally:
            run.cancelled.set()
            # TRADE-OFF: a window already decoding runs to its end in the background after a
            # stop; production would run windows in killable subprocesses (upgrade when a
            # window takes longer than a few seconds).
            executor.shutdown(wait=False, cancel_futures=True)
        return Transcript(
            language=code,
            language_probability=probability,
            duration=samples.size / SAMPLE_RATE,
            model=self.fast.model_names[0],
            routed_by=routed_by,
            segments=segments,
            metrics=TranscriptMetrics(
                windows=len(windows),
                escalated=escalated,
                breaker_open=self.breaker.is_open(),
                models=dict(Counter(s.model for s in segments if s.model)),
            ),
        )

    def _run_window(self, window: Window, run: _Run) -> _Done:
        if run.cancelled.is_set() or run.should_stop():
            raise TranscriptionStopped
        clip = run.samples[round(window.start * SAMPLE_RATE) : round(window.end * SAMPLE_RATE)]
        args = (clip, window.start, run.language, run.hotwords)
        segments, _, _ = self.fast.transcribe_window(*args)
        strong = self.strong
        if strong is None or self.breaker.is_open() or run.cancelled.is_set():
            return _Done(segments, False)
        if not self._unsure(segments):
            return _Done(segments, False)
        started = self._clock()
        try:
            better, _, _ = strong.transcribe_window(*args)
        except Exception:
            log.exception("window.escalation_failed", model=strong.model_names, window=window.index)
            self.breaker.trip()
            return _Done(segments, True)
        if self._clock() - started > self.budget_sec:
            log.warning("window.escalation_slow", model=strong.model_names, window=window.index)
            self.breaker.trip()
        if mean_word_probability(better) >= mean_word_probability(segments):
            segments = better
        return _Done(segments, True)

    def _unsure(self, segments: list[Segment]) -> bool:
        return mean_word_probability(segments) < self.escalate_below or any(
            s.flags for s in segments
        )
