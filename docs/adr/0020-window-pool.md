# 0020. Window pool: parallel windows of one job

Status: Rejected (2026-12-15, measured). Related: [0013](0013-language-routing.md) (routing), [0014](0014-decoding-profile.md) (decoding profile, `BATCH_SIZE`), [0018](0018-draft-and-refine.md) (refine).

## Context
One job runs as one sequential `WhisperModel.transcribe` over the whole file. A 12-minute Hebrew voice note takes minutes on a laptop, so the idea was to cut the audio at silences into windows, decode several at once, and escalate unsure windows to a stronger model. A prototype (`WindowPoolEngine`) was built and measured.

## Decision
Not adopted. The prototype was removed. What stays is the observability it needed: `Segment.model`, `transcript.metrics` (`first_segment_sec`, segments per model), the UI speed line and `scripts/measure_job.py`.

## Measurements
M1 MacBook Air, 8 cores, native, a 12:14 Hebrew WhatsApp voice note, ivrit-ai turbo, single runs:

| Run | Time | RTF | First words |
|-----|------|-----|-------------|
| main (sequential) | 211 s | 0.288 | 22 s |
| pool, 3 windows | 232 s | 0.316 | 21 s |
| pool, 4 windows | 213 s | 0.290 | 34 s |

The pool transcript also differed from main by about 12%.

`BATCH_SIZE` ([0014](0014-decoding-profile.md)) on the same note: 162.5 s to 152.0 s engine-only (1.07x), segments merged from 145 to 25, and on 40 concatenated FLEURS Hebrew clips WER went from 50.4% to 53.3%.

Docker (8 CPU, 7.75 GiB) took 241 s against 211 s native. Engine-only the note takes 163 s: ffmpeg 1 s, language detection 4.6 s, decode 162.6 s. Server bookkeeping costs about 6 s per 180 s of audio.

CTranslate2 already uses every core for one call, so parallel windows split the same cores between them and gain nothing, and each window pays its own start-up and edge effects. Batching saves little on CPU and drops the anti-hallucination checks (fallback on temperature, compression ratio and log-probability).

## Consequences
- The levers left are hardware, not CPU settings: a GPU (`Dockerfile.gpu`), or the Apple GPU through MLX outside Docker.
- `DEVICE`, `COMPUTE_TYPE`, `CPU_THREADS` and `BATCH_SIZE` stay as they were.
- Per-window escalation is not built; ADR 0018's draft-and-refine remains the only escalation design, off by default.
