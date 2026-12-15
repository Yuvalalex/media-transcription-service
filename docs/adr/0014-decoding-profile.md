# 0014. Sequential "quality" decoding by default; batching is a measured flag

Status: Accepted (2026-12-15). Refines the decoding settings in [0002](0002-engine-and-model.md).

## Context
faster-whisper's defaults are tuned for short clips. On long recordings Whisper repeats itself and invents text in silence and music. `BatchedInferencePipeline` is about 2x faster on CPU but, in faster-whisper 1.2.1, it forces `condition_on_previous_text=False` and `hallucination_silence_threshold=None` and skips temperature fallback, so it silently drops the anti-hallucination checks.

## Decision
- Default decoding (sequential `WhisperModel.transcribe`): `beam_size=5`, `vad_filter=True` with `min_silence_duration_ms=500`, `condition_on_previous_text=False`, `word_timestamps=True`.
- `word_timestamps=True` also feeds the synced player and the per-word confidence in the UI.
- Segments are **flagged, never deleted**: `possible_hallucination` when `compression_ratio > 2.4`, or `no_speech_prob > 0.6` and `avg_logprob < -1.0` (Whisper's own thresholds); `low_confidence` when `avg_logprob < -1.0` or mean word probability `< 0.5`. Pure function in `domain/quality.py`.
- `BATCH_SIZE` (default `0` = off) switches to `BatchedInferencePipeline`. The benchmark compares speed **and** WER before the README recommends it.

## Consequences
- Long files are slower than the batched path; the README shows both numbers.
- Flags are a hint for review, not a verdict; the UI says "worth checking", not "wrong".
