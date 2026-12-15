# 0016. Content cache: an identical upload reuses a completed transcript

Status: Accepted (2026-12-15). Closes the "own ADR when built" note in [0015](0015-closed-plan-decisions.md). Touches [0011](0011-job-lifecycle-module.md) (`JobService.submit`) and [0012](0012-intake-module.md) (`Intake` computes the hash).

## Context
Re-uploading the same file with the same options costs a full transcription. The result is deterministic enough for a given file, model and decoding settings, so running the engine again adds nothing.

## Decision
- `FileStore.save` computes the `sha256` of the media file while the bytes arrive; `Intake` passes it in `NewJob.sha256`.
- `JobService._content_key` = sha256 of these fields joined with `\x1f`: media `sha256`, `engine.model_names` (comma-joined), requested `language` (`""` when detecting), normalized `hotwords` (`""` when none), `settings.beam_size`, `settings.batch_size`, `settings.auto_context` (ADR 0020). Stored in `jobs.content_key` (indexed with `status`).
- `JobService.submit` looks up `JobRepository.find_completed_by_key(content_key)` (newest `completed` job with that key). On a hit it:
  1. deletes the uploaded media file (no `{job_id}{ext}` is ever created),
  2. calls `JobRepository.insert_completed`: a new job row born `completed` (no **transition**) with the source's **transcript**, `cached_from = <source job id>`, `progress = 1`, `started_at = finished_at = created_at`, `processing_sec = 0`,
  3. logs `job.cache_hit` and returns it. The engine does not run and no id is queued.
- On a miss the job is queued as before and carries its `content_key`, so it can serve later uploads once `completed`.
- `JobOut.cached_from` exposes the source id; `rtf` is `null` for a cache hit.
- The `202` response for a hit already shows `status: completed` with the transcript.

## Consequences
- Identical re-uploads finish instantly and do not use a **Worker** or count against **Admission** (only the `ensure_capacity` pre-check applies).
- The cache lives as long as a completed job does: `RESULT_TTL_HOURS` after `finished_at`, or until the user deletes the source job. A hit gets its own row and transcript copy, so deleting or expiring the source does not affect it; `cached_from` may then point at a missing job.
- A hit is itself `completed` with the same key, so it can become the newest source for later hits. Its TTL starts at hit time, so repeated uploads extend how long the transcript stays available.
- Changing the model, `language`, `hotwords`, `BEAM_SIZE`, `BATCH_SIZE` or `AUTO_CONTEXT` changes the key, so a settings change never serves a stale transcript. Decoding settings that are not in the key (VAD, `condition_on_previous_text`, word timestamps) are fixed by ADR 0014; changing them in code needs a key bump.
- Failed, cancelled and in-flight jobs are never cache sources.
- A job's key is computed at submit, possibly while the model is still loading. If the engine then drops a model at load (the Hebrew model fails, ADR 0013), `JobService` completes its jobs with `content_key = NULL`, so a degraded transcript is never served as a healthy one.
- Cached transcripts are shared across clients: anyone who uploads the same bytes gets a transcript produced from another upload. Accepted with no accounts (ADR 0010); production would scope the key by owner.
- Tests: `tests/integration/test_jobs.py` covers a hit (`test_same_content_is_served_from_cache`) and a hotwords miss. Misses for language, model, beam size and batch size are not yet tested.
