# 0005. Upload limits are enforced while bytes arrive

Status: Accepted (2026-12-15)

## Context
`Content-Length` can be omitted (chunked transfer), so checking it alone lets a huge file reach the disk.

## Decision
- `BodySizeLimitMiddleware` (ASGI) returns 413 at once if `Content-Length` exceeds `MAX_UPLOAD_MB + 1 MB`, and otherwise counts bytes as they arrive and stops at the limit.
- Saving the media file re-checks the size in 1 MB chunks and deletes a partial file.
- Audio longer than `MAX_DURATION_SEC` (default 7200) is 413 `media_too_long`: a size problem, not a type problem.

## Consequences
In production the same limit also belongs on the reverse proxy (nginx `client_max_body_size`).
