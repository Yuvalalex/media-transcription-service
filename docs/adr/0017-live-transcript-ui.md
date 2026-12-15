# 0017. Live transcript UI: segments as they arrive, word-level playback, direction from language

Status: Accepted (2026-12-15)

Extends [0008](0008-plain-html-ui.md): still three static files, no framework, no build step.

## Context
The engine already returns word timings and probabilities, and `JobService` already stores `partial_segments` while a job runs. The UI showed them as one grey paragraph, highlighted only whole segments, and set `dir="auto"` per line.

> Amendment (2026-12-15): decision 2's "polling stays" is superseded by [0019](0019-live-segments-over-sse.md). The UI now streams over server-sent events and polls only as a fallback; `segments_from` on the GET is unchanged.

## Decision
1. **Live segments.** While a job is `processing` the UI renders `partial_segments` as the same clickable segment list the finished transcript uses, and appends new ones as they arrive. The player is ready as soon as the upload is accepted (the file is local).
2. **Incremental poll.** `GET /api/v1/transcriptions/{id}?segments_from=N` returns only `partial_segments[N:]`, so a 2-hour file does not resend every segment each second. Polling stays; the UI polls every 1 s while processing and every 2 s while queued.
3. **Words, not just segments.** Each word is its own element carrying start and end. Playback marks the current word and the current segment; clicking a word seeks to it.
4. **Low-confidence words.** A word whose probability is below `low_confidence_word_probability` (from `GET /api/v1/config`, the same threshold as `app/domain/quality.py`) is underlined and shows its probability on hover. No number is duplicated in JS.
5. **Direction.** `GET /api/v1/config` lists `rtl_languages`. The transcript list gets `dir` and `lang` from the detected language (or the requested one while processing); each line keeps `dir="auto"` for mixed Hebrew and English. Layout uses logical CSS properties only.
6. **Browser test.** A Playwright test drives the real page against the app with `FakeEngine`, in its own CI job. It is the only test that proves the behaviour above.

## Consequences
- The UI still uses polling. Server-sent events would cut latency and requests, at the cost of a long-lived connection per viewer (see the `TRADE-OFF` on the route).
- `playwright` joins the dev dependencies, and CI downloads Chromium for one job.
- A page reload still loses the player: the server has no media endpoint (ADR 0008).
