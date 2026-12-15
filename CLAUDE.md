# CLAUDE.md

Media transcription service: upload an audio/video file, get a timestamped transcript (TXT / SRT / VTT).
Take-home assignment. One Python process in one container: FastAPI + background workers + faster-whisper (Hugging Face Whisper model) on CPU.

## Ground rules

- **Plan first.** No implementation code lands until Yuval approves the plan for that stage. The approved plan is the source of truth for scope: https://claude.ai/artifact/Ak9D73cpMKRMVBLpYudJT6 . Where an ADR is newer than the plan (0011, 0012 replace its `WorkerPool` / restart-in-lifespan layout), the ADR wins.
- **Decisions are recorded in `docs/adr/`.** Read the ADR before changing anything it covers; change an ADR (new ADR that supersedes it) rather than silently diverging.
- **Domain words come from `GLOSSARY.md`.** Name modules, functions, log events and tests with those terms.
- **Every shortcut gets a `# TRADE-OFF:` comment** saying what production would do instead. The README's trade-off table is built from `grep -rn TRADE-OFF app/`.
- Talk to Yuval in Hebrew. Code, comments, commits, README and UI are in English.

## Architecture in one screen

Layers, each importing only from layers below it:

```
api  ->  services  ->  storage, engines  ->  domain
```

- `domain/` is pure: no disk, network, model or clock. Unit-test it with nothing.
- `engines/` is the model seam (`base.py` contract; `faster_whisper_engine.py` and `fake.py` are its two adapters). Swapping the model touches only this folder.
- `storage/` owns every SQL statement and every path under `DATA_DIR`.
- `services/` has two deep modules: `Intake` (upload -> queued job, ADR 0012) and `JobService` (queued job -> terminal status, ADR 0011). Running jobs are touched only inside `JobService`. `api/` only translates HTTP <-> these two.
- Full picture, request path and invariants: `docs/architecture.md`.

## Invariants you must keep

- `uvicorn --workers 1`. The model, queue and rate limiter live in process memory (ADR 0001).
- SQLite is the source of truth for what is waiting; the `asyncio.Queue` only wakes workers (ADR 0003).
- Every status change goes through `JobRepository.transition(id, from, to)` (conditional UPDATE). Never write `status` any other way.
- Anything slow (model, ffmpeg, SQLite, disk) runs via `asyncio.to_thread`. `/health` must answer in < 200 ms during a 2-hour transcription.
- User-supplied filenames are display-only. On disk a file is `{job_id}{ext}`.
- UI renders model text and filenames with `textContent` only.
- Errors leave the API as `{"error": {"code", "message", "request_id"}}` via an `AppError` subclass in `app/errors.py`. Add a new code there and in the API table in `docs/architecture.md`, never ad hoc.

## Commands

The `Makefile` is the source of truth; the common ones:

- `make up` / `make down`: run with Docker Compose on http://localhost:8000
- `make test`: unit + integration with the fake engine and coverage (gate: 80%)
- `make e2e`: real `tiny` model on `tests/data/jfk.flac` (needs Hugging Face access)
- `make test-long`: the 2-hour stress test (slow)
- `make lint`: ruff check, ruff format --check, mypy --strict
- `make benchmark`: RTF / WER table for the README

Run `make lint test` before every commit. Commits follow Conventional Commits.

## Testing

- Unit and integration tests use `FakeEngine`, a temp `DATA_DIR` and a temp SQLite per test. They never download a model.
- Media fixtures (silence, tone, video without audio, the 3-minute and 2-hour files) are generated with ffmpeg inside fixtures. The only binary in the repo is `tests/data/jfk.flac`.
- Test through the module interface (`Intake`, `JobService`, the HTTP routes, `Engine`), not through private helpers.
- Every error code in the API table has an integration test.

## Gotchas

- `large-v3-turbo` in faster-whisper is an alias for the HF repo `mobiuslabsgmbh/faster-whisper-large-v3-turbo`.
- `WORKER_CONCURRENCY > 1` needs `num_workers=WORKER_CONCURRENCY` on `WhisperModel`, with `cpu_threads` split between them, or calls serialize.
- A Python thread cannot be killed: cancel and timeout stop the engine between segments via `should_stop` (ADR 0007).
- First start downloads ~1.6 GB; the compose healthcheck uses `start_period: 600s` and `/ready` stays 503 until the model loads.
- GPU needs `Dockerfile.gpu` (CUDA 12 + cuDNN 9); the CPU image cannot just be given a GPU.
- This cloud environment cannot reach huggingface.co. Real-model checks run in GitHub Actions e2e or on Yuval's Mac.

## Where things live

- `GLOSSARY.md`: domain terms
- `docs/architecture.md`: layers, request path, job lifecycle, API and error table
- `docs/adr/`: decisions and the reasons behind them (index in `docs/adr/README.md`)
- `docs/agents/domain.md`: how to keep the glossary and ADRs current
