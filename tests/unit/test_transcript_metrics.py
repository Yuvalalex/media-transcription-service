from __future__ import annotations

from app.domain.models import Transcript, TranscriptMetrics


def test_a_transcript_stored_before_metrics_still_loads() -> None:
    old = (
        '{"language":"en","language_probability":1.0,"duration":3.0,"model":"m","routed_by":"requested",'
        '"segments":[{"id":0,"start":0,"end":1,"text":"hi"}]}'
    )

    transcript = Transcript.model_validate_json(old)

    assert transcript.metrics is None
    assert transcript.segments[0].model is None


def test_metrics_round_trip() -> None:
    metrics = TranscriptMetrics(models={"a": 4}, first_segment_sec=1.5)

    assert TranscriptMetrics.model_validate_json(metrics.model_dump_json()) == metrics
