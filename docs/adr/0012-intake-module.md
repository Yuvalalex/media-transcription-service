# 0012. Intake is its own module

Status: Accepted (2026-12-15)

## Context
The plan orders upload checks cheapest-first (rate limit, extension/language, capacity, save, probe) and deletes the file on any failure, but no single module owns that order or the cleanup. Left in `routes.py` it mixes HTTP parsing with domain rules and can only be tested over HTTP.

## Decision
`services/intake.py`. Single responsibility: turn an uploaded stream into a queued job, or reject it with nothing left behind.

```python
class Intake:
    def __init__(self, jobs: JobService, files: FileStore, media: Media,
                 limiter: RateLimiter, settings: Settings) -> None: ...

    async def accept(self, stream: AsyncIterator[bytes], filename: str,
                     language: str | None, client_ip: str) -> Job
    # raises RateLimited, InvalidRequest, UnsupportedMedia, QueueFull, ModelUnavailable,
    #        FileTooLarge, MediaUnreadable, MediaTooLong
```

Order inside `accept`: rate limit -> extension and language -> `jobs.ensure_capacity()` -> save in 1 MB chunks with byte count -> probe -> `jobs.submit()`. Any exception after the save deletes the file.

Stays out: the streaming byte limit before the app sees the body (`BodySizeLimitMiddleware`, ADR 0005, it must run before multipart parsing), multipart parsing and the 202 response (`routes.py`), everything after `queued` (ADR 0011).

## Consequences
- `create_transcription` in `routes.py` shrinks to: parse form, `await intake.accept(...)`, return 202 + `Location`.
- Tests: `tests/integration/test_intake.py` calls `accept` directly with generated media for every rejection path and asserts no file is left in `DATA_DIR`. `test_api_upload.py` keeps one test per HTTP status to check the error mapping, not the rules.
