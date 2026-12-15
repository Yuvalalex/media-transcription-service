# 0020. Window pool: parallel acoustic windows, per-window escalation and a speed breaker

Status: Accepted (2026-12-15, Yuval asked for it; numbers in the README after the Mac run). Changes how a routed model runs a job ([0013](0013-language-routing.md) routing and [0014](0014-decoding-profile.md) flags stay). Supersedes [0018](0018-draft-and-refine.md): escalation is now per window, inside the pool.

## Context
One job ran as one sequential `WhisperModel.transcribe` over the whole file. On an 8-core M1 a 12-minute Hebrew voice note took minutes, the first words appeared only after the first 30 s chunk was fully decoded, and a CTranslate2 call with beam search leaves cores idle between small decoder steps. Yuval asked for: 3 to 4 windows at once with ordered streaming, the first window first, a breaker that stops waiting on a slow model, escalation of unsure windows to the strongest model, one ffmpeg pass, and speed numbers in the UI.

Everything runs locally, so there are no quotas or HTTP 429s. The breaker's local equivalents are a model that raises (out of memory, failed load) and a model that is too slow for this machine.

## Decision
- **Where.** `engines/windows.py` (pure) plans windows; `engines/pool.py` holds `WindowPoolEngine(fast, strong=None)`, an `Engine` adapter. `build_engine` wraps each route: `RoutingEngine(general=WindowPoolEngine(turbo, STRONG_MODEL_NAME), hebrew=WindowPoolEngine(ivrit-ai turbo, HEBREW_STRONG_MODEL_NAME))`. API, queue and storage do not change.
- **One ffmpeg pass.** ffmpeg still writes one normalized WAV per job (ADR 0004); the WAV is read once into memory and windows are slices of that array. No per-window process, no per-window file. The WAV is deleted in `JobService._run`'s `finally`, as before.
- **Windows.** Silero VAD (`faster_whisper.vad.get_speech_timestamps`) finds speech once. Spans are packed into windows of at most `WINDOW_SEC` (28 s), cut only in silence. The first window is at most `FIRST_WINDOW_SEC` (8 s) so it decodes fastest.
- **Pool.** `WINDOW_WORKERS` (3) threads run windows on one model loaded with `num_workers=WINDOW_WORKERS` and `cpu_threads = cores // WINDOW_WORKERS` when `CPU_THREADS=0`, so calls run in parallel instead of serializing. Window 0 is submitted first (priority); results are emitted through `on_segment` strictly in window order, so live segments (ADR 0017) stay append-only with contiguous ids.
- **Escalation.** A window is unsure when its mean word probability is below `ESCALATE_BELOW` (0.6) or any segment is flagged by `flag_segment`. An unsure window is transcribed again by the strong model (when configured and its breaker is closed) and the strong result replaces it when its mean word probability is at least the fast one's. Every segment records `model`.
- **Breaker.** Per strong model, in memory, shared across jobs: it opens when a strong call raises or takes longer than `WINDOW_BUDGET_SEC` (8 s). While open, unsure windows keep the fast result (still flagged) instead of waiting. It closes after `BREAKER_COOLDOWN_SEC` (300 s). A fast-model error is not hidden: the job fails as before.
- **Metrics.** `Transcript.metrics`: windows, escalated windows, breaker state, segments per model, and `first_segment_sec` (set by `JobService` when the first segment arrives). The UI shows, when a job completes: total time, "N× real time", first words, and models used.
- **Stop.** `should_stop` is checked before each window starts and after each window; pending windows are cancelled (ADR 0007).

## Consequences
- Faster wall time when the machine has idle cores; the README measures by how much on the 12:14 WhatsApp note (before vs after).
- `condition_on_previous_text` was already off (ADR 0014), so windows lose no context the old path used.
- Memory: a strong model adds ~1.5 GB int8. It is off unless `STRONG_MODEL_NAME` / `HEBREW_STRONG_MODEL_NAME` are set.
- Window 0 still pays one 30 s encoder pass (Whisper pads every window to 30 s), so first words on CPU take a few seconds, not milliseconds. The README reports the measured number.
- Live segments reach the page over the events stream (ADR 0019) as each window is flushed, so the first window's text shows as soon as it is decoded.
