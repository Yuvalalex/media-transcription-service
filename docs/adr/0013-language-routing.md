# 0013. Route Hebrew to ivrit-ai, everything else to the general model

Status: Accepted (2026-12-15). Partially supersedes [0002](0002-engine-and-model.md): ivrit-ai is no longer env-only, it is the default Hebrew model.

## Context
Plan decision 12 (Yuval's call): a Hebrew recording should get ivrit-ai's Hebrew fine-tune, and every other language should get the general `large-v3-turbo`. ivrit-ai's model is tuned for Hebrew and is not trusted to detect other languages, so the general model must decide the language.

## Decision
- `engines/routing.py` holds `RoutingEngine`, a third adapter of the `Engine` contract that wraps two engines: `general` and `hebrew`.
- **Detection.** When the job has no language, the general model runs `WhisperModel.detect_language(audio=..., vad_filter=True)` on the first 30 s of speech (faster-whisper 1.2.1 API; one Whisper window). The result goes into the transcript as `language` and `language_probability`.
- **Routing.** `he` goes to the Hebrew engine with `language="he"` passed explicitly, so ivrit-ai never detects. Any other language goes to the general engine with the detected code passed explicitly, so it does not detect twice.
- **Manual language.** A language picked by the user skips detection and routes the same way.
- **Provenance.** The transcript records `model` (the model that actually ran) and `routed_by` (`detected` or `requested`).
- **Opt-out.** `HEBREW_MODEL_NAME=""` turns routing off: one engine, today's ADR 0002 behaviour. CI's e2e and low-memory machines use it.
- **Readiness.** Both models load at start-up, in a thread. `/ready` is 200 when the general model is loaded. If the Hebrew model fails to load, the service logs `model.load_failed` and routes Hebrew to the general model (degraded, reported by `/api/v1/config`); a general-model failure is `model_unavailable` as before (ADR 0009).

## Consequences
- Memory: two int8 turbo models are about 3 GB resident instead of 1.5 GB. The README lists it and `HEBREW_MODEL_NAME=""` halves it.
- Detection costs one extra encoder pass on 30 s of audio, small next to transcription.
- A mixed recording is routed by its first 30 s of speech. Per-segment language switching (plan idea "Hebrew and English in one sentence") was dropped by Yuval.
- The benchmark measures ivrit-ai and turbo on Hebrew so the README can show whether routing is worth the memory.
