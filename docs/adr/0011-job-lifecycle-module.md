# 0011. JobService owns the whole job lifecycle

Status: Accepted (2026-12-15). Changes the module table in the implementation plan.

## Context
In the plan, what happens to a job after intake is spread over four files: `JobService.cancel` (jobs.py), the `active_jobs` stop-event dict (worker.py), the deadline formula (config.py) and restart recovery (main.py lifespan). Cancelling a processing job needs `JobService` to reach into `WorkerPool.active_jobs`, a dependency neither interface shows (back-door leakage). The cancel/pickup race is exactly where bugs would hide, and it could only be tested by reaching past interfaces.

## Decision
`services/jobs.py` holds one deep module, `JobService`. Single responsibility: move each job from `queued` to a terminal status.

```python
class JobService:
    def __init__(self, repo: JobRepository, engine: Engine, media: Media,
                 files: FileStore, settings: Settings, clock: Clock = system_clock) -> None: ...

    async def start(self) -> None          # recover (processing -> failed/interrupted, re-enqueue queued),
                                           # load model in a thread, start workers and hourly cleanup
    async def stop(self, grace: float) -> None  # refuse new jobs, set every stop event, wait up to grace
    def ensure_capacity(self) -> None      # raises ModelUnavailable / QueueFull; cheap pre-check for intake
    async def submit(self, media: StoredMedia, language: str | None) -> Job   # re-checks capacity, inserts queued, enqueues
    async def get(self, job_id: str) -> Job                # NotFound
    async def cancel(self, job_id: str) -> Job             # NotFound, Conflict
    async def delete(self, job_id: str) -> None            # NotFound; cancels first if running
    @property
    def ready(self) -> ReadyState                          # for /ready
```

Hidden inside: the `asyncio.Queue`, the worker tasks (the plan's `WorkerPool` becomes a private `_Worker` in the same file), the stop-event registry, the deadline (`duration × 3 + 300 s`, moved out of config.py), progress throttling, ffmpeg normalisation, result storage, file deletion, TTL cleanup, restart recovery.

Stays out: HTTP, upload checks and saving (ADR 0012), SQL (`JobRepository`), subprocess details (`Media`), model details (`Engine`), export formats (`domain/formats.py`).

## Consequences
- `main.lifespan` becomes `await jobs.start()` / `await jobs.stop(10)`.
- Routes call only `JobService` and `Intake`.
- Tests: `tests/integration/test_jobs.py` drives `JobService` with `FakeEngine` (configurable segment delay and failure), a temp SQLite, a temp dir and a fake clock. It covers cancel while queued, cancel during processing, cancel racing pickup, deadline, engine error, restart recovery, capacity, cleanup. These replace the plan's `test_worker.py`, `test_restart.py` and `test_cleanup.py`; `test_state_machine.py` and `test_repository.py` stay.
- The fake clock is the one new dependency; it is how deadline and TTL tests run in milliseconds.

## Amendment (code is the source of truth)
- `ensure_capacity` is `async def` (it reads the queued count from SQLite via `asyncio.to_thread`); `Intake` awaits it.
- `submit` takes a `NewJob` (media path, filename, size, duration, sha256, language, hotwords), not `StoredMedia`, and also serves the content cache (ADR 0016).
- Added: `queue_position`, `cleanup_expired`, `model_state`, `wait_until_loaded`.
