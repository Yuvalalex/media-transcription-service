# Media Transcription Service

Upload an audio or video file, get a timestamped transcript (TXT, SRT, VTT, JSON). FastAPI plus [faster-whisper](https://github.com/SYSTRAN/faster-whisper) running open-source Whisper models from Hugging Face on CPU (GPU optional), in one container.

**Try it live:** https://huggingface.co/spaces/Yuvalalex/media-transcription (demo: base model, CPU, 50 MB / 10 min limits)

## Quick start

```bash
git clone <this repo> && cd media-transcription-service
cp .env.example .env        # optional: every value in it is the default
docker compose up --build
```

Open http://localhost:8000 for the upload page (the OpenAPI docs are at `/docs`).

The first start downloads about 1.6 GB of model weights into the `hf-cache` volume. `/health` answers at once; `/ready` returns 503 `model_loading` until the models are loaded, and the compose healthcheck allows 10 minutes for it. Watch it with `make logs`.

For a fast first run, use a small model and skip the Hebrew one:

```bash
MODEL_NAME=small HEBREW_MODEL_NAME= docker compose up --build
```

Without Docker: `uv sync`, install `ffmpeg`, then `DATA_DIR=./data uv run uvicorn app.main:app_factory --factory --workers 1`. `make preload` downloads the configured models ahead of time.

GPU hosts: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build` (needs the NVIDIA Container Toolkit; sets `DEVICE=cuda COMPUTE_TYPE=float16`).

### Deploy your own Space

1. Create a Docker Space (blank template, free CPU) at https://huggingface.co/new-space.
2. Clone it: `git clone https://huggingface.co/spaces/<user>/<space>`.
3. Copy the files it needs: `deploy/hf-space/sync.sh path/to/<space>` (app code, lockfile, the Space `Dockerfile` and `README.md`).
4. Commit and push from the Space clone; use a Hugging Face write token as the password: `git add -A && git commit -m "Sync" && git push`.

The Space builds the image and listens on port 7860 with demo defaults (`MODEL_NAME=base`, no Hebrew routing, 50 MB / 10 min limits); override them under Settings, Variables.

## Using the API

```bash
# Upload. language (ISO code such as en, he) and hotwords (names and terms, max 500 chars) are optional.
curl -s -F file=@meeting.mp3 -F language=he -F "hotwords=Kubernetes, Yuval" \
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
| `MODEL_NAME` | `large-v3-turbo` | General Whisper model (faster-whisper name or HF repo) |
| `HEBREW_MODEL_NAME` | `ivrit-ai/whisper-large-v3-turbo-ct2` | Hebrew is routed here; empty = one model for all languages |
| `DEVICE` | `cpu` | `cpu`, `cuda` or `auto` |
| `COMPUTE_TYPE` | `int8` | CTranslate2 quantization (`float16` on GPU) |
| `CPU_THREADS` | `0` | 0 = library default |
| `DEFAULT_LANGUAGE` | empty | Used when an upload gives none; empty = detect |
| `BEAM_SIZE` | `5` | Beam search width, 1-10 |
| `BATCH_SIZE` | `0` | 0 = sequential quality decoding; >0 = batched, faster, fewer anti-hallucination checks ([ADR 0014](docs/adr/0014-decoding-profile.md)) |
| `MAX_UPLOAD_MB` | `500` | Upload size limit, enforced while bytes arrive |
| `MAX_DURATION_SEC` | `7200` | Longest accepted media |
| `MAX_QUEUE_SIZE` | `20` | Queued jobs before 503 `queue_full` |
| `WORKER_CONCURRENCY` | `1` | Jobs transcribed at once (1-8) |
| `RATE_LIMIT_PER_MINUTE` | `10` | Uploads per minute per client IP |
| `RESULT_TTL_HOURS` | `24` | Finished jobs and transcripts are deleted after this |
| `MIN_FREE_DISK_MB` | `1024` | `/ready` is 503 `low_disk` below this |
| `DATA_DIR` | `/data` | SQLite file, uploads and work files |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `LOG_JSON` | `true` | One JSON line per log event |
| `PORT` | `8000` | Host port in `docker-compose.yml` |

## Architecture

```mermaid
flowchart LR
    U[Client] -->|POST /transcriptions| I[Intake<br/>limits, probe, sha256]
    I -->|insert queued| DB[(SQLite jobs)]
    I -.->|wake| Q[asyncio.Queue]
    Q -.-> W[Worker in JobService]
    DB --> W
    W --> F[ffmpeg<br/>16 kHz mono WAV]
    F --> R{RoutingEngine}
    R -->|he| H[ivrit-ai model]
    R -->|other| G[large-v3-turbo]
    H --> T[Transcript]
    G --> T
    T -->|completed| DB
    U -->|GET / download| DB
```

Layers import only downwards: `api -> services -> storage, engines -> domain`. `domain` is pure; `engines` is the swappable model seam; `services` has two deep modules, `Intake` (upload to queued job) and `JobService` (queued job to terminal status). One process, one container, `--workers 1`. Details, request path, job lifecycle and the API table: [docs/architecture.md](docs/architecture.md). How audio becomes text: [docs/guides/how-transcription-works.md](docs/guides/how-transcription-works.md). Running it: [docs/guides/operations.md](docs/guides/operations.md).

## Key decisions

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

## Models and licences

| Model | Used for | Licence |
|-------|----------|---------|
| `large-v3-turbo` = [mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) | General model, 99 languages | MIT |
| [ivrit-ai/whisper-large-v3-turbo-ct2](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ct2) | Hebrew | Apache-2.0 |
| `tiny` ([Systran/faster-whisper-tiny](https://huggingface.co/Systran/faster-whisper-tiny)) | Tests and benchmark only | MIT |

The service code is MIT ([LICENSE](LICENSE)). Check each model card before commercial use.

## Development

```bash
uv sync                          # install, including dev tools
uv run pre-commit install        # ruff and friends on every commit
make lint                        # ruff check, ruff format --check, mypy --strict
make test                        # unit + integration, fake engine, coverage gate 80%
make e2e                         # real tiny model on tests/data/jfk.flac (downloads it once)
make test-long                   # the 2-hour stress test (slow)
make benchmark                   # load time, RTF and WER table (MODELS=tiny,small)
make tradeoffs                   # refresh the trade-off table below
uv run python -m scripts.transcribe_file tests/data/jfk.flac --model tiny --hebrew-model "" --format srt
```

`make help` lists every target. Commits follow Conventional Commits; run `make lint test` before each.

## Testing strategy

- Unit and integration tests run on `FakeEngine`, a temp `DATA_DIR` and a temp SQLite per test, so they never download a model and run in seconds.
- Media fixtures (silence, tone, video without audio, the 3-minute and 2-hour files) are generated with ffmpeg inside the tests; the only binary in the repo is `tests/data/jfk.flac`.
- Tests go through module interfaces (`Intake`, `JobService`, the HTTP routes, `Engine`), and every error code in the API table has an integration test.
- `make e2e` runs the real `tiny` model on `jfk.flac` and a 3-minute file; it runs in CI as its own job.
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

Measured with `make benchmark` on `tests/data/jfk.flac` (11 s of English), Apple M-series CPU, int8, `scripts/benchmark.py` (no server). RTF is processing time divided by audio duration (lower is faster); "incl. load" adds the model load. WER is against the known JFK text.

| Model | Load (s) | RTF (warm) | RTF (incl. load) | WER |
|-------|----------|------------|------------------|-----|
| tiny | 1.0 | 0.16 | 0.25 | 0.0% |

large-v3-turbo int8 measured earlier on the same machine: RTF about 0.96 on jfk including cold start. One 11-second clip is a smoke check, not a benchmark: the tiny RTF ranged from 0.04 to 0.17 over four runs, and is dominated by fixed costs at this length. Run `make benchmark MODELS=tiny,small,large-v3-turbo` for the other rows.

## Trade-offs and assumptions

Every shortcut in the code carries a `# TRADE-OFF:` comment. This table is generated by `make tradeoffs` (`scripts/tradeoffs.py`).

<!-- tradeoffs:begin -->
| File | Trade-off |
|------|-----------|
| `app/api/routes.py:86` | Starlette spools the multipart body to a temp file (TMPDIR=/data/tmp in the image) before this runs, so the rate limit is checked after the body arrives. Production would rate-limit at the proxy and stream uploads straight to object storage. |
| `app/services/rate_limit.py:12` | in-process memory, keyed by the connection's peer IP. Production would keep the window in Redis (shared across replicas) and read the client IP from a trusted proxy header. |
| `Dockerfile:36` | one uvicorn worker on purpose (ADR 0001): the model, queue and rate limiter live in process memory. Production would scale with a shared queue and separate workers. |
| `deploy/hf-space/Dockerfile:29` | demo limits keep the free CPU Space (2 vCPU, 16 GB) responsive: base model, no Hebrew routing, 50 MB / 10 min per upload, one worker. Production would size the model and limits to its hardware. TRADE-OFF: the Space disk is ephemeral (jobs and the model cache vanish on restart); production would attach persistent storage or an external DB and object store. |
| `deploy/hf-space/Dockerfile:31` | the Space disk is ephemeral (jobs and the model cache vanish on restart); production would attach persistent storage or an external DB and object store. |
| `deploy/hf-space/Dockerfile:47` | one uvicorn worker on purpose (ADR 0001): the model, queue and rate limiter live in process memory. Production would scale with a shared queue and separate workers. |
<!-- tradeoffs:end -->

Assumptions: the service sits behind a trusted network or proxy (no auth, [ADR 0010](docs/adr/0010-no-auth.md)); one host runs one container; uploads are a few hundred MB, not a data lake; transcripts are disposable after `RESULT_TTL_HOURS`.

## What I would do next for production

- Authentication and per-user quotas (API keys or OIDC at the proxy).
- Object storage for uploads and results instead of the local volume.
- An external queue (Redis, SQS) and stateless workers, so the API scales apart from transcription.
- GPU autoscaling for workers, with `Dockerfile.gpu` as the base.
- Observability: Prometheus metrics (queue depth, RTF, failures), OpenTelemetry traces, alerts on `/ready`.
- Speaker diarization (for example pyannote) as an optional post-step.
