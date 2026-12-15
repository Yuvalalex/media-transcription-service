# Operating the service

For an operator or an agent debugging a running container. Words in **bold** are in [GLOSSARY.md](../../GLOSSARY.md).

## Health versus ready

| Endpoint | Answers | Use it for |
|----------|---------|------------|
| `GET /health` | 200 while the process lives; stays fast during a 2-hour transcription | Liveness: the process is up; restart it if this fails. Not used by the healthchecks |
| `GET /ready` | 200 when the model is loaded and free disk >= `MIN_FREE_DISK_MB`; else 503 `{status: not_ready, reason}` | Readiness: send traffic only on 200. The Dockerfile and compose healthchecks probe it, so the container is `starting` (up to `start_period: 600s`, covering the first-start model download) until the model loads, then `healthy` |

`reason` is `model_loading` (first start downloads about 1.6 GB, see ADR 0009, so wait), `model_failed` (read the `model.load_failed` log line; uploads get 503 `model_unavailable`) or `low_disk` (free space or lower `RESULT_TTL_HOURS`). `GET /api/v1/config` shows the model state, device and limits.

## Logs

One JSON line per event on stdout (`LOG_JSON=false` for human-readable). Every line inside a request carries `request_id`, the same value as the `X-Request-ID` response header and `error.request_id`; take it from a failing response and grep for it.

```bash
docker compose logs api | grep '"request_id": "<id>"'
```

Events to know: `service.started`, `model.loaded`, `model.ready`, `model.load_failed`, `job.queued`, `job.cache_hit`, `job.completed` (duration, RTF, model, device), `job.failed`, `job.cancel_requested`, `job.cancelled`, `job.deleted`, `jobs.recovered` (jobs found `processing` after a crash), `jobs.expired_deleted`, `media.probe_failed`, `media.convert_failed`, `http.unhandled_error`, `service.stopped`. Containers log to stdout only.

## Data directory

Everything lives under `DATA_DIR` (`/data`, the `data` volume):

```text
/data
  jobs.db        SQLite: jobs, status, transcript JSON (the source of truth, ADR 0003)
  uploads/       {job_id}{ext} while the job is queued or processing; deleted when it ends
  work/          normalized WAV per running job; deleted when it ends
```

Starlette spools large multipart bodies to a temp file before the route runs. The image sets `TMPDIR=/data/tmp` and `FileStore` creates that directory, so spooled uploads sit on the data volume and count against its free space (see the trade-off table in the README).

User filenames are stored in the database for display only, never on disk. Model weights are in the separate `hf-cache` volume (`HF_HOME`), so rebuilding the image does not download them again. To reset: `docker compose down -v` deletes both volumes.

## TTL cleanup

A background loop in `JobService` deletes jobs whose `finished_at` is older than `RESULT_TTL_HOURS` (default 24), with their transcript, and logs `jobs.expired_deleted`. Expired ids answer 404. A user can delete earlier with `DELETE /api/v1/transcriptions/{id}`. On restart, jobs left `processing` become `failed` with `interrupted` (`jobs.recovered`) and `queued` jobs are re-enqueued from SQLite.

## Scaling limits

- One process, one container, `uvicorn --workers 1` (ADR 0001). The model, the in-memory queue wake-up and the rate limiter are per process, so a second worker or replica would load the model twice and split the rate limit and the queue.
- Throughput is `WORKER_CONCURRENCY` jobs at a time (CPU: usually 1, since one job already uses all cores). Extra uploads wait in `queued` up to `MAX_QUEUE_SIZE`, then get 503 `queue_full` with `Retry-After: 60`.
- Capacity rule of thumb: RTF 1.0 means an hour of audio takes an hour of one worker. Check the real RTF in `job.completed` lines and `make benchmark`.
- Memory: `large-v3-turbo` int8 plus the Hebrew model are about 2-3 GB resident. Disk: a 500 MB upload plus its WAV (about 115 MB per hour of audio) while it runs.
- To scale beyond this you need a shared queue and storage and stateless workers; see "What I would do next" in the README.
