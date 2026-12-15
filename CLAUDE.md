# CLAUDE.md

Media transcription service: upload an audio or video file, get a timestamped transcript (TXT / SRT / VTT / JSON).
One Python process in one container: FastAPI, a background worker and faster-whisper (open Whisper models from Hugging Face) on CPU.

## Ground rules

- **Decisions are recorded in `docs/adr/`.** Read the ADR before changing anything it covers. To change a decision, write a new ADR that supersedes it.
- **Domain words come from `GLOSSARY.md`.** Name modules, functions, log events and tests with those terms.
- **Every shortcut gets a `TRADE-OFF:` comment** (`#` in Python and the Dockerfile, `//` in the UI) in the form `TRADE-OFF: <the limit>; production would <X> (upgrade when <trigger>)`. `make tradeoffs` builds the README table from them, and CI fails when the table is stale.
- Code, comments, commits, docs and UI are in English. Commits follow Conventional Commits.

## Code style

- **Smallest complete change.** Look for it in this order: already in the repo, the standard library, an installed dependency, then the minimum new code. A new dependency needs a one-line reason in the PR.
- **Finish the change.** Update every caller, test, fixture and doc the change affects, in the same PR.
- **Every function, parameter and setting has a caller.** Dead code goes in the same PR.
- **No speculative abstraction.** A new Protocol, base class or factory needs two real implementations or call sites.
- **Comments say why, in one line.** Each module docstring states its job and its limits.
- **Bug fix:** fix the root cause once in the shared code and add one regression test. Moved code keeps its validation and error handling.
- **Validate once, at the trust boundary** (request params, uploads, settings); inner layers trust their inputs.
- **No swallowed exceptions.** Re-raise, or log with a one-line reason why it is safe. Partial files are deleted on failure.
- **One job per module.**
- **Tests read as behaviour sentences** (`test_cancel_during_pickup_stops_the_job`), use real `tmp_path`, SQLite and `TestClient` over mocks, and go through the module interface. New behaviour and bug fixes start with a failing test.
- Run Python through `uv run`. Every change ends with `uv run ruff check --fix . && uv run ruff format .`; the pre-commit hooks (`uv run pre-commit install`) enforce it.

## Architecture in one screen

Layers, each importing only from layers below it:

```
api  ->  services  ->  storage, engines  ->  domain
```

- `domain/` is pure: no disk, network, model or clock. Unit-test it with nothing.
- `engines/` is the model seam (`base.py` contract). Adapters: `faster_whisper_engine.py`, `fake.py`, and `routing.py` (`RoutingEngine`, ADR 0013), which wraps a general and a Hebrew engine. `build_engine(settings)` in `engines/__init__.py` picks them. Swapping the model touches only this folder.
- `storage/` owns every SQL statement and every path under `DATA_DIR`.
- `services/` has two deep modules: `Intake` (upload -> queued job, ADR 0012) and `JobService` (queued job -> terminal status, ADR 0011). Running jobs are touched only inside `JobService`. `api/` only translates HTTP <-> these two.
- Full picture, request path and invariants: `docs/architecture.md`.

## Invariants

- `uvicorn --workers 1`. The model, queue and rate limiter live in process memory (ADR 0001).
- SQLite is the source of truth for what is waiting; the `asyncio.Queue` only wakes workers (ADR 0003).
- Every status change goes through `JobRepository.transition(id, from, to)` (conditional UPDATE). `status` is written nowhere else.
- Anything slow (model, ffmpeg, SQLite, disk) runs via `asyncio.to_thread`. `/health` answers in < 200 ms during a 2-hour transcription.
- User-supplied filenames are display-only. On disk a file is `{job_id}{ext}`.
- The UI renders model text and filenames with `textContent` only.
- Errors leave the API as `{"error": {"code", "message", "request_id"}}` via an `AppError` subclass in `app/errors.py`. A new code goes there and in the API table in `docs/architecture.md`.

## Commands

The `Makefile` is the source of truth; the common ones:

- `make up` / `make down`: run with Docker Compose on http://localhost:8000
- `make test`: unit + integration with the fake engine and coverage (gate: 80%)
- `make e2e`: real `tiny` model on `tests/data/jfk.flac` (needs Hugging Face access)
- `make browser`: Playwright drives the UI in headless Chromium with `FakeEngine` (first: `uv run playwright install chromium`)
- `make test-long`: the 2-hour stress test (slow)
- `make lint`: ruff check, ruff format --check, mypy --strict
- `make benchmark-wer`: WER / CER / RTF on FLEURS for the README
- `uv run python -m scripts.transcribe_file FILE --model tiny --hebrew-model ""`: the engine without the server

Run `make lint test` before every commit.

## Testing

- Unit and integration tests use `FakeEngine`, a temp `DATA_DIR` and a temp SQLite per test. They never download a model.
- Media fixtures (silence, tone, video without audio, the 3-minute and 2-hour files) are generated with ffmpeg inside fixtures. The only binary in the repo is `tests/data/jfk.flac`.
- Every error code in the API table has an integration test.

## Gotchas

- `large-v3-turbo` in faster-whisper is an alias for the HF repo `mobiuslabsgmbh/faster-whisper-large-v3-turbo`.
- `WORKER_CONCURRENCY > 1` needs `num_workers=WORKER_CONCURRENCY` on `WhisperModel`, with `cpu_threads` split between them, or calls serialize.
- A Python thread cannot be killed: cancel and timeout stop the engine between segments via `should_stop` (ADR 0007).
- First start downloads ~1.6 GB per model; the compose healthcheck uses `start_period: 600s` and `/ready` stays 503 until the models load.
- GPU needs `Dockerfile.gpu` (CUDA 12 + cuDNN 9); the CPU image cannot just be given a GPU.
- faster-whisper 1.2.1 breaks with PyAV >= 17 (`metadata_errors`). The engine therefore passes float32 samples read from the normalized WAV, never a path. Keep it that way.
- Locally ffprobe comes from Homebrew `ffmpeg`; the image installs Debian `ffmpeg`.

## Where things live

- `GLOSSARY.md`: domain terms
- `docs/architecture.md`: layers, request path, job lifecycle, API and error table
- `docs/adr/`: decisions and the reasons behind them (index in `docs/adr/README.md`)
- `docs/agents/domain.md`: how to keep the glossary and ADRs current
