"""WindowPoolEngine (ADR 0020) over FakeEngine window models."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from app.domain.models import Segment, Transcript
from app.engines.base import TranscriptionStopped
from app.engines.fake import FakeEngine
from app.engines.pool import Breaker, WindowPoolEngine

AUDIO = Path("unused.wav")
# Four 2 s spans 8 s apart; with 5 s windows each span is its own window, starting near 0/10/20/30.
SPEECH = [(0.0, 2.0), (10.0, 12.0), (20.0, 22.0), (30.0, 32.0)]


def fast_model(**kwargs: object) -> FakeEngine:
    options: dict[str, object] = {
        "model_name": "fast", "segment_count": 40, "segment_seconds": 2.0, "speech": SPEECH,
    }  # fmt: skip
    return FakeEngine(**{**options, **kwargs})  # type: ignore[arg-type]


def make_pool(
    fast: FakeEngine,
    strong: FakeEngine | None = None,
    *,
    workers: int = 3,
    breaker: Breaker | None = None,
    budget_sec: float = 8.0,
) -> WindowPoolEngine:
    pool = WindowPoolEngine(
        fast, strong, workers=workers, first_window_sec=5.0, window_sec=5.0,
        escalate_below=0.6, budget_sec=budget_sec, breaker=breaker or Breaker(300.0),
    )  # fmt: skip
    pool.load()
    return pool


def run(pool: WindowPoolEngine, language: str | None = "en") -> tuple[Transcript, list[Segment]]:
    seen: list[Segment] = []
    transcript = pool.transcribe(AUDIO, language, seen.append, lambda: False)
    return transcript, seen


def test_segments_are_emitted_in_window_order_even_when_later_windows_finish_first() -> None:
    pool = make_pool(fast_model(window_delays={0: 0.3}))

    transcript, seen = run(pool)

    assert [round(s.start) for s in seen] == [0, 10, 20, 30]
    assert transcript.segments == seen


def test_segment_ids_are_zero_based_contiguous_and_in_emit_order() -> None:
    pool = make_pool(fast_model(window_delays={0: 0.1, 10: 0.2}))

    _, seen = run(pool)

    assert [s.id for s in seen] == list(range(len(seen)))


def test_window_zero_is_started_first() -> None:
    fast = fast_model()
    pool = make_pool(fast, workers=1)

    run(pool)

    assert [round(o) for o in fast.window_offsets] == [0, 10, 20, 30]


def test_windows_run_in_parallel_up_to_the_worker_count() -> None:
    fast = fast_model(window_delay=0.1)
    pool = make_pool(fast, workers=3)

    run(pool)

    assert 2 <= fast.max_active <= 3
    assert len(fast.window_threads) > 1


def test_an_unsure_window_is_escalated_and_the_better_strong_result_wins() -> None:
    fast = fast_model(unsure_offsets={10})
    strong = FakeEngine("strong", segment_count=40, segment_seconds=2.0)
    pool = make_pool(fast, strong)

    transcript, _ = run(pool)

    assert [s.model for s in transcript.segments] == ["fast", "strong", "fast", "fast"]
    assert transcript.metrics is not None
    assert transcript.metrics.escalated == 1
    assert transcript.metrics.windows == 4
    assert transcript.metrics.models == {"fast": 3, "strong": 1}
    assert transcript.model == "fast"


def test_a_worse_strong_result_keeps_the_fast_one() -> None:
    fast = fast_model(unsure_offsets={10}, unsure_probability=0.5)
    strong = FakeEngine(
        "strong", segment_count=40, segment_seconds=2.0, unsure_offsets={10}, unsure_probability=0.3
    )
    pool = make_pool(fast, strong)

    transcript, _ = run(pool)

    assert {s.model for s in transcript.segments} == {"fast"}
    assert transcript.metrics is not None
    assert transcript.metrics.escalated == 1


def test_a_strong_error_trips_the_breaker_and_later_windows_are_not_escalated() -> None:
    fast = fast_model(unsure_offsets={10, 20})
    strong = FakeEngine("strong", window_error=RuntimeError("out of memory"))
    breaker = Breaker(300.0)
    pool = make_pool(fast, strong, workers=1, breaker=breaker)

    transcript, _ = run(pool)

    assert [round(o) for o in strong.window_offsets] == [10]
    assert len(transcript.segments) == 4
    assert {s.model for s in transcript.segments} == {"fast"}
    assert transcript.metrics is not None
    assert transcript.metrics.breaker_open is True
    assert breaker.is_open()


def test_a_strong_model_slower_than_the_budget_trips_the_breaker() -> None:
    fast = fast_model(unsure_offsets={10})
    strong = FakeEngine("strong", segment_count=40, segment_seconds=2.0, window_delay=0.05)
    breaker = Breaker(300.0)
    pool = make_pool(fast, strong, breaker=breaker, budget_sec=0.01)

    run(pool)

    assert breaker.is_open()


def test_the_breaker_closes_after_its_cooldown() -> None:
    now = [100.0]
    breaker = Breaker(300.0, clock=lambda: now[0])
    assert not breaker.is_open()

    breaker.trip()
    now[0] += 299
    assert breaker.is_open()

    now[0] += 2
    assert not breaker.is_open()


def test_without_a_strong_model_nothing_is_escalated() -> None:
    pool = make_pool(fast_model(unsure_offsets={10, 20}), None)

    transcript, _ = run(pool)

    assert transcript.metrics is not None
    assert transcript.metrics.escalated == 0
    assert transcript.segments[1].flags == ["low_confidence"]


def test_no_speech_gives_an_empty_transcript_without_running_the_model() -> None:
    fast = fast_model(speech=[])
    pool = make_pool(fast)

    transcript, seen = run(pool)

    assert transcript.segments == []
    assert seen == []
    assert fast.window_offsets == []
    assert transcript.metrics is not None
    assert transcript.metrics.windows == 0


def test_should_stop_raises_between_windows_and_skips_the_rest() -> None:
    fast = fast_model(window_delay=0.05)
    pool = make_pool(fast, workers=1)
    seen: list[Segment] = []

    with pytest.raises(TranscriptionStopped):
        pool.transcribe(AUDIO, "en", seen.append, lambda: len(seen) >= 1)

    assert len(seen) == 1
    assert len(fast.window_offsets) < 4


def test_should_stop_interrupts_a_long_running_window() -> None:
    pool = make_pool(fast_model(window_delay=1.0), workers=1)
    began = time.perf_counter()

    with pytest.raises(TranscriptionStopped):
        pool.transcribe(AUDIO, "en", lambda _: None, lambda: time.perf_counter() - began > 0.2)

    assert time.perf_counter() - began < 0.9


def test_a_fast_model_error_fails_the_job() -> None:
    pool = make_pool(fast_model(window_error=RuntimeError("boom")))

    with pytest.raises(RuntimeError, match="boom"):
        run(pool)


def test_language_is_detected_once_when_not_given() -> None:
    fast = fast_model(detected=("fr", 0.8))
    pool = make_pool(fast)

    transcript, _ = run(pool, language=None)

    assert fast.detect_calls == 1
    assert (transcript.language, transcript.language_probability) == ("fr", 0.8)
    assert transcript.routed_by == "detected"


def test_a_strong_model_that_fails_to_load_is_dropped() -> None:
    strong = FakeEngine("strong", load_error=RuntimeError("no memory"))
    pool = WindowPoolEngine(
        fast_model(), strong, workers=2, first_window_sec=5.0, window_sec=5.0,
        escalate_below=0.6, budget_sec=8.0, breaker=Breaker(300.0),
    )  # fmt: skip

    pool.load()

    assert pool.model_names == ["fast"]


def test_model_names_list_fast_then_strong_and_a_fast_load_failure_propagates() -> None:
    pool = WindowPoolEngine(
        FakeEngine("fast", load_error=RuntimeError("bad")), FakeEngine("strong"),
        workers=2, first_window_sec=5.0, window_sec=5.0, escalate_below=0.6,
        budget_sec=8.0, breaker=Breaker(300.0),
    )  # fmt: skip

    assert pool.model_names == ["fast", "strong"]
    with pytest.raises(RuntimeError, match="bad"):
        pool.load()
