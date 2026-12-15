# Media Transcription Service

[![CI](https://github.com/Yuvalalex/media-transcription-service/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuvalalex/media-transcription-service/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Upload an audio or video file, get a timestamped transcript (TXT, SRT, VTT, JSON). FastAPI plus [faster-whisper](https://github.com/SYSTRAN/faster-whisper) running open-source Whisper models from Hugging Face on CPU (GPU optional), in one container.

![Demo: a Hebrew and an English clip transcribed live in the web UI, then the SRT download](docs/demo/demo.gif)

A Hebrew clip (right-to-left, unsure words highlighted) and an English clip are transcribed live, the player follows the text, and the SRT is downloaded. Recorded on an Apple M1 CPU with `make demo` ([MP4](docs/demo/demo.mp4), [storyboard](docs/demo/storyboard.md)).
New to speech-to-text? Read [Start here](docs/guides/start-here.md) first.

## How it works in 30 seconds

1. **Upload.** You send an audio or video file from the web page or with `curl`.
2. **Checked.** The service rejects a bad file at once with a clear error: wrong type, too big, too long, no audio, or the queue is full.
3. **Waits its turn.** A good file becomes a job in a queue kept in SQLite, so waiting jobs survive a restart.
4. **Converted and transcribed.** A worker converts the file to plain 16 kHz mono audio with ffmpeg. Then the right Whisper model turns speech into text, one timed piece (segment) at a time. Hebrew goes to a Hebrew-tuned model, every other language to the general one.
5. **Read live, then download.** The page shows segments as they appear. When the job is done, download TXT, SRT, VTT or JSON.

## Contents

- [Start here](docs/guides/start-here.md) (from-zero guide, jargon table)
- [How it works in 30 seconds](#how-it-works-in-30-seconds)
- [Prerequisites](#prerequisites)
- [Quick start](#quick-start)
- [Using the API](#using-the-api)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Design decisions (Q&A)](#design-decisions-qa)
- [Key decisions](#key-decisions)
- [Models and licences](#models-and-licences)
- [Development](#development)
- [Testing strategy](#testing-strategy)
- [Quality and security tooling in CI](#quality-and-security-tooling-in-ci)
- [Performance](#performance)
- [Trade-offs and assumptions](#trade-offs-and-assumptions)
- [What changes at scale](#what-changes-at-scale)
- [Attribution](#attribution)

## Prerequisites

- Docker with Compose v2 (the `docker compose` command). Nothing else is needed to run the service.
- About 3 GB of free RAM with the default setup: two int8 `large-v3-turbo` models (general and Hebrew) are loaded at once, about 3 GB resident ([ADR 0013](docs/adr/0013-language-routing.md)). With `HEBREW_MODEL_NAME=` empty it is about 1.5 GB. A 2-hour file needs about 0.5 GB more while it is transcribed (one float32 copy of the audio per running job; reading it peaks at 0.47 GB, measured on Apple M1).
- About 3.5 GB of free disk for the model download (about 1.6 GB for the general model and as much again for the Hebrew one; about 2 GB with `HEBREW_MODEL_NAME=` empty), plus room for uploads while they run (a 500 MB upload at most, and its WAV).
- Apple Silicon and other arm64 hosts: the image is built from `python:3.12-slim` and Debian `ffmpeg`, so `docker compose up --build` builds for the host architecture. This has not been verified here on arm64 with the production image; the benchmark numbers below were measured on an Apple M-series CPU with `uv`, not in Docker.
- For local development only: [uv](https://docs.astral.sh/uv/) and `ffmpeg` (with `ffprobe`) on your `PATH`.

## Quick start

```bash
git clone https://github.com/Yuvalalex/media-transcription-service.git
cd media-transcription-service
cp .env.example .env        # optional: every value in it is the default
make models                 # optional, one-time download of both models (about 3 GB) into the hf-cache volume
make up                     # without make: docker compose up --build
```

Open http://localhost:8000 for the upload page (the OpenAPI docs are at `/docs`). This runs the full-quality setup: `large-v3-turbo` plus the Hebrew model.

`make models` only moves the download ahead of time. If you skip it, the first `make up` does the same download before the models load, which can take up to about 10 minutes.

What you see on the first start:

- The UI shows the banner "Loading the transcription model…" with the MB downloaded so far, until `/ready` returns 200. While `reason` is `model_loading`, `/ready` returns 503 with `downloaded_mb`.
- `make logs` prints a `model.loading_progress` line every 10 s with `elapsed_sec` and `downloaded_mb`.
- `/health` answers at once. Uploads sent during loading are accepted and wait in the queue; they run once the models are loaded.
- Later starts reuse the `hf-cache` volume and only load the models from disk, which is fast.

Low-RAM machines (under about 3 GB free): use a small model and skip the Hebrew one. Transcripts are lower quality and Hebrew is not routed to the ivrit-ai model.

```bash
MODEL_NAME=small HEBREW_MODEL_NAME= docker compose up --build
```

Without Docker: `uv sync`, install `ffmpeg`, then `DATA_DIR=./data uv run uvicorn app.main:app_factory --factory --workers 1`. `make preload` is for this path: it downloads the configured models into the local Hugging Face cache before the server starts. With Docker use `make models`.

GPU hosts: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build` (needs the NVIDIA Container Toolkit; sets `DEVICE=cuda COMPUTE_TYPE=float16`).

## Using the API

```bash
# Upload. language (ISO code such as en, he) and hotwords (names and terms, max 500 chars) are optional.
curl -s -F file=@meeting.mp3 -F language=he -F "hotwords=Kubernetes, Grafana" \
  http://localhost:8000/api/v1/transcriptions
# -> 202 {"id": "...", "status": "queued", "queue_position": 1, "links": {...}}   + Location header

# Poll: status is queued | processing | completed | failed | cancelled
curl -s http://localhost:8000/api/v1/transcriptions/$ID

# Download: format is txt | srt | vtt | json
curl -s -OJ "http://localhost:8000/api/v1/transcriptions/$ID/download?format=srt"

# Cancel a queued or processing job, or delete a finished one with its transcript
curl -s -X POST   http://localhost:8000/api/v1/transcriptions/$ID/cancel
curl -s -X DELETE http://localhost:8000/api/v1/transcriptions/$ID
```

Every error has one shape, and `request_id` matches the `X-Request-ID` response header and the log lines:

```json
{"error": {"code": "unsupported_media", "message": "...", "request_id": "..."}}
```

The full endpoint and error-code table is in [docs/architecture.md](docs/architecture.md#api). An identical re-upload reuses the finished transcript ([ADR 0016](docs/adr/0016-content-cache.md)).

## Configuration

Environment variables (or `.env`); `app/config.py` is the source of truth, `.env.example` repeats the defaults.

| Variable | Default | Meaning |
|----------|---------|---------|
| `MODEL_NAME` | `large-v3-turbo` | The speech model used for every language except Hebrew (faster-whisper name or Hugging Face repo). Bigger models are more accurate and slower |
| `HEBREW_MODEL_NAME` | `ivrit-ai/whisper-large-v3-turbo-ct2` | A second model tuned for Hebrew; Hebrew audio goes here. Empty = one model for all languages (less memory, weaker Hebrew) |
| `DRAFT_MODEL_NAME` | empty (off) | A small model (for example `small`) that drafts non-Hebrew audio; only the unsure parts go to `MODEL_NAME` ([ADR 0018](docs/adr/0018-draft-and-refine.md)). Measured: no speed gain on short clips, so off |
| `CASCADE_WORD_PROBABILITY` | `0.5` | With a draft model: a draft segment with any word below this probability is sent to `MODEL_NAME` |
| `DEVICE` | `cpu` | Where the model runs: `cpu`, `cuda` (NVIDIA GPU) or `auto` |
| `COMPUTE_TYPE` | `int8` | How compactly the model's numbers are stored (CTranslate2 quantization). `int8` is small and fast on CPU; use `float16` on a GPU |
| `CPU_THREADS` | `0` | How many CPU cores one transcription may use. 0 = the library's default |
| `DEFAULT_LANGUAGE` | empty | Language assumed when an upload names none. Empty = the model detects it |
| `BEAM_SIZE` | `5` | How many candidate sentences the model keeps while decoding (1-10). Higher is slightly more accurate and slower |
| `BATCH_SIZE` | `0` | 0 = one chunk of audio at a time with all safety checks. Above 0 = several chunks at once: faster, but some anti-hallucination checks are skipped ([ADR 0014](docs/adr/0014-decoding-profile.md)) |
| `MAX_UPLOAD_MB` | `500` | Largest accepted upload. Enforced while the bytes arrive, so a huge file is cut off early |
| `MAX_DURATION_SEC` | `7200` | Longest accepted recording (2 hours) |
| `MAX_QUEUE_SIZE` | `20` | How many jobs may wait; one more gets 503 `queue_full` |
| `WORKER_CONCURRENCY` | `1` | How many jobs are transcribed at the same time (1-8). On CPU, 1 is usually right: one job already uses all cores |
| `RATE_LIMIT_PER_MINUTE` | `10` | Uploads allowed per minute from one client IP address |
| `RESULT_TTL_HOURS` | `24` | How long finished jobs and transcripts are kept before automatic deletion |
| `MIN_FREE_DISK_MB` | `1024` | Free disk the service wants; below it `/ready` answers 503 `low_disk` |
| `DATA_DIR` | `/data` | Folder for the SQLite file, uploads and temporary work files |
| `LOG_LEVEL` | `INFO` | How much is logged: `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `LOG_JSON` | `true` | `true` = one JSON line per log event (easy for tools); `false` = human-readable |
| `PORT` | `8000` | Port on your machine in `docker-compose.yml` |

## Architecture

```mermaid
flowchart LR
    U[Client] -->|"POST /transcriptions"| I["Intake: checks the upload<br/>(limits, probe, sha256)"]
    I -->|"insert as queued"| DB[("SQLite: the job list")]
    I -.->|"wake a worker"| Q["In-memory queue (wake-up only)"]
    Q -.-> W["Worker: runs one job at a time"]
    DB --> W
    W --> F["ffmpeg: converts to<br/>16 kHz mono WAV"]
    F --> R{"Router: which model?"}
    R -->|"Hebrew"| H["Hebrew model (ivrit-ai)"]
    R -->|"any other language"| G["General model (large-v3-turbo)"]
    H --> T[Transcript]
    G --> T
    T -->|"mark completed"| DB
    U -->|"GET status or download"| DB
```

Layers import only downwards: `api -> services -> storage, engines -> domain`.

| Layer | What it does in plain words | Folder |
|-------|-----------------------------|--------|
| api | Speaks HTTP: reads the request, calls the services, shapes the reply and the error | `app/api/` |
| services | The logic. `Intake` turns an upload into a queued job. `JobService` runs a queued job to its end | `app/services/` |
| storage | Owns every SQL statement and every file path under `DATA_DIR` | `app/storage/` |
| engines | The swappable "speech to text" part: the real model, a fake for tests, and the Hebrew router | `app/engines/` |
| domain | Plain rules and data shapes (job status, transcript, SRT/VTT output). No disk, no network | `app/domain/` |

`domain` is pure; `engines` is the swappable model seam; `services` has two deep modules, `Intake` (upload to queued job) and `JobService` (queued job to terminal status). One process, one container, `--workers 1`. Start-here guide for newcomers: [docs/guides/start-here.md](docs/guides/start-here.md). Details, request path, job lifecycle and the API table: [docs/architecture.md](docs/architecture.md). How audio becomes text: [docs/guides/how-transcription-works.md](docs/guides/how-transcription-works.md). Running it: [docs/guides/operations.md](docs/guides/operations.md). Accuracy numbers: [docs/benchmarks.md](docs/benchmarks.md).

## Design decisions (Q&A)

**Why one process and not Celery/Redis?** In short: it keeps the project simple to run, with one command and nothing else to install. The model, the queue wake-up and the rate limiter live in one process, so a second uvicorn worker would load the model twice and split the queue; `--workers 1` is deliberate. Reviewers get one `docker compose up` with no broker. Scaling out means a shared queue and separate workers, which the `services` layer keeps a contained change ([ADR 0001](docs/adr/0001-single-process.md)).

**Why SQLite?** In short: a small database file remembers every job, so a restart does not lose the waiting list. Jobs must survive a restart and admission must hold after one, so SQLite (WAL mode) is the source of truth for what is waiting, and the `asyncio.Queue` only wakes workers. Every status change is a conditional `UPDATE ... WHERE status=?`, so a cancel racing a worker pickup is decided by the database. Moving to Postgres touches only `storage/` ([ADR 0003](docs/adr/0003-sqlite-is-the-queue-truth.md)).

**Why faster-whisper and large-v3-turbo?** In short: it is an open model that runs at a reasonable speed on an ordinary laptop CPU. The assignment asks for an open-source Hugging Face model, and the reviewer's machine probably has no GPU, so the default is faster-whisper (CTranslate2) with `large-v3-turbo` in int8 on CPU. A `transformers` engine was not built because it pulls PyTorch, several GB. The engine sits behind one contract, so swapping the model touches only `app/engines/` ([ADR 0002](docs/adr/0002-engine-and-model.md)).

**How is Hebrew handled?** In short: Hebrew audio goes to a model trained for Hebrew, and everything else goes to the general model. A `RoutingEngine` sends Hebrew to `ivrit-ai/whisper-large-v3-turbo-ct2` and every other language to the general model. The general model detects the language on the first 30 s of speech, because the ivrit-ai model is not trusted to detect other languages; the transcript records which model ran. The cost is about 3 GB resident instead of 1.5 GB, and `HEBREW_MODEL_NAME=""` turns routing off ([ADR 0013](docs/adr/0013-language-routing.md)).

**What happens on cancel or timeout?** In short: the job stops after the sentence it is working on, usually within seconds, not at the instant you click. A Python thread cannot be killed, so each job has a stop event that the engine checks after every segment. Cancellation or the deadline (`duration x 3 + 300 s`) therefore takes effect at the next segment boundary, typically seconds. Cancel keeps the record as `cancelled`; DELETE removes the record and files ([ADR 0007](docs/adr/0007-cooperative-stop.md), [ADR 0006](docs/adr/0006-cancel-and-delete.md)).

**What happens if the service restarts mid-job?** In short: waiting jobs carry on; the one that was running is marked failed and must be uploaded again. On startup, jobs that were `processing` fail with `interrupted`, and `queued` jobs are re-enqueued in creation order. Because SQLite holds the state, nothing waiting is lost; the interrupted job has to be uploaded again ([ADR 0003](docs/adr/0003-sqlite-is-the-queue-truth.md)).

**Why plain HTML, no React?** In short: the page is a few small static files, so nothing needs to be built or installed to use or review it. The UI is plain HTML, CSS and native ES modules served by FastAPI, with no framework and no build step, so the reviewer needs no front-end toolchain. Limits come from `GET /api/v1/config`, text is rendered with `textContent` only, and a CSP allows same-origin scripts only ([ADR 0008](docs/adr/0008-plain-html-ui.md)).

**Why no auth?** In short: there are no accounts; whoever knows a job's long random id can see it, so the service belongs behind a trusted network. Job ids are UUID4 (122 random bits), so knowing the id is the permission, and the service is assumed to sit behind a trusted network or proxy. Rate limiting keys on the connection's peer IP because no trusted proxy header can be assumed. Both are listed as trade-offs with the production alternative ([ADR 0010](docs/adr/0010-no-auth.md)).

## Key decisions

All ADRs, with their status, are indexed in [docs/adr/README.md](docs/adr/README.md).

- [0001](docs/adr/0001-single-process.md) One process, one container, `--workers 1`.
- [0002](docs/adr/0002-engine-and-model.md) faster-whisper, large-v3-turbo, int8 on CPU; ivrit-ai via env.
- [0003](docs/adr/0003-sqlite-is-the-queue-truth.md) SQLite is the source of truth for queued jobs.
- [0004](docs/adr/0004-ffmpeg-subprocess.md) ffmpeg and ffprobe run as subprocesses.
- [0005](docs/adr/0005-upload-limits.md) Upload limits enforced while bytes arrive.
- [0006](docs/adr/0006-cancel-and-delete.md) Cancel and delete are separate endpoints.
- [0007](docs/adr/0007-cooperative-stop.md) Cancellation and deadline stop between segments.
- [0008](docs/adr/0008-plain-html-ui.md) Plain static HTML UI.
- [0009](docs/adr/0009-model-download-at-first-start.md) Model downloads at first start into a volume.
- [0010](docs/adr/0010-no-auth.md) No accounts; the job id is the key.
- [0011](docs/adr/0011-job-lifecycle-module.md) JobService owns the whole job lifecycle.
- [0012](docs/adr/0012-intake-module.md) Intake is its own module.
- [0013](docs/adr/0013-language-routing.md) Route Hebrew to ivrit-ai, everything else to the general model.
- [0014](docs/adr/0014-decoding-profile.md) Sequential quality decoding by default; batching is a measured flag.
- [0015](docs/adr/0015-closed-plan-decisions.md) Plan decisions closed at approval.
- [0016](docs/adr/0016-content-cache.md) Content cache: an identical upload reuses a completed transcript.
- [0017](docs/adr/0017-live-transcript-ui.md) Live transcript UI: live segments, word-level playback, direction from language.

## Models and licences

| Model | Used for | Licence |
|-------|----------|---------|
| `large-v3-turbo` = [mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) | General model, 99 languages | MIT |
| [ivrit-ai/whisper-large-v3-turbo-ct2](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ct2) | Hebrew | Apache-2.0 |
| `tiny` ([Systran/faster-whisper-tiny](https://huggingface.co/Systran/faster-whisper-tiny)) | Tests and benchmark only | MIT |

The accuracy benchmark also uses [google/fleurs](https://huggingface.co/datasets/google/fleurs) (CC-BY-4.0): benchmark only; its audio stays in the Hugging Face cache, and the sampled reference sentences in `docs/benchmarks/fleurs.json` keep that licence.

The service code is MIT ([LICENSE](LICENSE)). Check each model card before commercial use.

## Development

```bash
uv sync                          # install, including dev tools
uv run pre-commit install        # ruff and friends on every commit
make lint                        # ruff check, ruff format --check, mypy --strict
make test                        # unit + integration, fake engine, coverage gate 80%
make e2e                         # real tiny model on tests/data/jfk.flac (downloads it once)
make browser                     # UI in headless Chromium (first: uv run playwright install chromium)
make test-long                   # the 2-hour stress test (slow)
make benchmark                   # load time, RTF and WER table (MODELS=tiny,small)
make benchmark-wer               # WER/CER/RTF on FLEURS he+en (N=40, real models)
make tradeoffs                   # refresh the trade-off table below
uv run python -m scripts.transcribe_file tests/data/jfk.flac --model tiny --hebrew-model "" --format srt
```

`make help` lists every target. Commits follow Conventional Commits; run `make lint test` before each.

## Testing strategy

- Unit and integration tests run on `FakeEngine`, a temp `DATA_DIR` and a temp SQLite per test, so they never download a model and run in seconds.
- Media fixtures (silence, tone, video without audio, the 3-minute and 2-hour files) are generated with ffmpeg inside the tests; the only binary in the repo is `tests/data/jfk.flac`.
- Tests go through module interfaces (`Intake`, `JobService`, the HTTP routes, `Engine`), and every error code in the API table has an integration test.
- `make e2e` runs the real `tiny` model on `jfk.flac` and a 3-minute file; it runs in CI as its own job. It also routes one Hebrew clip from FLEURS (CC-BY-4.0, "FLEURS, Conneau et al., Google"; fetched at test time, never committed) through language detection (the `small` model, because `tiny` misreads that clip as Romanian on some CPUs) to the ivrit-ai model.
- `make test-long` pushes a 2-hour file through and checks `/health` stays responsive.
- Coverage is measured with pytest-cov, reported to Codecov, and gated at 80%.

## Quality and security tooling in CI

| Tool | What it checks |
|------|----------------|
| ruff, mypy `--strict` | Lint, format, types (app, tests, scripts) |
| pytest + Codecov | Tests and coverage gate |
| pip-audit | Known CVEs in the locked dependencies |
| hadolint | Dockerfile lint |
| Trivy | Fixable HIGH/CRITICAL findings in the built image |
| CodeQL | Static security analysis of the Python code |
| Dependabot | Weekly updates for uv, GitHub Actions and Docker base image |
| Secret scanning | GitHub secret scanning and push protection (repository setting) |

## Performance

Two numbers appear below. **WER** (word error rate) is the share of words the model got wrong compared with a human-written text: 5 wrong words out of 100 is WER 5%, and lower is better. **RTF** (real-time factor) is processing time divided by audio length: a 10-minute file that takes 5 minutes is RTF 0.5 (faster than real time); RTF 1.3 means it takes longer than the audio itself. How to read them in full: [docs/benchmarks.md](docs/benchmarks.md#how-to-read-these-numbers).

### Accuracy (FLEURS, WER/CER)

`make benchmark-wer N=40`: 40 FLEURS test clips per language, language forced, Apple M1 CPU (idle), int8, beam 5.

| Language | Model | Clips | WER [95% CI] | CER | RTF | Load (s) |
|----------|-------|-------|--------------|-----|-----|----------|
| he | ivrit-ai/whisper-large-v3-turbo-ct2 | 40 | 20.3% [14.5%, 26.9%] | 8.4% | 0.62 | 2.5 |
| he | large-v3-turbo | 40 | 32.3% [24.1%, 41.6%] | 12.9% | 0.73 | 3.0 |
| en | large-v3-turbo | 40 | 4.8% [3.1%, 6.6%] | 2.7% | 0.52 | 2.8 |

```mermaid
xychart-beta
    title "WER on FLEURS (40 clips each, lower is better)"
    x-axis ["he ivrit-ai", "he general", "en general"]
    y-axis "WER %" 0 --> 45
    bar [20.3, 32.3, 4.8]
```

The ivrit-ai model cuts Hebrew WER by about 12 points (about 37% relative) at the same speed, which is why Hebrew is routed to it. English is in the low single digits. 40 clips of read speech is a ranking, not a prediction for real uploads; method and limitations are in [docs/benchmarks.md](docs/benchmarks.md).

### Speed

The FLEURS clips are 5 to 20 s long, and Whisper decodes in 30 s windows, so their RTF overstates the cost of real uploads. On long Hebrew audio (ivrit-ai turbo, Apple M1 CPU, idle):

| Input | Length | RTF | Wall time |
|-------|--------|-----|-----------|
| FLEURS Hebrew clips joined into one file | 6.6 min | 0.16 | 65 s |
| A real voice note, engine only | 12.2 min | 0.22 | 2.7 min |
| The same voice note uploaded through the service (3 runs) | 12.2 min | 0.29 to 0.42 | 3.5 to 5 min |

Settings measured on the same machine and rejected:

| Setting | Result | Kept |
|---------|--------|------|
| `BATCH_SIZE=8` or `16` ([ADR 0014](docs/adr/0014-decoding-profile.md)) | 1.07x to 1.3x faster, but WER about 3 points worse on the 6.6-minute file | Sequential decoding |
| `CPU_THREADS=6` or `8` | No consistent gain over the default; 8 was slower | Default |
| ivrit-ai `whisper-large-v3` (not turbo) | WER 25.4% against 21.5% on the same 10 Hebrew clips, and 4.5x slower | Turbo |
| Apple GPU (`device="mps"`, experimental in CTranslate2 4.9.3) | Failed on every Hebrew clip | CPU |
| `DRAFT_MODEL_NAME=small`: small model drafts, turbo refines the unsure spans ([ADR 0018](docs/adr/0018-draft-and-refine.md)) | English WER 5.3% against 4.8%, same RTF (0.45), 35% of segments refined | Off (built, one setting away) |
| VAD silence and threshold sweep | No change to the quiet words that are dropped (see [limitations](docs/benchmarks.md#limitations)) | Defaults |

`make benchmark` keeps a quick smoke check on `tests/data/jfk.flac` (11 s of English): `MODELS=tiny,small,large-v3-turbo`.

## Trade-offs and assumptions

Every shortcut in the code carries a `# TRADE-OFF:` comment. This table is generated by `make tradeoffs` (`scripts/tradeoffs.py`).

<!-- tradeoffs:begin -->
| File | Trade-off |
|------|-----------|
| `app/api/routes.py:24` | no authentication, every client sees every job (ADR 0010); production would add an auth layer and per-owner jobs (upgrade when the service leaves a trusted network). |
| `app/api/routes.py:98` | Starlette spools the multipart body to a temp file (TMPDIR=/data/tmp in the image) before this runs, so the rate limit is checked after the body arrives. Production would rate-limit at the proxy and stream uploads straight to object storage. |
| `app/api/routes.py:120` | one open connection per viewer, fanned out in this process only (ADR 0019); production would publish job changes through a broker so any worker process can serve them (upgrade when the service runs more than one process). |
| `app/engines/__init__.py:19` | counts every cached model, not just the one downloading, and gives no total; production would ask the hub for the file sizes (upgrade when a real percentage is needed). |
| `app/engines/cascade.py:31` | cumulative and unsynchronised, read only by the benchmark; production would export a metric (upgrade when the share must be watched per job). |
| `app/engines/cascade.py:151` | runs are refined one at a time inside the draft callback, so the draft pauses meanwhile; production would batch runs or refine on a separate worker (upgrade when escalated share is high and jobs are long). |
| `app/engines/faster_whisper_engine.py:108` | a thread cannot be killed, so stop waits for the current segment; production would run the model in a killable subprocess (upgrade when segments take tens of seconds). |
| `app/engines/faster_whisper_engine.py:144` | the whole file is held in memory as float32 (~460 MB per 2 h job, per running worker); production would stream chunks to the model (upgrade when files exceed 2 h or several workers share a small host). |
| `app/services/jobs.py:331` | the cache is shared by all clients (ADR 0016); production would scope the key by owner (upgrade when accounts exist). |
| `app/services/jobs.py:516` | the whole partial transcript is rewritten on each write, so the interval grows with the segment count; production would append only new segments (upgrade when transcripts exceed a few thousand segments). |
| `app/services/media.py:74` | cancel and shutdown wait for ffmpeg to finish (14.6 s for a 2-hour file on M1); production would run it with Popen and kill it on stop (upgrade when conversion takes more than ~15 s). |
| `app/services/rate_limit.py:12` | in-process memory, keyed by the connection's peer IP. Production would keep the window in Redis (shared across replicas) and read the client IP from a trusted proxy header. |
| `app/static/history.js:9` | the dictionary lives in this browser's localStorage (no accounts, ADR 0010); production would keep it per user on the server (upgrade when accounts exist). |
| `app/static/history.js:71` | history lives in this browser's localStorage because there are no accounts (ADR 0010: the job id is the key), and each entry's status costs a full GET of the job; production would keep history per user on the server with a status-only list endpoint (upgrade when accounts exist). |
| `app/static/timeline.js:6` | one DOM node per segment, gaps between segments are not drawn; production would draw a canvas with time-proportional buckets (upgrade when 2-hour files make the strip slow). |
| `app/static/upload.js:119` | the recording is held in memory until Stop and capped at 30 minutes; production would stream chunks to the server (upgrade when long dictation is a real use). |
| `Dockerfile:36` | one uvicorn worker on purpose (ADR 0001): the model, queue and rate limiter live in process memory. Production would scale with a shared queue and separate workers. |
<!-- tradeoffs:end -->

Assumptions: the service sits behind a trusted network or proxy (no auth, [ADR 0010](docs/adr/0010-no-auth.md)); one host runs one container; uploads are a few hundred MB, not a data lake; transcripts are disposable after `RESULT_TTL_HOURS`.

## What changes at scale

None of this is built or tested. It is the design I would move to when one container is no longer enough, tied to the trade-offs above.

```mermaid
flowchart LR
    C[Clients] --> GW[API gateway<br/>auth, quotas]
    GW --> A[Stateless API replicas]
    A --> OS[(Object storage<br/>uploads, results)]
    A --> PG[(Postgres<br/>job state)]
    A --> Q[[Queue<br/>Redis or SQS]]
    Q --> W[GPU worker pool<br/>autoscaled on queue depth]
    W --> OS
    W --> PG
    A -.-> O[Observability<br/>metrics, traces, alerts]
    W -.-> O
```

- **GPU workers.** `Dockerfile.gpu` and `DEVICE=cuda COMPUTE_TYPE=float16` exist today. On a GPU, set `BATCH_SIZE` above 0 (batched inference, [ADR 0014](docs/adr/0014-decoding-profile.md)) and re-measure RTF with `make benchmark`; batching trades some anti-hallucination checks for speed, so compare WER before turning it on. Throughput then comes from more GPU workers, not a bigger one.
- **External queue.** Today SQLite is the truth and `asyncio.Queue` only wakes workers ([ADR 0001](docs/adr/0001-single-process.md), [ADR 0003](docs/adr/0003-sqlite-is-the-queue-truth.md)). With several workers it becomes Redis or SQS, which deliver at least once, so a job can be delivered twice. `JobRepository.transition(id, from, to)` is already a conditional UPDATE, so the second delivery fails the `queued -> processing` step and is skipped. A worker that dies mid-job needs a visibility timeout in place of today's "fail `processing` jobs as `interrupted` on startup".
- **Object storage.** Uploads and results sit on a local volume today. At scale the client uploads to S3 with a presigned URL, so the bytes never pass through the API (this removes the spooling trade-off at `app/api/routes.py`), and workers stream from and to the bucket. Postgres replaces SQLite behind `storage/` only.
- **Horizontal scaling.** API replicas are stateless behind a load balancer. The worker pool is sized by queue depth, and each worker loads the model once at start, so scaling is by workers, not by threads per process. The rate limiter moves from process memory to Redis (the `app/services/rate_limit.py` row), and the client IP is read from a trusted proxy header.
- **Observability.** Structured JSON logs with a request id exist today. Add Prometheus metrics (queue depth, RTF, failures by error code), OpenTelemetry traces from upload to completion, and alerts on `/ready` and on queue age.
- **Auth and multi-tenancy.** There is no auth today ([ADR 0010](docs/adr/0010-no-auth.md)). Put API keys or OIDC at the gateway, store an owner on each job, and scope the content cache key by tenant ([ADR 0016](docs/adr/0016-content-cache.md)) so one tenant never receives another's transcript. Add per-tenant quotas and rate limits.

What stays the same: the `Engine` seam, the `Intake` and `JobService` interfaces, and the status transitions. The change is in `storage/`, the queue behind `JobService`, and a worker entry point that runs `JobService` without the API.

Product next steps: speaker diarization (for example pyannote) as an optional post-step, streaming (real-time) transcription instead of upload-then-poll, and billing and metering per tenant on the same API keys.

## Attribution

`tests/data/jfk.flac` is an excerpt of John F. Kennedy's 1961 inaugural address, a US government work in the public domain. It is the sample commonly used by the Whisper project. The Hebrew clip in the demo (`docs/demo/demo.gif`, `demo.mp4`) is from [Google FLEURS](https://huggingface.co/datasets/google/fleurs) ("FLEURS, Conneau et al., Google", CC-BY-4.0). The service code is MIT ([LICENSE](LICENSE)); model licences are in the table above.
