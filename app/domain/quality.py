"""Segment quality flags (ADR 0014). Flags mark a segment for review; they never remove text."""

from __future__ import annotations

from app.domain.models import Segment, SegmentFlag

# Whisper's own decoding thresholds (openai/whisper transcribe.py defaults).
COMPRESSION_RATIO_THRESHOLD = 2.4
NO_SPEECH_THRESHOLD = 0.6
LOG_PROB_THRESHOLD = -1.0
WORD_PROBABILITY_THRESHOLD = 0.5


def mean_word_probability(segments: list[Segment]) -> float:
    """Mean over every word of every segment; 1.0 when there are no words (nothing to doubt)."""
    probabilities = [w.probability for s in segments for w in s.words]
    return sum(probabilities) / len(probabilities) if probabilities else 1.0


def flag_segment(segment: Segment) -> Segment:
    flags: list[SegmentFlag] = []
    unsure = segment.avg_logprob < LOG_PROB_THRESHOLD
    if segment.compression_ratio > COMPRESSION_RATIO_THRESHOLD or (
        segment.no_speech_prob > NO_SPEECH_THRESHOLD and unsure
    ):
        flags.append("possible_hallucination")
    word_probability = (
        sum(w.probability for w in segment.words) / len(segment.words) if segment.words else 1.0
    )
    if unsure or word_probability < WORD_PROBABILITY_THRESHOLD:
        flags.append("low_confidence")
    return segment.model_copy(update={"flags": flags})
