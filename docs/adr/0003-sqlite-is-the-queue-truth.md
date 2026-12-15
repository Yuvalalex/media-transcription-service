# 0003. SQLite is the source of truth for queued jobs

Status: Accepted (2026-12-15)

## Context
Jobs must survive a restart, and admission must hold after one. A bounded `asyncio.Queue` can fill during startup re-enqueue and then block.

## Decision
- One `jobs` table in SQLite under `DATA_DIR`, WAL mode, `busy_timeout=5000`, one short-lived connection per operation (safe across threads).
- The `asyncio.Queue` is unbounded and holds only job ids; it wakes workers.
- Admission counts `queued` rows in SQLite against `MAX_QUEUE_SIZE` (503 `queue_full` with `Retry-After: 60`).
- On startup: `processing` jobs fail with `interrupted`; `queued` jobs are re-enqueued in creation order.
- Every status change is `UPDATE ... WHERE id=? AND status=?` through `JobRepository.transition`.

## Consequences
- Races between cancel and worker pickup resolve in the database: exactly one wins.
- `result_json` lives in the same row because it is always read whole.
- Moving to Postgres touches only `storage/`.
