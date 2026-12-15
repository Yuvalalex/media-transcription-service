"""CascadeEngine (ADR 0018): draft with a small model, refine only the unsure runs."""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app.config import Settings
from app.domain.models import Segment, Transcript, Word
from app.engines import build_engine
from app.engines.base import OnSegment, ShouldStop, TranscriptionStopped
from app.engines.cascade import CascadeEngine
from app.engines.fake import FakeEngine
from app.engines.faster_whisper_engine import FasterWhisperEngine
from app.engines.routing import RoutingEngine
from tests.media_fixtures import silence

AUDIO_SECONDS = 10.0


def _never() -> bool:
    return False


def _noop(_: object) -> None:
    return None


def sure(start: float, end: float, text: str = "Sure.") -> Segment:
    word = Word(word=f" {text}", start=start, end=end, probability=0.9)
    return Segment(id=0, start=start, end=end, text=text, avg_logprob=-0.2, words=[word])


def unsure(start: float, end: float, text: str = "Unsure.", prob: float = 0.9) -> Segment:
    word = Word(word=f" {text}", start=start, end=end, probability=prob)
    return Segment(id=0, start=start, end=end, text=text, avg_logprob=-2.0, words=[word])


def shaky(start: float, end: float, text: str = "Shaky.") -> Segment:
    """No segment flag (mean word probability 0.65), but one word at 0.4."""
    middle = (start + end) / 2
    words = [
        Word(word=" Shaky", start=start, end=middle, probability=0.9),
        Word(word=" word.", start=middle, end=end, probability=0.4),
    ]
    return Segment(id=0, start=start, end=end, text=text, avg_logprob=-0.2, words=words)


class SliceRecorder(FakeEngine):
    """A refine engine that records the slice it was given while the file still exists."""

    slices: list[tuple[str, float]]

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
        with wave.open(str(audio)) as wav:
            self.slices.append((audio.name, wav.getnframes() / wav.getframerate()))
        return super().transcribe(
            audio, language, on_segment, should_stop, hotwords=hotwords, prompt=prompt
        )


def recorder(script: list[Segment], model: str = "turbo") -> SliceRecorder:
    engine = SliceRecorder(model, script=script)
    engine.slices = []
    return engine


@pytest.fixture
def wav(tmp_path: Path) -> Path:
    return silence(tmp_path / "audio.wav", AUDIO_SECONDS)


def cascade(draft: list[Segment], refine: list[Segment]) -> tuple[CascadeEngine, SliceRecorder]:
    refiner = recorder(refine)
    engine = CascadeEngine(FakeEngine("small", script=draft), refiner)
    engine.load()
    return engine, refiner


def test_only_unsure_runs_reach_the_refine_model(wav: Path) -> None:
    draft = [sure(0, 1), unsure(1, 2), unsure(2, 3), sure(3, 4), unsure(5, 6)]
    engine, refiner = cascade(draft, [sure(0, 1, "Better.")])

    engine.transcribe(wav, "en", _noop, _never)

    # Two unsure segments in a row are one run; the later lone one is another.
    assert len(refiner.slices) == 2


def test_an_unflagged_segment_with_one_weak_word_is_escalated(wav: Path) -> None:
    engine, refiner = cascade([sure(0, 1), shaky(1, 2)], [sure(0, 1, "Fixed.")])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert len(refiner.slices) == 1
    assert [s.refined_by for s in transcript.segments] == [None, "turbo"]


def test_a_low_word_probability_threshold_escalates_nothing(wav: Path) -> None:
    refiner = recorder([sure(0, 1, "Fixed.")])
    drafter = FakeEngine("small", script=[shaky(0, 1)])
    engine = CascadeEngine(drafter, refiner, word_probability=0.01)
    engine.load()

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert refiner.slices == []
    assert [s.text for s in transcript.segments] == ["Shaky."]


def test_all_confident_draft_never_calls_the_refine_model(wav: Path) -> None:
    engine, refiner = cascade([sure(0, 1), sure(1, 2)], [])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert refiner.slices == []
    assert [s.refined_by for s in transcript.segments] == [None, None]


