# Glossary

The domain language of this service. Use these words in code, tests, logs and docs. New to speech recognition or backend terms (Whisper, WER, 202, Docker)? Read [docs/guides/start-here.md](docs/guides/start-here.md) first.

**Media file**: the audio or video file a user uploads. Stored on disk as `{job_id}{ext}` and deleted when processing ends. _Avoid_: upload (that is the HTTP action), input.

**Job**: one request to transcribe one media file. A row in the `jobs` table, identified by a UUID4 that also acts as its access key. _Avoid_: task, request.

**Job status**: one of `queued`, `processing`, `completed`, `failed`, `cancelled`. The last three are **terminal**: a job never leaves them.

**Transition**: a change of job status, applied only through `JobRepository.transition(id, from, to)`, which succeeds for exactly one caller when two race.

**Intake**: everything that happens inside the upload request, cheapest check first: size limit, rate limit, extension and language, queue admission, saving the media file, probing it, inserting the job as `queued`. Ends with `202` or an error, never with a half-created job. Owned by `Intake`.

**Job lifecycle**: everything from `queued` to a terminal status: queueing, workers, cancellation, deadline, progress, restart recovery, cleanup. Owned by `JobService`.

**Admission**: the intake check that the queue has room: the count of `queued` jobs in SQLite is below `MAX_QUEUE_SIZE`. Not the size of the in-memory queue.

**Probe**: running `ffprobe` on the media file to read its duration and confirm it has an audio stream.

**Normalized audio**: the 16 kHz mono WAV, loudness-levelled with `dynaudnorm` (ADR 0019), that ffmpeg produces from the media file under `DATA_DIR/work`. The engine only ever reads this. Its recipe is named by `AUDIO_PIPELINE` and is part of the `content_key`.

**Watch**: following one job as it changes, from `JobService.watch` to the `/events` stream (ADR 0019). A watcher is woken by the engine thread on each segment. _Avoid_: subscribe, listen.

**Engine**: the module that turns normalized audio into segments. Interface: `load()` and `transcribe(path, language, on_segment, should_stop, *, hotwords)`. Adapters: `FasterWhisperEngine`, `FakeEngine`, `RoutingEngine`, `WindowPoolEngine`.

**Routing**: choosing which model transcribes a job by its language (ADR 0013): Hebrew goes to the Hebrew model, every other language to the general model. Done by `RoutingEngine`. `routed_by` records whether the language was `detected` or `requested`.

**Window**: a slice of the normalized audio, cut at silences, that one model call transcribes (ADR 0020). Window 0 is at most `FIRST_WINDOW_SEC`, the rest at most `WINDOW_SEC`. Planned by `plan_windows`. _Avoid_: chunk (faster-whisper's own 30 s chunks are a different thing).

**Window pool**: `WindowPoolEngine`: runs up to `WINDOW_WORKERS` windows of one job at once, window 0 first, and emits segments strictly in window order so ids stay contiguous.

**Escalation**: transcribing an unsure window again with the strong model (`STRONG_MODEL_NAME`, `HEBREW_STRONG_MODEL_NAME`); the strong result replaces the fast one when its mean word probability is at least as high. A window is unsure below `ESCALATE_BELOW` or when any segment has a flag.

**Breaker**: per strong model, shared across jobs: opens when a strong call raises or exceeds `WINDOW_BUDGET_SEC`, so unsure windows keep the fast result; closes after `BREAKER_COOLDOWN_SEC`.

**First-segment time**: seconds from the start of a job's processing to its first segment; `transcript.metrics.first_segment_sec`, shown in the UI as "first words".

**Language detection**: the general model reading the first 30 s of speech and naming its language and probability. Runs only when the job has no requested language.

**Segment flag**: a review hint on a segment, never a deletion (ADR 0014): `possible_hallucination` or `low_confidence`. _Avoid_: error, warning.

**Content cache**: reuse of a completed job's transcript when a new upload has the same `content_key` (file sha256 + model names + language + hotwords + beam size + batch size + audio pipeline + window and escalation settings, ADR 0016, 0020). The new job is inserted already `completed` with `cached_from` set to the source job; the engine does not run. _Avoid_: dedup, memoization.

**Hotwords**: names and terms the user supplies at upload to bias recognition (faster-whisper `hotwords`). Shown in the UI as "names and terms". _Avoid_: vocabulary, glossary.

**Model**: the Whisper weights an engine loads, named by `MODEL_NAME` (a faster-whisper alias or an HF repo, for example `ivrit-ai/whisper-large-v3-turbo-ct2`).

**Segment**: one timed piece of transcript text with `start`, `end`, `text`, per-word timings and probabilities, decoding scores and **segment flags**. Empty-text segments are dropped.

**Transcript**: the result of a completed job: language, language probability, `routed_by`, the model that ran, duration, full text and segments. Stored as `result_json`; its JSON shape follows OpenAI's `verbose_json`.

**Export format**: a rendering of a transcript for download: `txt`, `srt`, `vtt`, `json`. Pure functions in `domain/formats.py`.

**Worker**: a background asyncio task inside `JobService` that takes job ids from the queue and runs one job at a time. `WORKER_CONCURRENCY` workers share one loaded model.

**Cancellation**: a user asking to stop a job. A `queued` job becomes `cancelled` at once; a `processing` job stops at the next segment boundary.

**Deadline**: the latest time a job may finish: `duration × 3 + 300` seconds after it starts. Past it the job fails with `timeout`.

**Interrupted**: the failure code for a job that was `processing` when the process restarted.

**Ready**: the service has loaded its model and has at least 1 GB free disk. `/ready` reports it; `/health` only reports that the process is alive.

**RTF (real-time factor)**: processing time divided by audio duration. Below 1 means faster than real time.

**WER (word error rate)**: the benchmark's accuracy measure against a reference transcript, computed with `jiwer`.
