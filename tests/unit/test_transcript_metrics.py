from __future__ import annotations

from app.domain.models import Segment, Transcript, TranscriptMetrics, Word
from app.domain.quality import mean_word_probability


def test_a_transcript_stored_before_metrics_still_loads() -> None:
    old = (
        '{"language":"en","language_probability":1.0,"duration":3.0,"model":"m","routed_by":"requested",'
        '"segments":[{"id":0,"start":0,"end":1,"text":"hi"}]}'
    )

    transcript = Transcript.model_validate_json(old)

    assert transcript.metrics is None
    assert transcript.segments[0].model is None


def test_metrics_round_trip() -> None:
    metrics = TranscriptMetrics(windows=3, escalated=1, breaker_open=False, models={"a": 4})

    assert TranscriptMetrics.model_validate_json(metrics.model_dump_json()) == metrics
    assert metrics.first_segment_sec is None


def test_mean_word_probability_averages_all_words_and_ignores_empty_input() -> None:
    words = [
        Word(word="a", start=0, end=1, probability=0.2),
        Word(word="b", start=1, end=2, probability=0.6),
    ]
    segment = Segment(id=0, start=0, end=2, text="a b", words=words)

    assert abs(mean_word_probability([segment]) - 0.4) < 1e-9
    assert mean_word_probability([]) == 1.0
