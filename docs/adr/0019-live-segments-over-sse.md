# 0019. Live segments over server-sent events; dynamic loudness normalisation

Status: Accepted (2026-12-15)

Supersedes decision 2 of [0017](0017-live-transcript-ui.md) (polling) only. Decisions 1 and 3-6 of 0017 stand.

## Context
The UI polled `GET /transcriptions/{id}?segments_from=N` every second. `_ProgressTracker` writes the partial transcript to SQLite at most once a second (more rarely on long jobs), so a viewer saw segments up to a second late and a long job cost one request per second per viewer.

## Decision
1. **Push from memory.** `GET /api/v1/transcriptions/{id}/events?segments_from=N` is a `text/event-stream`. Each event is `data: <the same JSON as the GET>`. `JobService.watch(job_id)` yields a `Job` snapshot whenever status, progress, segment count, error or queue position changes, and ends after a terminal one. While `processing`, its partial segments come from the running `_ProgressTracker` (`JobService._trackers`), not from the throttled SQLite copy.
2. **Wake-up.** Each `watch` owns an `asyncio.Event` in `JobService._watchers`. The engine thread sets it with `loop.call_soon_threadsafe` on every segment; pickup, terminal status, cancel-while-queued and delete set it too. A watcher also wakes every `WATCH_TICK_SEC` (1 s) to refresh queue position. It subscribes before the first read, so no segment is missed.
3. **Cursor.** The route keeps a cursor starting at `segments_from` and passes it to `JobOut.from_job`, so each event carries only segments not sent yet. A comment line `: keep-alive` goes out after 15 s without events.
4. **Polling stays as the fallback.** `GET` with `segments_from` is unchanged. The UI opens an `EventSource` while a job is `queued` or `processing`; if the stream errors before a terminal status it closes it and polls that job instead.
5. **Dynamic loudness normalisation.** `Media.to_wav16k_mono` adds `-af aresample=16000,aformat=channel_layouts=mono,dynaudnorm=f=500:g=31`. Measured on a 12-minute file in the dev container: plain conversion 3.2 s, `loudnorm` 19-35 s, `dynaudnorm` 2.8 s. `loudnorm` costs too much wall time for the gain. `dynaudnorm` smooths its gain over about 15 s, so clips shorter than that are barely lifted.
6. **Cache key.** `AUDIO_PIPELINE` (in `app/services/media.py`) is part of `content_key`. Change it whenever the conversion changes what the engine hears, so older transcripts are not reused (ADR 0016).

## Consequences
- One open connection per viewer, served in this process only (ADR 0001). The `TRADE-OFF` on the route names the broker production would use.
- An open stream would hold uvicorn's graceful shutdown until the client leaves, so the lifespan shutdown (which stops running jobs) never ran before `docker stop` killed the process. Both images pass `--timeout-graceful-shutdown 3`: 3 s for streams plus the 10 s job grace fits in compose's 15 s `stop_grace_period`.
- Existing completed jobs keep their transcripts; new uploads of the same bytes are transcribed again once, under the new key.

## Amendment (2026-12-15): decision 5 withdrawn, no levelling
Measured on the M1 with ivrit-ai turbo, beam 5, after the merge:
- FLEURS he_il, 10 clips: WER 14.7% with and without `dynaudnorm`. CER went from 3.7% to 3.9%, and the text changed in 3 clips (1 better, 1 worse, 1 wrong both ways).
- The first 180 s of a real WhatsApp voice note (-19 LUFS, LRA 8.5 LU): 49 of 183 words changed. There is no reference transcript, but by reading, about 4 changes made it worse and 2 made it better.

Whisper normalises the log-mel spectrogram itself, so overall gain barely matters to it, and dynamic gain changes the spectrum it was trained on. `to_wav16k_mono` therefore converts only (16 kHz, mono, 16-bit) again. `AUDIO_PIPELINE` becomes `16k-mono-v2`, so transcripts made with `dynaudnorm` are not reused from the cache. Decision 6 (the pipeline id in the cache key) stands.
