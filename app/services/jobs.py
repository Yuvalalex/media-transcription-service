"""JobService: moves each job from `queued` to a terminal status (ADR 0011).

Hidden inside: the asyncio queue, the workers, the stop events, the deadline, progress
throttling, ffmpeg normalisation, result storage, file deletion, TTL cleanup, restart recovery
and the content cache. Nothing outside this module touches a running job.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import threading
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.config import Settings
from app.domain.models import Job, JobStatus, Segment, Transcript, TranscriptMetrics
from app.engines import hub_cache_size_mb
from app.engines.base import Engine, TranscriptionStopped
from app.engines.routing import RoutingEngine
from app.errors import Conflict, MediaUnreadable, ModelUnavailable, NotFound, QueueFull
from app.logging import get_logger
from app.services.clock import Clock, system_clock
from app.services.media import AUDIO_PIPELINE, Media
from app.storage.files import FileStore
from app.storage.repository import JobRepository

log = get_logger("app.jobs")

PROGRESS_INTERVAL_SEC = 1.0
PROGRESS_SEGMENTS_PER_SEC = 250  # beyond this many segments the write interval grows linearly
WATCH_TICK_SEC = 1.0  # a watcher refreshes at least this often, whether or not it was woken
CLEANUP_INTERVAL_SEC = 3600.0
DEADLINE_FACTOR = 3.0
DEADLINE_FLOOR_SEC = 300.0
LOAD_HEARTBEAT_SEC = 10.0

ModelState = Literal["loading", "ready", "failed"]


class NewJob(BaseModel):
    """A media file that passed intake and is ready to be queued."""

    media_path: Path
    filename: str
    size_bytes: int
    duration_sec: float
    sha256: str
    language: str | None = None
    hotwords: str | None = None


@dataclass(frozen=True, slots=True)
class ReadyState:
    ready: bool
    reason: str | None = None
    downloaded_mb: int | None = None  # only while `model_loading`


def deadline_seconds(duration_sec: float) -> float:
    return duration_sec * DEADLINE_FACTOR + DEADLINE_FLOOR_SEC


class JobService:
    def __init__(
        self,
        repo: JobRepository,
        engine: Engine,
        media: Media,
        files: FileStore,
        *,
        settings: Settings,
        clock: Clock = system_clock,
    ) -> None:
        self.repo = repo
        self.engine = engine
        self.media = media
        self.files = files
        self.settings = settings
        self.clock = clock
        self._queue: asyncio.Queue[str] = asyncio.Queue()  # unbounded: SQLite is the truth
        self._stop_events: dict[str, threading.Event] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._trackers: dict[str, _ProgressTracker] = {}  # running jobs: segments in memory
        self._watchers: dict[str, set[asyncio.Event]] = {}  # one wake-up event per `watch`
        self._model_state: ModelState = "loading"
        self._loaded = asyncio.Event()
        self._downloaded_mb = 0  # latest heartbeat value, read by /ready without IO
        self._degraded = False  # the engine dropped a model at load: its transcripts are not cached
        self._accepting = False
        self._shutting_down = False
        self._admission = asyncio.Lock()

    # ---- lifecycle -------------------------------------------------------------------------

    async def start(self) -> None:
        self.files.ensure_dirs()
        await asyncio.to_thread(self.repo.init_schema)
        interrupted = await asyncio.to_thread(self.repo.fail_interrupted, finished_at=self.now())
        for job_id in interrupted:
            await asyncio.to_thread(self.files.work_path(job_id).unlink, missing_ok=True)
        orphans = await asyncio.to_thread(self.files.delete_orphan_spool_files)
        queued = await asyncio.to_thread(self.repo.list_queued)
        for job_id in queued:
            self._queue.put_nowait(job_id)
        log.info("jobs.recovered", interrupted=len(interrupted), requeued=len(queued),
                 orphan_uploads=orphans)  # fmt: skip

        self._accepting = True
        self._tasks.append(asyncio.create_task(self._load_model(), name="model-load"))
        for index in range(self.settings.worker_concurrency):
            self._tasks.append(asyncio.create_task(self._worker(), name=f"worker-{index}"))
        self._tasks.append(asyncio.create_task(self._cleanup_loop(), name="cleanup"))

    async def stop(self, grace: float) -> None:
        """Refuse new jobs, ask running ones to stop, wait up to `grace` seconds."""
        self._accepting = False
        self._shutting_down = True
        for event in self._stop_events.values():
            event.set()
        deadline = time.monotonic() + grace
        # Workers loop forever, so there is no task to await; poll the in-flight set instead.
        while self._stop_events and time.monotonic() < deadline:  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except asyncio.CancelledError:  # we just cancelled it
                pass
            except Exception:
                log.exception("jobs.task_failed_on_stop", task=task.get_name())
        self._tasks.clear()

    async def wait_until_loaded(self) -> None:
        await self._loaded.wait()

    @property
    def ready(self) -> ReadyState:
        if self._model_state == "loading":
            return ReadyState(False, "model_loading", self._downloaded_mb)
        if self._model_state == "failed":
            return ReadyState(False, "model_failed")
        if self.files.free_bytes() < self.settings.min_free_disk_mb * 1024 * 1024:
            return ReadyState(False, "low_disk")
        return ReadyState(True)

    @property
    def model_state(self) -> ModelState:
        return self._model_state

    @property
    def model_pair(self) -> tuple[str, str | None]:
        """The general model and the Hebrew model (`None` without Hebrew routing), for `/config`."""
        if isinstance(self.engine, RoutingEngine):
            hebrew = self.engine.hebrew
            return self.engine.general.model_names[0], hebrew.model_names[0] if hebrew else None
        return self.engine.model_names[0], None

    # ---- commands ---------------------------------------------------------------------------

    async def ensure_capacity(self) -> None:
        """Cheap pre-check for intake: raises ModelUnavailable or QueueFull."""
        if self._model_state == "failed":
            raise ModelUnavailable()
        if not self._accepting:
            raise QueueFull("The service is shutting down. Please try again shortly.")
        if await asyncio.to_thread(self.repo.count_queued) >= self.settings.max_queue_size:
            raise QueueFull()

    async def submit(self, new: NewJob) -> Job:
        """Insert the job as `queued` (or `completed` from the content cache) and wake a worker."""
        async with self._admission:  # capacity check and insert must be one step
            return await self._submit(new)

    async def _submit(self, new: NewJob) -> Job:
        await self.ensure_capacity()
        job_id = str(uuid.uuid4())
        extension = new.media_path.suffix
        content_key = self._content_key(new)
        cached = await asyncio.to_thread(self.repo.find_completed_by_key, content_key)
        stored_name = f"{job_id}{extension}"
        job = Job(
            id=job_id,
            status=JobStatus.QUEUED,
            filename=new.filename,
            stored_name=stored_name,
            size_bytes=new.size_bytes,
            duration_sec=new.duration_sec,
            requested_language=new.language,
            hotwords=new.hotwords,
            content_key=content_key,
            created_at=self.now(),
        )
        if cached is not None and cached.transcript is not None:
            await asyncio.to_thread(new.media_path.unlink, missing_ok=True)
            done = job.model_copy(
                update={"status": JobStatus.COMPLETED, "transcript": cached.transcript,
                        "cached_from": cached.id, "progress": 1.0, "started_at": job.created_at,
                        "finished_at": job.created_at, "processing_sec": 0.0}
            )  # fmt: skip
            await asyncio.to_thread(self.repo.insert_completed, done)
            log.info("job.cache_hit", job_id=job_id, cached_from=cached.id)
            return done

        target = self.files.media_path(job_id, extension)
        await asyncio.to_thread(new.media_path.rename, target)
        try:
            await asyncio.to_thread(self.repo.insert, job)
        except BaseException:
            await asyncio.to_thread(target.unlink, missing_ok=True)
            raise
        self._queue.put_nowait(job_id)
        log.info("job.queued", job_id=job_id, duration_sec=new.duration_sec,
                 size_bytes=new.size_bytes, language=new.language)  # fmt: skip
        return job

    async def get(self, job_id: str) -> Job:
        job = await asyncio.to_thread(self.repo.get, job_id)
        if job is None:
            raise NotFound()
        return job

    async def queue_position(self, job_id: str) -> int | None:
        return await asyncio.to_thread(self.repo.queue_position, job_id)

    async def watch(self, job_id: str) -> AsyncIterator[Job]:
        """Yield a snapshot of the job whenever it changes, ending after a terminal one (ADR 0019).

        While `processing` the partial segments come from the running tracker, not the throttled
        SQLite copy, so a segment is visible as soon as the engine emits it. Raises `NotFound`
        before the first snapshot if the job is unknown; ends quietly if it is deleted later.
        """
        wake = asyncio.Event()
        self._watchers.setdefault(job_id, set()).add(wake)  # subscribe before the first read
        last: tuple[object, ...] | None = None
        try:
            while True:
                wake.clear()
                try:
                    job = await self.get(job_id)
                except NotFound:
                    if last is None:
                        raise
                    return  # deleted mid-watch
                tracker = self._trackers.get(job_id)
                if job.status is JobStatus.PROCESSING and tracker is not None:
                    segments = list(tracker.segments)
                    job = job.model_copy(
                        update={"progress": tracker.progress, "partial_segments": segments}
                    )
                queued = job.status is JobStatus.QUEUED
                position = await self.queue_position(job_id) if queued else None
                state = (job.status, job.progress, len(job.partial_segments), job.error_code,
                         position)  # fmt: skip
                if state != last:
                    last = state
                    yield job
                if job.is_terminal:
                    return
                # The timeout is the periodic refresh (queue position, anything missed).
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), WATCH_TICK_SEC)
        finally:
            watchers = self._watchers.get(job_id, set())
            watchers.discard(wake)
            if not watchers:
                self._watchers.pop(job_id, None)

    def _notify(self, job_id: str) -> None:
        for wake in self._watchers.get(job_id, ()):
            wake.set()

    async def cancel(self, job_id: str) -> Job:
        job = await self.get(job_id)
        if job.is_terminal:
            raise Conflict()
        if job.status is JobStatus.QUEUED and await asyncio.to_thread(
            self.repo.transition, job_id, JobStatus.QUEUED, JobStatus.CANCELLED,
            finished_at=self.now(),
        ):  # fmt: skip
            await asyncio.to_thread(self.files.delete_job_files, job_id, job.stored_name)
            self._notify(job_id)
            log.info("job.cancelled", job_id=job_id, while_status="queued")
            return await self.get(job_id)
        # Processing (or picked up while we looked): stop at the next segment boundary.
        event = self._stop_events.get(job_id)
        if event is not None:
            event.set()
        log.info("job.cancel_requested", job_id=job_id)
        return await self.get(job_id)

    async def delete(self, job_id: str) -> None:
        job = await self.get(job_id)
        event = self._stop_events.get(job_id)
        if event is not None:
            event.set()
        await asyncio.to_thread(self.repo.delete, job_id)
        await asyncio.to_thread(self.files.delete_job_files, job_id, job.stored_name)
        self._notify(job_id)
        log.info("job.deleted", job_id=job_id)

    async def cleanup_expired(self) -> int:
        cutoff = self.now() - timedelta(hours=self.settings.result_ttl_hours)
        expired = await asyncio.to_thread(self.repo.list_expired, cutoff)
        for job_id in expired:
            job = await asyncio.to_thread(self.repo.get, job_id)
            await asyncio.to_thread(self.repo.delete, job_id)
            if job is not None:
                await asyncio.to_thread(self.files.delete_job_files, job_id, job.stored_name)
        if expired:
            log.info("jobs.expired_deleted", count=len(expired))
        return len(expired)

    def now(self) -> datetime:
        return self.clock.now()

    # ---- internals --------------------------------------------------------------------------

    def _content_key(self, new: NewJob) -> str:
        """Same bytes + same models + same language + same hotwords = same transcript."""
        # TRADE-OFF: the cache is shared by all clients (ADR 0016); production would scope the
        # key by owner (upgrade when accounts exist).
        parts = [
            new.sha256,
            ",".join(self.engine.model_names),
            new.language or "",
            new.hotwords or "",
            str(self.settings.beam_size),
            str(self.settings.batch_size),
            AUDIO_PIPELINE,
            # ADR 0020: these change which window a model sees or whether the strong one runs.
            str(self.settings.escalate_below),
            str(self.settings.window_sec),
            str(self.settings.first_window_sec),
        ]
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()

    async def _load_heartbeat(self, started: float) -> None:
        """First start downloads GBs while faster-whisper stays silent: say we are alive."""
        while True:
            await asyncio.sleep(LOAD_HEARTBEAT_SEC)
            self._downloaded_mb = await asyncio.to_thread(hub_cache_size_mb)
            log.info("model.loading_progress",
                     elapsed_sec=round(time.perf_counter() - started, 1),
                     downloaded_mb=self._downloaded_mb)  # fmt: skip

    async def _load_model(self) -> None:
        started = time.perf_counter()
        configured = list(self.engine.model_names)
        heartbeat = asyncio.create_task(self._load_heartbeat(started), name="model-load-heartbeat")
        try:
            await asyncio.to_thread(self.engine.load)
            # A job queued while loading, or before a restart, carries a key for `configured`.
            self._degraded = list(self.engine.model_names) != configured
        except Exception:
            self._model_state = "failed"
            log.exception("model.load_failed", models=self.engine.model_names)
            await self._fail_queued_without_model()
        else:
            self._model_state = "ready"
            log.info("model.ready", models=self.engine.model_names,
                     load_sec=round(time.perf_counter() - started, 1))  # fmt: skip
        finally:
            heartbeat.cancel()
            self._loaded.set()

    async def _fail_queued_without_model(self) -> None:
        for job_id in await asyncio.to_thread(self.repo.list_queued):
            if await asyncio.to_thread(
                self.repo.transition, job_id, JobStatus.QUEUED, JobStatus.PROCESSING
            ):
                await asyncio.to_thread(self.repo.fail, job_id, "model_unavailable",
                                        "The transcription model failed to load.",
                                        finished_at=self.now())  # fmt: skip

    async def _worker(self) -> None:
        await self._loaded.wait()
        if self._model_state != "ready":
            return
        while True:
            job_id = await self._queue.get()
            try:
                await self._run(job_id)
            except Exception:  # a bug in one job must never kill the worker
                log.exception("job.worker_error", job_id=job_id)
            finally:
                self._queue.task_done()

    async def _run(self, job_id: str) -> None:
        # Register the stop event before the transition so a cancel arriving at any later point
        # finds it. No await between the shutdown check and the registration: `stop()` either
        # sees this event or we see the flag.
        stop = threading.Event()
        self._stop_events[job_id] = stop
        if self._shutting_down:  # leave the job `queued` for the next start
            self._stop_events.pop(job_id, None)
            return
        started_at = self.now()
        try:
            picked = await asyncio.to_thread(
                self.repo.transition, job_id, JobStatus.QUEUED, JobStatus.PROCESSING,
                started_at=started_at,
            )  # fmt: skip
            if not picked:  # cancelled or deleted while queued
                self._stop_events.pop(job_id, None)
                return
            job = await self.get(job_id)
        except BaseException:
            self._stop_events.pop(job_id, None)
            raise
        deadline = self.clock.monotonic() + deadline_seconds(job.duration_sec)
        wav = self.files.work_path(job_id)
        media = self.files.media_path(job_id, Path(job.stored_name).suffix)
        loop = asyncio.get_running_loop()  # the engine thread wakes watchers through it
        tracker = _ProgressTracker(
            self.repo, self.clock, job_id, job.duration_sec,
            lambda: loop.call_soon_threadsafe(self._notify, job_id),
        )  # fmt: skip
        self._trackers[job_id] = tracker
        self._notify(job_id)  # picked up
        began = tracker.began
        try:
            await asyncio.to_thread(self.media.to_wav16k_mono, media, wav, job.duration_sec)
            transcript = await asyncio.to_thread(
                self.engine.transcribe,
                wav,
                job.requested_language,
                tracker.on_segment,
                lambda: stop.is_set() or self.clock.monotonic() > deadline,
                hotwords=job.hotwords,
            )
        except TranscriptionStopped:
            await self._finish_stopped(job_id, stop)
        except MediaUnreadable as exc:
            await self._fail(job_id, "media_unreadable", exc.message)
        except Exception:
            log.exception("job.failed", job_id=job_id)
            await self._fail(job_id, "internal_error", "Transcription failed unexpectedly.")
        else:
            elapsed = time.perf_counter() - began
            transcript = _with_metrics(transcript, tracker.first_segment_sec)
            await asyncio.to_thread(self.repo.complete, job_id, transcript,
                                    finished_at=self.now(), processing_sec=elapsed,
                                    cacheable=not self._degraded)  # fmt: skip
            log.info(
                "job.completed",
                job_id=job_id,
                duration_sec=job.duration_sec,
                processing_sec=round(elapsed, 2),
                rtf=round(elapsed / job.duration_sec, 3) if job.duration_sec else None,
                model=transcript.model,
                language=transcript.language,
                routed_by=transcript.routed_by,
                device=self.settings.device,
                segments=len(transcript.segments),
                first_segment_sec=tracker.first_segment_sec,
                escalated=(transcript.metrics or TranscriptMetrics()).escalated,
            )
        finally:
            self._stop_events.pop(job_id, None)
            self._trackers.pop(job_id, None)  # after the terminal write: watchers read it next
            self._notify(job_id)
            await asyncio.to_thread(self.files.delete_job_files, job_id, job.stored_name)

    async def _finish_stopped(self, job_id: str, stop: threading.Event) -> None:
        if self._shutting_down:
            await self._fail(job_id, "interrupted", "The service stopped during transcription.")
        elif stop.is_set():
            await asyncio.to_thread(self.repo.transition, job_id, JobStatus.PROCESSING,
                                    JobStatus.CANCELLED, finished_at=self.now())  # fmt: skip
            log.info("job.cancelled", job_id=job_id, while_status="processing")
        else:
            await self._fail(job_id, "timeout", "Transcription took longer than allowed.")

    async def _fail(self, job_id: str, code: str, message: str) -> None:
        await asyncio.to_thread(self.repo.fail, job_id, code, message, finished_at=self.now())
        log.info("job.failed", job_id=job_id, code=code)

    async def _cleanup_loop(self) -> None:
        while True:
            try:
                await self.cleanup_expired()
            except Exception:
                log.exception("jobs.cleanup_failed")
            await asyncio.sleep(CLEANUP_INTERVAL_SEC)


def _with_metrics(transcript: Transcript, first_segment_sec: float | None) -> Transcript:
    """Add the first-words time; engines without metrics (one model, one call) get counts here."""
    metrics = transcript.metrics or TranscriptMetrics(
        models=dict(Counter(s.model for s in transcript.segments if s.model))
    )
    return transcript.model_copy(
        update={"metrics": metrics.model_copy(update={"first_segment_sec": first_segment_sec})}
    )


class _ProgressTracker:
    """Runs in the engine thread: collects segments, writes progress at most once per second."""

    def __init__(
        self,
        repo: JobRepository,
        clock: Clock,
        job_id: str,
        duration: float,
        notify: Callable[[], object],
    ) -> None:
        self.repo = repo
        self.clock = clock
        self.job_id = job_id
        self.duration = duration
        self.notify = notify  # wakes `watch` on the event loop; called from the engine thread
        self.segments: list[Segment] = []
        self.progress = 0.0
        self.began = time.perf_counter()
        self.first_segment_sec: float | None = None
        self._last_write = float("-inf")

    def on_segment(self, segment: Segment) -> None:
        if self.first_segment_sec is None:
            self.first_segment_sec = round(time.perf_counter() - self.began, 3)
        self.segments.append(segment)
        self.progress = segment.end / self.duration if self.duration else 0.0
        self.notify()
        now = self.clock.monotonic()
        # TRADE-OFF: the whole partial transcript is rewritten on each write, so the interval
        # grows with the segment count; production would append only new segments (upgrade
        # when transcripts exceed a few thousand segments).
        interval = PROGRESS_INTERVAL_SEC * max(1.0, len(self.segments) / PROGRESS_SEGMENTS_PER_SEC)
        if now - self._last_write >= interval:
            self._last_write = now
            self.repo.update_progress(self.job_id, self.progress, self.segments)