def test_refined_timestamps_are_shifted_by_the_window_start(wav: Path) -> None:
    # Window [max(prev end 2, 4 - 1), min(audio end 10, 5 + 1)] = [3, 6]; local 1..2 -> 4..5.
    engine, refiner = cascade([sure(0, 2), unsure(4, 5)], [sure(1, 2, "Fixed.")])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    refined = transcript.segments[1]
    assert (refined.start, refined.end, refined.text) == (4.0, 5.0, "Fixed.")
    assert (refined.words[0].start, refined.words[0].end) == (4.0, 5.0)
    assert refiner.slices[0][1] == pytest.approx(3.0, abs=0.01)


def test_refined_segments_outside_the_run_are_dropped(wav: Path) -> None:
    # Window [3, 6]: local 0..1 -> 3..4 (midpoint 3.5, before the run), 1..2 -> 4..5 kept.
    engine, _ = cascade([sure(0, 2), unsure(4, 5)], [sure(0, 1, "Before."), sure(1, 2, "Inside.")])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert [s.text for s in transcript.segments] == ["Sure.", "Inside."]


def test_segment_ids_are_contiguous_and_emitted_in_order(wav: Path) -> None:
    draft = [sure(0, 1), unsure(1, 2), unsure(2, 3), sure(3, 4), unsure(5, 6)]
    refine = [sure(0, 1, "A."), sure(1, 2, "B.")]
    engine, _ = cascade(draft, refine)
    emitted: list[Segment] = []

    transcript = engine.transcribe(wav, "en", emitted.append, _never)

    assert [s.id for s in emitted] == list(range(len(emitted)))
    assert [s.start for s in emitted] == sorted(s.start for s in emitted)
    assert transcript.segments == emitted


def test_a_less_confident_refinement_keeps_the_draft(wav: Path) -> None:
    engine, _ = cascade([unsure(1, 2, "Draft.", prob=0.8)], [unsure(1, 2, "Worse.", prob=0.3)])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert [(s.text, s.refined_by) for s in transcript.segments] == [("Draft.", None)]
    assert transcript.segments[0].flags == ["low_confidence"]


def test_refined_segments_record_the_refine_model(wav: Path) -> None:
    engine, _ = cascade([sure(0, 1), unsure(1, 2)], [sure(0, 1, "Fixed.")])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert [s.refined_by for s in transcript.segments] == [None, "turbo"]
    assert transcript.segments[1].flags == []
    assert transcript.model == "turbo"


def test_a_run_at_the_start_is_clamped_to_zero_and_the_next_confident_segment(wav: Path) -> None:
    engine, refiner = cascade([unsure(0, 1), sure(1, 2)], [sure(0, 1, "Start.")])

    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert refiner.slices[0][1] == pytest.approx(1.0, abs=0.01)  # [0, 1], not [-1, 2]
    assert [s.text for s in transcript.segments] == ["Start.", "Sure."]


def test_a_run_at_the_end_is_clamped_to_the_audio_duration(tmp_path: Path) -> None:
    short = silence(tmp_path / "short.wav", 9.5)
    engine, refiner = cascade([sure(0, 2), unsure(8, 9)], [sure(1, 2, "End.")])

    transcript = engine.transcribe(short, "en", _noop, _never)

    # [max(2, 7), min(9.5, 10)] = [7, 9.5]; local 1..2 -> 8..9.
    assert refiner.slices[0][1] == pytest.approx(2.5, abs=0.01)
    assert transcript.segments[-1].text == "End."


def test_slice_files_exist_during_refinement_and_are_deleted_after(
    wav: Path, tmp_path: Path
) -> None:
    engine, refiner = cascade([unsure(0, 1), sure(1, 2), unsure(3, 4)], [sure(0, 1, "X.")])

    engine.transcribe(wav, "en", _noop, _never)

    assert [name for name, _ in refiner.slices] == ["audio.refine-0.wav", "audio.refine-1.wav"]
    assert list(tmp_path.glob("*.refine-*.wav")) == []


def test_slice_files_are_deleted_when_the_refine_model_fails(wav: Path, tmp_path: Path) -> None:
    refiner = FakeEngine("turbo", transcribe_error=RuntimeError("boom"))
    engine = CascadeEngine(FakeEngine("small", script=[unsure(0, 1)]), refiner)
    engine.load()

    with pytest.raises(RuntimeError, match="boom"):
        engine.transcribe(wav, "en", _noop, _never)

    assert list(tmp_path.glob("*.refine-*.wav")) == []


