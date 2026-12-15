from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config import Settings
from app.engines import build_engine
from app.engines.fake import FakeEngine
from app.engines.faster_whisper_engine import FasterWhisperEngine
from app.engines.pool import WindowPoolEngine
from app.engines.routing import RoutingEngine

AUDIO = Path("unused.wav")


def _noop(_: object) -> None:
    return None


def _never() -> bool:
    return False


@pytest.fixture
def general() -> FakeEngine:
    return FakeEngine(model_name="turbo", detected=("en", 0.97))


@pytest.fixture
def hebrew() -> FakeEngine:
    return FakeEngine(model_name="ivrit")


def test_detected_hebrew_goes_to_the_hebrew_model(general: FakeEngine, hebrew: FakeEngine) -> None:
    general.detected = ("he", 0.91)
    engine = RoutingEngine(general, hebrew)
    engine.load()

    transcript = engine.transcribe(AUDIO, None, _noop, _never)

    assert transcript.model == "ivrit"
    assert transcript.language == "he"
    assert transcript.language_probability == 0.91
    assert transcript.routed_by == "detected"
    assert hebrew.calls == [("he", None)]
    assert general.calls == []


def test_detected_other_language_stays_on_general_with_explicit_code(
    general: FakeEngine, hebrew: FakeEngine
) -> None:
    engine = RoutingEngine(general, hebrew)
    engine.load()

    transcript = engine.transcribe(AUDIO, None, _noop, _never)

    assert transcript.model == "turbo"
    assert general.calls == [("en", None)]
    assert hebrew.calls == []


def test_requested_language_skips_detection(general: FakeEngine, hebrew: FakeEngine) -> None:
    engine = RoutingEngine(general, hebrew)
    engine.load()

    transcript = engine.transcribe(AUDIO, "he", _noop, _never, hotwords="Knesset")

    assert transcript.routed_by == "requested"
    assert general.detect_calls == 0
    assert hebrew.calls == [("he", "Knesset")]


def test_without_hebrew_model_everything_goes_to_general(general: FakeEngine) -> None:
    engine = RoutingEngine(general, None)
    engine.load()

    transcript = engine.transcribe(AUDIO, "he", _noop, _never)

    assert transcript.model == "turbo"
    assert engine.model_names == ["turbo"]


def test_hebrew_load_failure_degrades_to_general(general: FakeEngine) -> None:
    broken = FakeEngine(model_name="ivrit", load_error=RuntimeError("no such repo"))
    engine = RoutingEngine(general, broken)

    engine.load()
    transcript = engine.transcribe(AUDIO, "he", _noop, _never)

    assert engine.model_names == ["turbo"]
    assert transcript.model == "turbo"


def test_general_load_failure_propagates(hebrew: FakeEngine) -> None:
    broken = FakeEngine(model_name="turbo", load_error=RuntimeError("disk full"))

    with pytest.raises(RuntimeError, match="disk full"):
        RoutingEngine(broken, hebrew).load()


def test_build_engine_routes_hebrew_only_when_a_hebrew_model_is_set() -> None:
    with_hebrew = build_engine(Settings(model_name="small", hebrew_model_name="ivrit"))
    general_only = build_engine(Settings(model_name="small", hebrew_model_name=""))

    assert with_hebrew.model_names == ["small", "ivrit"]
    assert general_only.model_names == ["small"]


def test_build_engine_gives_each_window_and_job_its_own_model_slot() -> None:
    settings = Settings(hebrew_model_name="", worker_concurrency=3, window_workers=2, cpu_threads=6)
    engine = build_engine(settings)

    assert isinstance(engine, RoutingEngine)
    assert isinstance(engine.general, WindowPoolEngine)
    assert isinstance(engine.general.fast, FasterWhisperEngine)
    assert (engine.general.fast.num_workers, engine.general.fast.cpu_threads) == (6, 6)


def test_build_engine_splits_the_cores_between_windows_when_cpu_threads_is_auto() -> None:
    engine = build_engine(Settings(hebrew_model_name="", window_workers=4, cpu_threads=0))

    assert isinstance(engine, RoutingEngine)
    assert isinstance(engine.general, WindowPoolEngine)
    assert isinstance(engine.general.fast, FasterWhisperEngine)
    assert engine.general.fast.cpu_threads == max(1, (os.cpu_count() or 1) // 4)


def test_build_engine_adds_a_strong_model_per_route_only_when_named() -> None:
    engine = build_engine(
        Settings(
            model_name="turbo",
            strong_model_name="large-v3",
            hebrew_model_name="ivrit",
            hebrew_strong_model_name="",
        )
    )

    assert engine.model_names == ["turbo", "large-v3", "ivrit"]
    assert isinstance(engine, RoutingEngine)
    assert engine.general.model_names[0] == "turbo"
