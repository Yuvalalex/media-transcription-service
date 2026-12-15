# Architecture

One process in one container (ADR 0001). Words in **bold** are defined in `GLOSSARY.md`. New to the field? Start with [the from-zero guide](guides/start-here.md).

**In short.** A user uploads a file. The service checks it at once and either rejects it or stores it as a job in a SQLite table. A background worker takes jobs one at a time, converts the audio to a standard format with ffmpeg, and lets a speech model turn it into timed text. The user polls the job to see progress, then downloads the transcript. The code is split into five layers, and each layer may only call the ones below it. That keeps the HTTP code, the business rules, the database and the model independent of one another.

## Layers

```
app/
  main.py            create_app(settings, engine=None), lifespan: startup recovery, model load, shutdown
  config.py          Settings (env vars), derived values such as the deadline
  errors.py          AppError and one subclass per error code
  logging.py         structured logging setup (JSON lines, request id)
  api/               HTTP only: middleware.py (request id, body size), routes.py, schemas.py
  services/          intake.py (Intake, ADR 0012), jobs.py (JobService + private workers, ADR 0011),
                     media.py (ffprobe and ffmpeg), rate_limit.py, clock.py (time as a dependency, for tests)
  storage/           db.py, repository.py (all SQL), files.py (all paths under DATA_DIR)
  engines/           base.py (Engine contract), faster_whisper_engine.py, fake.py,
                     routing.py (RoutingEngine: Hebrew model or general model, ADR 0013),
                     pool.py (WindowPoolEngine + Breaker, ADR 0020), windows.py (window planning)
  domain/            pure: models.py (job status, transcript), formats.py (TXT, SRT, VTT, JSON),
                     languages.py, quality.py (segment flags, ADR 0014)
  static/            index.html, app.js, styles.css
scripts/             transcribe_file.py (engine without the server), benchmark.py,
                     wer_metrics.py, tradeoffs.py
```

Imports point down only: `api -> services -> storage, engines -> domain`. `domain` imports nothing from the project.

```mermaid
flowchart TB
    API["api: speaks HTTP<br/>(routes, request id, error shape)"]
    SVC["services: the logic<br/>(Intake, JobService, ffmpeg, rate limit)"]
    STO["storage: SQLite and files<br/>(all SQL, all paths under DATA_DIR)"]
    ENG["engines: speech to text<br/>(real model, fake, language router)"]
    DOM["domain: pure rules and data shapes<br/>(status, transcript, formats, flags)"]
    API --> SVC
    SVC --> STO
    SVC --> ENG
    STO --> DOM
    ENG --> DOM
```

## Words used on this page

| Word | Plain meaning |
|------|---------------|
| Seam | A place where one part can be swapped for another without touching the rest (the real model for a fake one in tests) |
| Adapter | One concrete implementation that plugs into a seam |
| Deep module | A module with a small interface that hides a lot of work behind it (`Intake`, `JobService`) |
| Admission | The check that the queue still has room before an upload is accepted |
| Conditional UPDATE | A database change that only happens if the row is still in the expected state ("set processing where status is queued"), so two racing actions cannot both win |
| Multipart | The standard way a browser sends a file in an HTTP request |
| Spool | The web framework writes a large incoming upload to a temp file before the code sees it |
| TTL (time to live) | How long a finished job is kept before automatic deletion (`RESULT_TTL_HOURS`) |
| Lifespan | The code that runs when the service starts and stops |