def test_should_stop_during_refinement_stops_the_job(wav: Path) -> None:
    engine, refiner = cascade([sure(0, 1), unsure(1, 2)], [sure(0, 1, "Fixed.")])

    with pytest.raises(TranscriptionStopped):
        engine.transcribe(wav, "en", _noop, lambda: len(refiner.slices) > 0)


def test_should_stop_before_a_refine_call_skips_the_refine_model(wav: Path) -> None:
    engine, refiner = cascade([sure(0, 1), unsure(1, 2)], [sure(0, 1, "Fixed.")])

    with pytest.raises(TranscriptionStopped):
        engine.transcribe(wav, "en", _noop, lambda: True)

    assert refiner.slices == []


def test_the_preceding_text_and_hotwords_reach_the_refine_model(wav: Path) -> None:
    drafter = FakeEngine("small", script=[sure(0, 1, "Hello there."), unsure(1, 2)])
    refiner = recorder([sure(0, 1, "Fixed.")])
    engine = CascadeEngine(drafter, refiner)
    engine.load()

    engine.transcribe(wav, "en", _noop, _never, hotwords="Knesset")

    assert refiner.prompts == ["Hello there."]
    assert refiner.calls == [("en", "Knesset")]
    assert drafter.calls == [("en", "Knesset")]


def test_the_prompt_is_the_last_200_characters_of_emitted_text(wav: Path) -> None:
    long_text = "x" * 150
    draft = [sure(0, 1, long_text), sure(1, 2, long_text), unsure(2, 3)]
    engine, refiner = cascade(draft, [sure(0, 1, "Fixed.")])

    engine.transcribe(wav, "en", _noop, _never)

    prompt = refiner.prompts[0]
    assert prompt is not None
    assert len(prompt) == 200


def test_a_run_at_the_start_has_no_prompt(wav: Path) -> None:
    engine, refiner = cascade([unsure(0, 1)], [sure(0, 1, "Fixed.")])

    engine.transcribe(wav, "en", _noop, _never)

    assert refiner.prompts == [None]


def test_escalated_seconds_count_the_audio_the_refine_model_read(wav: Path) -> None:
    engine, _ = cascade([sure(0, 2), unsure(4, 5)], [sure(1, 2)])

    engine.transcribe(wav, "en", _noop, _never)

    assert engine.escalated_seconds == pytest.approx(3.0, abs=0.01)
    assert engine.audio_seconds == pytest.approx(AUDIO_SECONDS, abs=0.01)


def test_language_detection_comes_from_the_refine_model() -> None:
    refine = FakeEngine("turbo", detected=("he", 0.9))
    engine = CascadeEngine(FakeEngine("small", detected=("en", 0.5)), refine)

    assert engine.detect_language(Path("a.wav")) == ("he", 0.9)


def test_model_names_list_the_refine_model_first() -> None:
    engine = CascadeEngine(FakeEngine("small"), FakeEngine("turbo"))

    assert engine.model_names == ["turbo", "small"]


def test_a_draft_load_failure_degrades_to_the_refine_model_alone(wav: Path) -> None:
    draft = FakeEngine("small", load_error=RuntimeError("no disk"))
    refine = FakeEngine("turbo", segment_count=1)
    engine = CascadeEngine(draft, refine)

    engine.load()
    transcript = engine.transcribe(wav, "en", _noop, _never)

    assert engine.model_names == ["turbo"]
    assert draft.calls == []
    assert transcript.model == "turbo"
    assert [s.text for s in transcript.segments] == ["Segment 1."]


def test_a_refine_load_failure_propagates() -> None:
    engine = CascadeEngine(FakeEngine("small"), FakeEngine("turbo", load_error=RuntimeError("x")))

    with pytest.raises(RuntimeError):
        engine.load()


def test_without_a_draft_model_the_general_route_is_a_plain_engine() -> None:
    engine = build_engine(Settings(draft_model_name="", hebrew_model_name=""))

    assert isinstance(engine, RoutingEngine)
    assert isinstance(engine.general, FasterWhisperEngine)


def test_with_a_draft_model_the_general_route_is_a_cascade() -> None:
    settings = Settings(
        model_name="turbo",
        draft_model_name="small",
        hebrew_model_name="ivrit",
        cascade_word_probability=0.7,
    )
    engine = build_engine(settings)

    assert isinstance(engine, RoutingEngine)
    assert isinstance(engine.general, CascadeEngine)
    assert engine.general.word_probability == 0.7
    assert engine.model_names == ["turbo", "small", "ivrit"]
