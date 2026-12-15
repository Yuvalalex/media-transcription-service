# 0018. Draft with a small model, refine only the unsure spans with the large one

Status: Accepted, implemented, off by default (2026-12-15). The gate below was measured and not met, so `DRAFT_MODEL_NAME` stays empty (see Result). Builds on [0013](0013-language-routing.md) (routing) and [0014](0014-decoding-profile.md) (quality flags).

## Context
On CPU the large model is the bottleneck: most of a recording is clear speech that a small model gets right, and the large model's extra accuracy matters only on the hard spans (accents, overlap, noise, names). The service already knows which spans are hard: every segment carries `avg_logprob`, per-word `probability`, and the flags from `domain/quality.py` (`low_confidence`, `possible_hallucination`).

Speculative decoding (a small model proposes tokens, the large one verifies) gives the large model's exact output about 2x faster, but it runs in Hugging Face `transformers` with `assistant_model`; faster-whisper / CTranslate2 has no equivalent we found. Switching runtimes would cost more CPU speed than it saves, so it is rejected for now.

## Decision
A **draft-and-refine cascade** behind the existing `Engine` seam.

- **Where.** `engines/cascade.py` holds `CascadeEngine(draft, refine)`, a fourth adapter of the `Engine` contract. `build_engine` wraps the general route as `RoutingEngine(general=CascadeEngine(draft, turbo), hebrew=ivrit_ai)`. API, queue, storage and `JobService` do not change.
- **Draft.** The draft model (`DRAFT_MODEL_NAME`, e.g. `small` or `distil-large-v3`) transcribes the whole file with the ADR 0014 decoding profile.
- **Escalate.** A draft segment is unsure when `flag_segment` gives it any flag. Consecutive unsure segments form one **run**, so the large model sees continuous speech.
- **Refine.** For each run, the refine model transcribes the samples from `run.start - 1 s` to `run.end + 1 s`, clamped to the neighbouring confident segments. It gets the preceding confident text as `initial_prompt` and the job's hotwords. Timestamps are shifted by the window start. Refined segments whose midpoint falls outside the run are dropped, so no text is duplicated at the seams.
- **Accept.** The refined segments replace the run when their mean word probability is at least the draft's; otherwise the draft stays with its flags. Each kept segment records `refined_by` (the refine model's name, or `null`) for provenance in JSON and the UI.
- **Streaming stays append-only.** The cascade buffers an unsure run and emits it through `on_segment` only after refining it. Segment ids stay 0-based and contiguous, so live segments (ADR 0017) need no change; the UI shows a "Checking with the large model" state while a run is buffered.
- **Stop.** `should_stop` is checked between draft segments and before each refine call (ADR 0007).
- **Detection.** `detect_language` delegates to the refine model: the language decides the route, so it comes from the stronger model.
- **Off by default.** `DRAFT_MODEL_NAME=""` keeps today's single-model path. It becomes the default only if the benchmark shows a WER within 1 point of turbo at a better RTF.

## Hebrew
v1 cascades the general route only. The multilingual `small` model is weak in Hebrew, so its confidence is not trustworthy there; ivrit-ai keeps transcribing Hebrew alone until a Hebrew draft model is measured.

## Measurement
`make benchmark` gains `--draft-model`. For FLEURS en_us and he_il it reports WER, RTF and the share of audio escalated, for a sweep of the escalation threshold. The README shows the curve and the chosen point.

## Result
`make benchmark-wer` on FLEURS en_us, 40 clips, seed 0, Apple M1 CPU, int8, beam 5, run back to back:

| Engine | WER [95% CI] | CER | RTF | Segments escalated |
|--------|--------------|-----|-----|--------------------|
| `large-v3-turbo` alone | 4.8% [3.1%, 6.6%] | 2.7% | 0.45 | - |
| `small` draft, `large-v3-turbo` refine, word probability 0.5 | 5.3% [3.3%, 7.1%] | 2.6% | 0.45 | 35% |

WER stays within the 1-point bound, but RTF does not improve: on 5 to 20 s clips the draft pass costs almost as much as it saves, and about a third of the segments are refined anyway. The cascade stays off by default. It is worth re-measuring on long English recordings, where the draft model's lower RTF has room to pay off, and with a lower escalation threshold.

## Consequences
- Memory: a third model resident (about 0.5 GB for `small` int8).
- Speed: if 10 to 20 % of the audio is escalated, RTF should drop 2x to 3x against turbo alone. This is an estimate until the benchmark runs.
- Risk: a small model can be confidently wrong, and those spans are never escalated. The benchmark's WER, not the flags, is the check.
- Risk: seams. Clamping to confident neighbours and the midpoint rule keep them clean; a regression test covers a run at the start, middle and end of a file.

## Tests (red first)
`tests/unit/test_cascade.py` with two `FakeEngine`s: only flagged runs reach the refine engine; timestamps are shifted by the window start; ids stay contiguous; a worse refinement keeps the draft; `should_stop` during a refine stops the job; with `DRAFT_MODEL_NAME=""` the cascade is not built.