More background terms: [the jargon table in Start here](guides/start-here.md#5-jargon-table).

## Seams

| Seam | Interface | Adapters | Why it is real |
|------|-----------|----------|----------------|
| Engine | `load()`, `transcribe(path, language, on_segment, should_stop, *, hotwords) -> Transcript` | `FasterWhisperEngine`, `FakeEngine`, `RoutingEngine` (wraps a general and a Hebrew engine, ADR 0013), `WindowPoolEngine` (wraps a fast and an optional strong `WindowModel`, ADR 0020) | Tests run without a model; the model is swappable by env var |
| WindowModel | `read_audio`, `find_speech`, `transcribe_window(samples, offset, language, hotwords)` | `FasterWhisperEngine`, `FakeEngine` | The pool drives any model one window at a time; tests make windows slow, unsure or failing |
| Storage | `JobRepository` methods | SQLite only | One adapter: the seam is for locality of SQL, not substitution. Tests use a temp SQLite file, not a fake |
| Media | `probe(path) -> MediaInfo`, `to_wav16k_mono(src, dst)` | ffmpeg subprocess | Tests use real ffmpeg on generated fixtures |

## Deep modules in `services/`

- **Intake** (`Intake.accept`): uploaded stream -> queued job, or a rejection with nothing left behind. Owns check order and cleanup.
- **JobService**: queued job -> terminal status. Owns the queue, workers, stop events, deadline, progress, restart recovery and TTL cleanup. Nothing outside it touches a running job.

Routes and `main.lifespan` call only these two (plus `formats` for downloads).

## Request path

The picture first: the upload request returns as soon as the job is queued. The slow work (conversion and transcription) happens afterwards in a worker. The client then watches the job over server-sent events (ADR 0019); polling the GET is the fallback.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant I as Intake
    participant J as JobService
    participant D as SQLite
    participant W as Worker
    participant F as ffmpeg
    participant E as Engine
    C->>A: POST /transcriptions (file)
    A->>I: accept(stream, filename, language, ip)
    I->>I: limits, rate limit, save file, probe
    I->>J: submit(media)
    J->>D: insert job as queued
    J-->>W: wake with the job id
    A-->>C: 202 + Location
    W->>D: transition queued to processing
    W->>F: convert to 16 kHz mono WAV
    F-->>W: normalized audio
    W->>E: transcribe(audio, should_stop)
    loop each segment
        E-->>W: on_segment (progress)
        W->>D: save progress and segments (at most once a second)
        W-->>A: wake watchers (segment held in memory)
        A-->>C: SSE event with the new segment
    end
    W->>D: transition processing to completed
    A-->>C: SSE event with the transcript, stream ends
    C->>A: GET /transcriptions/id (fallback, or later visits)
    A->>D: read job
    A-->>C: status, partial segments or transcript
```

Detail, step by step. Intake, inside the upload request (steps 3-7 live in `Intake.accept`), cheapest check first so a bad file never reaches the disk or ffprobe:

1. Request id (`X-Request-ID`, in every log line via contextvars).
2. Body size limit, during receipt (ADR 0005). 413 `file_too_large`.
3. Rate limit, 10/min per peer IP. 429 + `Retry-After`.
4. Extension allow-list and language code. 415 / 400.
5. Admission: model failed -> 503 `model_unavailable`; `queued` count >= `MAX_QUEUE_SIZE` -> 503 `queue_full`. `JobService.submit` runs the same check again just before insert.
6. Save media file as `incoming-<uuid>{ext}` in 1 MB chunks, hashing it (sha256) as it arrives.
7. Probe: no audio 415, undecodable 422, too long 413 `media_too_long`. Any failure deletes the file. `JobService.submit` then renames the file to `{job_id}{ext}`, inserts the job `queued`, enqueues the id, returns 202 + `Location`. On a content cache hit (ADR 0016) it deletes the file and inserts the job `completed` instead; nothing is enqueued.

Background, per job, all inside `JobService`:

8. Worker takes an id, `transition(queued -> processing)`; if that fails (cancelled meanwhile) it skips.
9. ffmpeg -> **normalized audio**.
10. Engine in a thread; `on_segment` updates progress, `should_stop` checks cancellation and the **deadline** (ADR 0007). Inside the engine (ADR 0020): `RoutingEngine` picks the route, `WindowPoolEngine` reads the WAV once, finds speech, cuts **windows**, decodes up to `WINDOW_WORKERS` at once (window 0 first), escalates unsure windows to the strong model unless the **breaker** is open, and emits segments in window order with contiguous ids.
11. Store `result_json` (with `metrics`: windows, escalated, breaker state, segments per model, first-segment time), `transition(processing -> completed)`, log `job.completed` with duration, RTF, first-segment time, escalated windows, model, device; delete media file and WAV.

## Job lifecycle

A job is always in exactly one status, and it only moves along the arrows below.

```mermaid
stateDiagram-v2
    [*] --> queued: upload accepted
    queued --> processing: a worker picks it up
    queued --> cancelled: cancel (immediately)
    processing --> completed: transcript stored
    processing --> failed: engine error, timeout or interrupted
    processing --> cancelled: cancel (at the next segment boundary)
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

A job inserted by a content cache hit (ADR 0016) is born `completed` and never passes through `queued` or `processing`.

Terminal statuses never change. Every transition is a conditional UPDATE (ADR 0003).

## API

All under `/api/v1` except `/health` and `/ready`. OpenAPI at `/docs`. Errors: `{"error": {"code", "message", "request_id"}}`.

| Method | Path | Success | Errors |
|--------|------|---------|--------|
| POST | `/transcriptions` (multipart: `file`, optional `language`, optional `hotwords`, max 500 chars) | 202 + job + `Location` (job is already `completed` on a content cache hit, ADR 0016) | 400, 413, 415, 422, 429, 503 |
| GET | `/transcriptions/{id}?segments_from=N` | 200 + job (+ transcript when done); `segments_from` (int >= 0, default 0) trims `partial_segments` to `[N:]` while processing | 400, 404 |
| GET | `/transcriptions/{id}/events?segments_from=N` | 200 `text/event-stream`: one `data:` event per change, each the same JSON as the GET with only segments not sent yet; ends after a terminal status; `: keep-alive` every 15 s (ADR 0019) | 400, 404 |
| GET | `/transcriptions/{id}/download?format=txt\|srt\|vtt\|json` | 200 + file, `filename*=UTF-8''...` | 400, 404, 409 |
| POST | `/transcriptions/{id}/cancel` | 200 + job | 404, 409 |
| DELETE | `/transcriptions/{id}` | 204 | 404 |
| GET | `/config` | 200 `limits` (`max_upload_mb`, `max_duration_sec`, `max_queue_size`, `rate_limit_per_minute`, `result_ttl_hours`), `extensions`, `languages`, `default_language`, `export_formats`, `models` (`general`, `hebrew`, `hebrew_routing`, `state`, `device`, `compute_type`), `rtl_languages` (sorted codes written right to left), `low_confidence_word_probability` (words below it are flagged; same value as `domain/quality.py`) | - |
| GET | `/health` | 200 while the process lives | - |
| GET | `/ready` | 200 when model loaded and >= 1 GB free | 503 `{status: not_ready, reason}`, reason one of `model_loading`, `model_failed`, `low_disk`; while `model_loading` also `downloaded_mb` (hub cache size at the last 10 s heartbeat, 0 before the first) |

| HTTP | `error.code` | When |
|------|--------------|------|
| 400 | `invalid_request` | missing file, unknown language or format |
| 404 | `not_found` | unknown, deleted or expired id |
| 405 | `invalid_request` | method not allowed on a known path |
| 409 | `not_ready` | download before completion |
| 409 | `conflict` | cancel of a terminal job |
| 413 | `file_too_large` | over `MAX_UPLOAD_MB` |
| 413 | `media_too_long` | over `MAX_DURATION_SEC` |
| 415 | `unsupported_media` | extension not allowed, or no audio stream |
| 422 | `media_unreadable` | ffprobe/ffmpeg cannot decode |
| 429 | `rate_limited` | over 10 uploads/min per IP |
| 503 | `queue_full` | admission refused |
| 503 | `model_unavailable` | model failed to load |
| 500 | `internal_error` | anything else; details only in the log. Produced by `RequestIdMiddleware` for an unhandled exception, so the envelope and `X-Request-ID` header are always present |

A job that fails in the background carries `media_unreadable`, `timeout`, `interrupted`, `model_unavailable` (model failed to load while the job was queued) or `internal_error` in its own `error` field.

Job object (`JobOut`, in 202, GET and cancel responses):

| Field | Meaning |
|-------|---------|
| `queue_position` | 1-based place among `queued` jobs; `null` otherwise |
| `partial_segments` | segments so far, from index `segments_from` (default 0); present only while `processing`, else `null` |
| `cached_from` | id of the completed job whose transcript was reused (content cache, ADR 0016); else `null` |
| `rtf` | `processing_sec / duration_sec`; `null` when unknown or `cached_from` is set |
| `hotwords` | the normalized names and terms sent at upload, or `null` |
| `links` | `self`, `cancel`, `download` (`txt`, `srt`, `vtt`, `json` -> URL) |

Every response carries `X-Request-ID`; the same id is in `error.request_id` and in every log line.

## Configuration

`.env.example` lists every variable with its default; `config.py` is the source of truth.
