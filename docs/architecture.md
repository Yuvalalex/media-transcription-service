# Architecture

One process in one container (ADR 0001). Words in **bold** are defined in `GLOSSARY.md`.

## Layers

```
app/
  main.py            create_app(settings, engine=None), lifespan: startup recovery, model load, shutdown
  config.py          Settings (env vars), derived values such as the deadline
  errors.py          AppError and one subclass per error code
  api/               HTTP only: middleware.py (request id, body size), routes.py, schemas.py
  services/          intake.py (Intake, ADR 0012), jobs.py (JobService + private workers, ADR 0011),
                     media.py, rate_limit.py
  storage/           db.py, repository.py (all SQL), files.py (all paths under DATA_DIR)
  engines/           base.py (Engine contract), faster_whisper_engine.py, fake.py
  domain/            pure: models, state machine, formats.py, languages.py
  static/            index.html, app.js, styles.css
scripts/             transcribe_file.py (engine without the server), benchmark.py
```

Imports point down only: `api -> services -> storage, engines -> domain`. `domain` imports nothing from the project.

## Seams

| Seam | Interface | Adapters | Why it is real |
|------|-----------|----------|----------------|
| Engine | `load()`, `transcribe(path, language, on_segment, should_stop, *, hotwords) -> Transcript` | `FasterWhisperEngine`, `FakeEngine` | Tests run without a model; the model is swappable by env var |
| Storage | `JobRepository` methods | SQLite only | One adapter: the seam is for locality of SQL, not substitution. Tests use a temp SQLite file, not a fake |
| Media | `probe(path) -> MediaInfo`, `to_wav16k_mono(src, dst)` | ffmpeg subprocess | Tests use real ffmpeg on generated fixtures |

## Deep modules in `services/`

- **Intake** (`Intake.accept`): uploaded stream -> queued job, or a rejection with nothing left behind. Owns check order and cleanup.
- **JobService**: queued job -> terminal status. Owns the queue, workers, stop events, deadline, progress, restart recovery and TTL cleanup. Nothing outside it touches a running job.

Routes and `main.lifespan` call only these two (plus `formats` for downloads).

## Request path

Intake, inside the upload request (steps 3-7 live in `Intake.accept`), cheapest check first so a bad file never reaches the disk or ffprobe:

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
10. Engine in a thread; `on_segment` updates progress, `should_stop` checks cancellation and the **deadline** (ADR 0007).
11. Store `result_json`, `transition(processing -> completed)`, log `job.completed` with duration, RTF, model, device; delete media file and WAV.

## Job lifecycle

```
queued -----> processing -----> completed
  |               |-----------> failed      (engine error, timeout, interrupted)
  |               '-----------> cancelled   (at next segment boundary)
  '---------------------------> cancelled   (immediately)
```

Terminal statuses never change. Every transition is a conditional UPDATE (ADR 0003).

## API

All under `/api/v1` except `/health` and `/ready`. OpenAPI at `/docs`. Errors: `{"error": {"code", "message", "request_id"}}`.

| Method | Path | Success | Errors |
|--------|------|---------|--------|
| POST | `/transcriptions` (multipart: `file`, optional `language`, optional `hotwords`, max 500 chars) | 202 + job + `Location` (job is already `completed` on a content cache hit, ADR 0016) | 400, 413, 415, 422, 429, 503 |
| GET | `/transcriptions/{id}?segments_from=N` | 200 + job (+ transcript when done); `segments_from` (int >= 0, default 0) trims `partial_segments` to `[N:]` while processing | 400, 404 |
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
