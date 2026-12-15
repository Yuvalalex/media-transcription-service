# CLAUDE.md

Media transcription service: upload an audio/video file, get a timestamped transcript (TXT / SRT / VTT).
Take-home assignment. One Python process in one container: FastAPI + background workers + faster-whisper (Hugging Face Whisper model) on CPU.

## Ground rules

- **Plan first.** No implementation code lands until Yuval approves the plan for that stage. The approved plan is the source of truth for scope: https://claude.ai/artifact/Ak9D73cpMKRMVBLpYudJT6 . Where an ADR is newer than the plan (0011, 0012 replace its `WorkerPool` / restart-in-lifespan layout), the ADR wins.
- **Decisions are recorded in `docs/adr/`.** Read the ADR before changing anything it covers; change an ADR (new ADR that supersedes it) rather than silently diverging.
- **Domain words come from `GLOSSARY.md`.** Name modules, functions, log events and tests with those terms.
- **Every shortcut gets a `# TRADE-OFF:` comment** saying what production would do instead. The README's trade-off table is built from `grep -rn TRADE-OFF app/`.
- Talk to Yuval in Hebrew. Code, comments, commits, README and UI are in English.

## Skills (Yuval's standing rule)

Load the skill before the step it covers, and name the skills you used when you report a stage.

| Step | Skill |
|------|-------|
| Any session start | `superpowers:using-superpowers` |
| New behaviour or a bug fix: red test first | `superpowers:test-driven-development` |
| Opening or editing a PR body | `supermatt:pr` (Summary, Evidence, Merge danger) |
| Writing CLAUDE.md, ADRs, `docs/` or anything an agent reads | `supermatt:writing-for-agents` |
| Before calling a stage done | `superpowers:verification-before-completion` |
| Reviewing a stage diff | `superpowers:requesting-code-review` |
| Checking the UI in a browser or a desktop app | built-in browser tools; `anthropic-skills:computer-use` for native apps |
| Packaging a workflow we repeat | `anthropic-skills:skill-creator` |
| Generated visuals (README banner) | `anthropic-skills:algorithmic-art` |

## Model split (Yuval's standing rule)

Cheaper models write the code; Opus orchestrates and is the gate.

- **Sonnet 5.5 subagents** (`Agent`, `model: sonnet`) implement: features, tests, docs, refactors. **Haiku 5.5** (`model: haiku`) takes mechanical work: renames, formatting, lint fixes, boilerplate.
- **Opus** plans the stage, writes each brief (goal, files, ADRs to honour, done = `make lint test` green), and never ships a subagent's diff unread: it reviews the diff against the ADRs and invariants, reruns `make lint test` itself, and sends findings back to the same subagent until it is clean.
- Opus edits code directly only for a fix of a few lines found while reviewing.

## Tool hygiene (Yuval's standing rule; applies to subagents too)

- Change files only with the Edit and Write tools. Shell `sed`, heredocs and `python3 -` scripts are for reading, never for edits.
- Run every Python command through `uv run`. The system `python3` is 3.9 and cannot import this project.
- Every edit ends formatted and fixed: run `uv run ruff check --fix . && uv run ruff format .` before handing back. The pre-commit hooks (`uv run pre-commit install`) enforce it on each commit.
- Start each stage in a fresh session (or `/clear`) with this file and the stage plan as context, so a stage never straddles a context compaction.

## Code style (ponytail, Yuval's standing rule)

Style adopted from github.com/Yuvalalex/ponytail (no code copied). ADRs and the rules above win on conflict; TDD red-first stays stricter than ponytail's "tests only for non-trivial logic".

- **Smallest complete change.** Before writing, look for it in this order: already in the repo, stdlib, an installed dependency, one line, then the minimum new code. A new dependency needs a one-line reason in the PR.
- **Lazy about the solution, never about the change.** Finish every caller, test, fixture and doc the change breaks, in the same PR.
- **Deletion beats addition.** Every function, parameter and setting has a caller; dead code goes in the same PR. No option, config or wrapper "for later".
- **No speculative abstraction.** A new Protocol, base class or factory needs two real implementations or call sites. The `Engine` seam and the `Intake` / `JobService` deep modules are existing structure, not precedent.
- **Comments say why, in one line.** Each module docstring states its job and its limits. Nothing that restates the code.
- **Shortcuts are marked, not hidden:** `# TRADE-OFF: <the limit>; production would <X> (upgrade when <trigger>)`. Mark real limits only; the README ledger greps them.
- **Bug fix:** grep every caller, fix the root cause once in the shared code, and add one regression test. Moved code keeps its validation and error handling.
- **Validate once, at the trust boundary** (request params, uploads, settings); inner layers trust their inputs.
- **No swallowed exceptions.** Re-raise, or log with a one-line why it is safe. Partial files are deleted on failure.
- **One job per module**, about 300 lines at most; split by job, not by line count.
- **Tests read as behaviour sentences** (`test_cancel_during_pickup_stops_the_job`), use real `tmp_path`, SQLite and `TestClient` over mocks, and test through the module interface.
- **Review findings need a concrete failing case** (what, why it breaks, fix, cost of skipping). No case, no finding. A marked `TRADE-OFF` is a decision, not a finding.
- **Report the gaps.** Every stage report ends with what was skipped or not checked and the risk left.

## Architecture in one screen

Layers, each importing only from layers below it:

```
api  ->  services  ->  storage, engines  ->  domain
```

- `domain/` is pure: no disk, network, model or clock. Unit-test it with nothing.
- `engines/` is the model seam (`base.py` contract). Adapters: `faster_whisper_engine.py`, `fake.py`, and `routing.py` (`RoutingEngine`, ADR 0013), which wraps a general and a Hebrew engine, and `cascade.py` (`CascadeEngine`, ADR 0018, only when `DRAFT_MODEL_NAME` is set), which drafts with a small model and refines unsure runs with the general one. `build_engine(settings)` in `engines/__init__.py` picks them. Swapping the model touches only this folder.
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
- `make browser`: Playwright drives the UI in headless Chromium with `FakeEngine` (first: `uv run playwright install chromium`)
- `make test-long`: the 2-hour stress test (slow)
- `make lint`: ruff check, ruff format --check, mypy --strict
- `make benchmark`: RTF / WER table for the README
- `uv run python -m scripts.transcribe_file FILE --model tiny --hebrew-model ""`: the engine without the server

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
- The cloud environment cannot reach huggingface.co; Yuval's Mac can, so real-model checks run there and in GitHub Actions e2e.
- faster-whisper 1.2.1 breaks with PyAV >= 17 (`metadata_errors`). The engine therefore passes float32 samples read from the normalized WAV, never a path. Keep it that way.
- Locally ffprobe comes from Homebrew `ffmpeg`; the image installs Debian `ffmpeg`.

## Where things live

- `GLOSSARY.md`: domain terms
- `docs/architecture.md`: layers, request path, job lifecycle, API and error table
- `docs/adr/`: decisions and the reasons behind them (index in `docs/adr/README.md`)
- `docs/agents/domain.md`: how to keep the glossary and ADRs current
