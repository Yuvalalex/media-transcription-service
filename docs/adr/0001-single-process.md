# 0001. One process, one container

Status: Accepted (2026-12-15)

## Context
The service needs an HTTP API, a job queue, background workers and a loaded Whisper model. The reviewer runs it with one `docker compose up`.

## Decision
One Python process: FastAPI on a single uvicorn worker (`--workers 1`), with workers as asyncio tasks in the same event loop and the model loaded once in memory. No Redis, Celery, Kubernetes or separate worker container.

## Consequences
- Model, queue and rate limiter are process memory. A second uvicorn worker would load the model twice and split the queue and the rate limiter, so `--workers 1` is explicit and marked `TRADE-OFF`.
- Scaling out means moving the queue to Redis/SQS and the workers to their own containers; the `services` layer keeps that a contained change. Documented in the README under "What changes at scale".
