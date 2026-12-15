# 0007. Cancellation and deadline stop between segments

Status: Accepted (2026-12-15)

## Context
The engine runs in a thread via `asyncio.to_thread`. Python cannot safely kill a thread.

## Decision
- Each processing job has a `threading.Event`. The engine calls `should_stop()` after every segment; it returns true on cancellation or past the deadline (`duration × 3 + 300 s`).
- `on_segment` updates progress (`segment.end / duration`), written at most once per second.
- On SIGTERM: stop accepting jobs, set every stop event, wait up to 10 s (`stop_grace_period: 15s` in compose).

## Consequences
A stop takes effect at the next segment boundary (typically seconds), not instantly. Marked `TRADE-OFF`; production would run the engine in a killable subprocess.
