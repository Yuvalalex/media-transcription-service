"""JobService through its interface (ADR 0011), with FakeEngine, real ffmpeg, temp SQLite."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from app.config import Settings
from app.domain.models import Job, JobStatus, Segment
from app.engines.fake import FakeEngine
from app.engines.pool import Breaker, WindowPoolEngine
from app.engines.routing import RoutingEngine
from app.errors import Conflict, ModelUnavailable, NotFound, QueueFull
from app.logging import configure_logging
from app.services.clock import Clock
from app.services.jobs import JobService, NewJob, _ProgressTracker
from app.services.media import Media
from app.storage.files import FileStore
from app.storage.repository import JobRepository
from tests import media_fixtures as fx


class FakeClock(Clock):
    def __init__(self) -> None:
        self._now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        self._mono = 0.0

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._mono

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)
        self._mono += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", max_queue_size=3, log_json=False)


@pytest.fixture
def tone(tmp_path: Path) -> Path:
    return fx.tone(tmp_path / "tone.wav", seconds=3.0)


Factory = Callable[..., AsyncIterator[JobService]]


@pytest.fixture
async def make_service(
    settings: Settings, clock: FakeClock
) -> AsyncIterator[Callable[..., asyncio.Future[JobService]]]:
    services: list[JobService] = []

    async def build(
        engine: FakeEngine | None = None, start: bool = True, **setting_overrides: object
    ) -> JobService:
        service = JobService(
            repo=JobRepository(settings.db_path),
            engine=engine or FakeEngine(),
            media=Media(),
            files=FileStore(settings.data_dir),
            settings=settings.model_copy(update=setting_overrides),
            clock=clock,
        )
        services.append(service)
        if start:
            await service.start()
            await service.wait_until_loaded()
        return service

    yield build  # type: ignore[misc]
    for service in services:
        await service.stop(grace=1)


@pytest.fixture
def held_engine(make_service: object) -> Iterator[FakeEngine]:
    """A model that stays "loading" so jobs stay queued; released before make_service stops."""
    gate = threading.Event()
    yield FakeEngine(load_gate=gate)
    gate.set()


async def submit(service: JobService, tone: Path, **fields: object) -> Job:
    files = service.files
    target = files.media_path("pending", ".wav")
    await asyncio.to_thread(lambda: target.write_bytes(tone.read_bytes()))
    return await service.submit(
        NewJob.model_validate(
            {"media_path": target, "filename": "tone.wav", "size_bytes": target.stat().st_size,
             "duration_sec": 3.0, "sha256": "abc", **fields}
        )
    )  # fmt: skip


async def wait_until_transcribing(engine: FakeEngine) -> None:
    """`processing` is set before the deadline is computed; the engine call comes after both."""
    for _ in range(500):
        if engine.calls:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the engine never started")


async def wait_for(service: JobService, job_id: str, *statuses: JobStatus) -> Job:
    for _ in range(500):
        job = await service.get(job_id)
        if job.status in statuses:
            return job
        await asyncio.sleep(0.01)
    raise AssertionError(f"job {job_id} stuck in {job.status}")


async def test_job_runs_to_completion_and_files_are_deleted(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()

    job = await submit(service, tone)
    done = await wait_for(service, job.id, JobStatus.COMPLETED)

    assert done.transcript is not None
    assert done.transcript.text == "Segment 1. Segment 2. Segment 3."
    assert done.progress == 1.0
    assert list(service.files.uploads_dir.iterdir()) == []
    assert list(service.files.work_dir.iterdir()) == []


async def test_cancel_while_queued_is_immediate(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(load_delay=0.3), start=False)
    await service.start()  # model still loading: jobs wait in the queue

    job = await submit(service, tone)
    cancelled = await service.cancel(job.id)

    assert cancelled.status is JobStatus.CANCELLED
    assert list(service.files.uploads_dir.iterdir()) == []


async def test_cancel_during_processing_stops_at_segment_boundary(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(segment_count=50, delay=0.02))
    job = await submit(service, tone)
    await wait_for(service, job.id, JobStatus.PROCESSING)

    await service.cancel(job.id)
    done = await wait_for(service, job.id, JobStatus.CANCELLED)

    assert done.finished_at is not None


async def test_cancel_of_finished_job_is_conflict(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()
    job = await submit(service, tone)
    await wait_for(service, job.id, JobStatus.COMPLETED)

    with pytest.raises(Conflict):
        await service.cancel(job.id)


async def test_engine_error_fails_job_and_worker_keeps_going(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    engine = FakeEngine(transcribe_error=RuntimeError("boom"))
    service = await make_service(engine)

    failed = await wait_for(service, (await submit(service, tone)).id, JobStatus.FAILED)
    engine.transcribe_error = None
    ok = await wait_for(service, (await submit(service, tone)).id, JobStatus.COMPLETED)

    assert failed.error_code == "internal_error"
    assert "boom" not in (failed.error_message or "")
    assert ok.status is JobStatus.COMPLETED


async def test_deadline_fails_with_timeout(make_service, tone, clock) -> None:  # type: ignore[no-untyped-def]
    engine = FakeEngine(segment_count=200, delay=0.01)
    service = await make_service(engine)
    job = await submit(service, tone)
    await wait_until_transcribing(engine)

    clock.advance(3.0 * 3 + 301)  # duration x 3 + 300 s
    failed = await wait_for(service, job.id, JobStatus.FAILED)

    assert failed.error_code == "timeout"


async def test_timed_out_job_frees_the_worker(make_service, tone, clock) -> None:  # type: ignore[no-untyped-def]
    engine = FakeEngine(segment_count=200, delay=0.01)
    service = await make_service(engine)
    slow = await submit(service, tone)
    await wait_until_transcribing(engine)
    clock.advance(3.0 * 3 + 301)
    await wait_for(service, slow.id, JobStatus.FAILED)

    engine.segment_count = 3
    next_job = await submit(service, tone, sha256="next")

    assert (await wait_for(service, next_job.id, JobStatus.COMPLETED)).error_code is None
    assert list(service.files.uploads_dir.iterdir()) == []
    assert list(service.files.work_dir.iterdir()) == []


async def test_progress_and_partial_segments_rise(make_service, tone, clock) -> None:  # type: ignore[no-untyped-def]
    engine = FakeEngine(segment_count=40, delay=0.02, segment_seconds=0.075)
    service = await make_service(engine)
    job = await submit(service, tone)
    await wait_for(service, job.id, JobStatus.PROCESSING)

    seen: list[float] = []
    for _ in range(30):
        clock.advance(1.1)  # progress is written at most once per (clock) second
        await asyncio.sleep(0.03)
        seen.append((await service.get(job.id)).progress)

    assert max(seen) > 0
    assert seen == sorted(seen) or (await service.get(job.id)).status is JobStatus.COMPLETED


def test_progress_writes_slow_down_for_long_transcripts(tmp_path: Path, clock: FakeClock) -> None:
    class CountingRepo(JobRepository):
        writes = 0

        def update_progress(self, job_id, progress, partial) -> None:  # type: ignore[no-untyped-def]
            self.writes += 1

    repo = CountingRepo(tmp_path / "jobs.db")
    tracker = _ProgressTracker(repo, clock, "job", duration=1000.0, notify=lambda: None)

    def feed(count: int) -> int:
        before = repo.writes
        for _ in range(count):
            clock.advance(1.0)
            tracker.on_segment(Segment(id=len(tracker.segments), start=0.0, end=1.0, text="x"))
        return repo.writes - before

    assert feed(250) == 250  # short transcripts keep the 1 s cadence
    feed(250)
    assert feed(100) <= 55  # at ~500 segments the interval is about 2 s, not 1 s


async def test_capacity_counts_queued_jobs(make_service, tone, held_engine) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(held_engine, start=False)
    await service.start()
    for _ in range(3):
        await submit(service, tone)

    with pytest.raises(QueueFull):
        await service.ensure_capacity()


async def test_model_failure_is_model_unavailable(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(load_error=RuntimeError("no model")), start=False)
    await service.start()
    await service.wait_until_loaded()

    with pytest.raises(ModelUnavailable):
        await service.ensure_capacity()
    assert service.ready.reason == "model_failed"


async def test_slow_model_load_logs_a_heartbeat_until_it_is_ready(  # type: ignore[no-untyped-def]
    make_service, monkeypatch
) -> None:
    monkeypatch.setattr("app.services.jobs.LOAD_HEARTBEAT_SEC", 0.05)
    configure_logging("INFO", json=False)  # earlier tests may have set WARNING
    with capture_logs() as logs:
        service = await make_service(FakeEngine(load_delay=0.4))
        beats = [e for e in logs if e["event"] == "model.loading_progress"]
        await asyncio.sleep(0.2)

    assert service.model_state == "ready"
    assert len(beats) >= 2
    assert all(isinstance(e["downloaded_mb"], int) and e["elapsed_sec"] > 0 for e in beats)
    assert len([e for e in logs if e["event"] == "model.loading_progress"]) == len(beats)


async def test_ready_state_reports_downloaded_mb_only_while_loading(  # type: ignore[no-untyped-def]
    make_service, monkeypatch, tmp_path
) -> None:
    (tmp_path / "hub").mkdir()
    (tmp_path / "hub" / "blob").write_bytes(b"0" * 2 * 1024 * 1024)
    monkeypatch.setattr("huggingface_hub.constants.HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setattr("app.services.jobs.LOAD_HEARTBEAT_SEC", 0.05)
    service = await make_service(FakeEngine(load_delay=0.5), start=False)
    await service.start()
    assert service.ready.downloaded_mb == 0  # before the first heartbeat

    await asyncio.sleep(0.25)
    assert service.ready.reason == "model_loading"
    assert service.ready.downloaded_mb == 2

    await service.wait_until_loaded()
    assert service.ready.downloaded_mb is None


async def test_restart_recovers_interrupted_and_queued_jobs(  # type: ignore[no-untyped-def]
    make_service, tone, settings, held_engine
) -> None:
    first = await make_service(held_engine, start=False)
    await first.start()
    queued = await submit(first, tone)
    stuck = await submit(first, tone)
    repo = JobRepository(settings.db_path)
    repo.transition(stuck.id, JobStatus.QUEUED, JobStatus.PROCESSING)
    await first.stop(grace=0)

    second = await make_service()

    assert (await wait_for(second, queued.id, JobStatus.COMPLETED)).status is JobStatus.COMPLETED
    interrupted = await second.get(stuck.id)
    assert (interrupted.status, interrupted.error_code) == (JobStatus.FAILED, "interrupted")


async def test_expired_jobs_are_deleted(make_service, tone, clock) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()
    job = await submit(service, tone)
    await wait_for(service, job.id, JobStatus.COMPLETED)

    clock.advance(25 * 3600)
    await service.cleanup_expired()

    with pytest.raises(NotFound):
        await service.get(job.id)


async def test_delete_removes_record(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()
    job = await submit(service, tone)
    await wait_for(service, job.id, JobStatus.COMPLETED)

    await service.delete(job.id)

    with pytest.raises(NotFound):
        await service.get(job.id)
    with pytest.raises(NotFound):
        await service.delete(job.id)


async def test_same_content_is_served_from_cache(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    engine = FakeEngine()
    service = await make_service(engine)
    first = await submit(service, tone, sha256="same")
    await wait_for(service, first.id, JobStatus.COMPLETED)

    second = await submit(service, tone, sha256="same")

    assert second.status is JobStatus.COMPLETED
    assert second.cached_from == first.id
    assert len(engine.calls) == 1
    assert list(service.files.uploads_dir.iterdir()) == []


async def test_different_hotwords_miss_the_cache(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()
    first = await submit(service, tone, sha256="same")
    await wait_for(service, first.id, JobStatus.COMPLETED)

    second = await submit(service, tone, sha256="same", hotwords="Knesset")

    assert second.status is JobStatus.QUEUED


@pytest.mark.parametrize(
    ("second_build", "second_submit"),
    [
        pytest.param({}, {"language": "he"}, id="language"),
        pytest.param({"engine": FakeEngine("other")}, {}, id="model_names"),
        pytest.param({"beam_size": 7}, {}, id="beam_size"),
        pytest.param({"batch_size": 7}, {}, id="batch_size"),
    ],
)
async def test_changed_cache_key_field_misses_the_cache(  # type: ignore[no-untyped-def]
    make_service, tone, second_build, second_submit
) -> None:
    first_service = await make_service()
    first = await submit(first_service, tone, sha256="same")
    await wait_for(first_service, first.id, JobStatus.COMPLETED)
    second_service = await make_service(**second_build)

    second = await submit(second_service, tone, sha256="same", **second_submit)

    assert second.status is JobStatus.QUEUED
    assert second.cached_from is None
    done = await wait_for(second_service, second.id, JobStatus.COMPLETED)
    assert done.cached_from is None
    assert len(second_service.engine.calls) == 1


async def test_cancel_in_the_pickup_gap_still_cancels(make_service, tone, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(load_delay=0.3), start=False)
    await service.start()  # jobs wait while the model loads
    job = await submit(service, tone)
    original_get = service.get
    fired = False

    async def get_then_cancel_once(job_id: str) -> Job:
        nonlocal fired
        result: Job = await original_get(job_id)
        if not fired and result.status is JobStatus.PROCESSING:
            fired = True  # the worker has transitioned but not yet registered anything
            await service.cancel(job_id)
        return result

    monkeypatch.setattr(service, "get", get_then_cancel_once)

    done = await wait_for(service, job.id, JobStatus.CANCELLED, JobStatus.COMPLETED)

    assert fired
    assert done.status is JobStatus.CANCELLED


async def test_stop_leaves_waiting_jobs_queued(make_service, tone, settings) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(segment_count=50, delay=0.02))
    first = await submit(service, tone)
    second = await submit(service, tone, sha256="other")
    await wait_for(service, first.id, JobStatus.PROCESSING)

    await service.stop(grace=1)

    repo = JobRepository(settings.db_path)
    waiting = repo.get(second.id)
    assert waiting is not None
    assert waiting.status is JobStatus.QUEUED


async def test_concurrent_submits_cannot_exceed_queue_size(  # type: ignore[no-untyped-def]
    make_service, tone, tmp_path, held_engine
) -> None:
    service = await make_service(held_engine, start=False, max_queue_size=1)
    await service.start()

    def new_job(name: str) -> NewJob:
        path = service.files.media_path(name, ".wav")
        path.write_bytes(tone.read_bytes())
        return NewJob(media_path=path, filename="t.wav", size_bytes=1, duration_sec=3.0,
                      sha256=name)  # fmt: skip

    results = await asyncio.gather(
        service.submit(new_job("a")), service.submit(new_job("b")), return_exceptions=True
    )

    assert sum(isinstance(r, QueueFull) for r in results) == 1
    assert sum(isinstance(r, Job) for r in results) == 1


async def test_degraded_transcript_is_not_served_from_cache_after_restart(  # type: ignore[no-untyped-def]
    make_service, tone
) -> None:
    broken = FakeEngine(model_name="ivrit", load_error=RuntimeError("no such repo"))
    slow_general = FakeEngine(model_name="turbo", load_delay=0.2)
    degraded = await make_service(RoutingEngine(slow_general, broken), start=False)
    await degraded.start()
    queued = await submit(degraded, tone, sha256="same")  # accepted while still `loading`
    await wait_for(degraded, queued.id, JobStatus.COMPLETED)
    await degraded.stop(grace=1)

    healthy_engine = RoutingEngine(FakeEngine(model_name="turbo"), FakeEngine(model_name="ivrit"))
    healthy = await make_service(healthy_engine)
    again = await submit(healthy, tone, sha256="same")

    assert again.status is JobStatus.QUEUED


async def test_start_deletes_orphan_upload_spool_files(make_service) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(start=False)
    service.files.ensure_dirs()
    orphan = service.files.uploads_dir / "incoming-x.mp3"
    orphan.write_bytes(b"partial")
    media = service.files.media_path("real-job", ".mp3")
    media.write_bytes(b"queued media")

    await service.start()

    assert not orphan.exists()
    assert media.read_bytes() == b"queued media"


async def test_job_queued_while_model_fails_to_load_ends_model_unavailable(  # type: ignore[no-untyped-def]
    make_service, tone
) -> None:
    engine = FakeEngine(load_delay=0.2, load_error=RuntimeError("no such repo"))
    service = await make_service(engine, start=False)
    await service.start()
    queued = await submit(service, tone)  # accepted while the model is still `loading`

    failed = await wait_for(service, queued.id, JobStatus.FAILED)

    assert failed.error_code == "model_unavailable"
    assert service.model_state == "failed"


async def test_a_job_through_the_window_pool_streams_ordered_segments_with_metrics(  # type: ignore[no-untyped-def]
    make_service, tone
) -> None:
    fast = FakeEngine("fast", segment_seconds=1.0)
    pool = WindowPoolEngine(
        fast, None, workers=2, first_window_sec=1.5, window_sec=1.5, escalate_below=0.6,
        budget_sec=8.0, breaker=Breaker(300.0),
    )  # fmt: skip
    service = await make_service(pool)

    job = await submit(service, tone)
    done = await wait_for(service, job.id, JobStatus.COMPLETED)

    assert done.transcript is not None
    assert [s.id for s in done.transcript.segments] == list(range(len(done.transcript.segments)))
    metrics = done.transcript.metrics
    assert metrics is not None
    assert metrics.windows >= 2
    assert metrics.first_segment_sec is not None
    assert service.model_pair == ("fast", None)


async def test_watch_unknown_job_raises_not_found(make_service) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()

    with pytest.raises(NotFound):
        await anext(service.watch("does-not-exist"))


async def test_watch_hands_over_a_segment_before_the_throttled_database_write(  # type: ignore[no-untyped-def]
    make_service, tone
) -> None:
    # The fake clock never advances, so after the first segment the tracker writes nothing more.
    service = await make_service(FakeEngine(segment_count=4, delay=0.05))
    job = await submit(service, tone)

    seen_in_memory = 0
    stored_at_that_moment = 0
    async for snapshot in service.watch(job.id):
        if snapshot.status is JobStatus.PROCESSING and len(snapshot.partial_segments) >= 3:
            seen_in_memory = len(snapshot.partial_segments)
            stored_at_that_moment = len((await service.get(job.id)).partial_segments)
            break

    assert seen_in_memory >= 3
    assert stored_at_that_moment < seen_in_memory


async def test_watch_ends_with_the_completed_job(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(segment_count=3, delay=0.02))
    job = await submit(service, tone)

    snapshots = [snapshot async for snapshot in service.watch(job.id)]

    assert snapshots[-1].status is JobStatus.COMPLETED
    assert snapshots[-1].transcript is not None
    assert all(not snapshot.is_terminal for snapshot in snapshots[:-1])


async def test_watch_ends_when_the_job_is_deleted_mid_stream(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(segment_count=100, delay=0.02))
    job = await submit(service, tone)

    async def delete_soon() -> None:
        await wait_for(service, job.id, JobStatus.PROCESSING)
        await service.delete(job.id)

    deleter = asyncio.create_task(delete_soon())
    async with asyncio.timeout(10):
        async for _ in service.watch(job.id):
            pass
    await deleter


async def test_watcher_is_removed_when_the_consumer_stops(make_service, tone) -> None:  # type: ignore[no-untyped-def]
    service = await make_service(FakeEngine(segment_count=100, delay=0.02))
    job = await submit(service, tone)

    watcher = service.watch(job.id)
    await anext(watcher)
    await watcher.aclose()

    assert service._watchers.get(job.id) is None
    await service.cancel(job.id)


async def test_content_key_changes_with_the_audio_pipeline(make_service, tone, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = await make_service()
    new = NewJob(media_path=tone, filename="a.wav", size_bytes=1, duration_sec=1.0, sha256="abc")

    before = service._content_key(new)
    monkeypatch.setattr("app.services.jobs.AUDIO_PIPELINE", "other-pipeline")

    assert service._content_key(new) != before
