from __future__ import annotations

from pathlib import Path

import pytest

from app.engines.fake import FakeEngine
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
