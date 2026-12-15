from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.domain.models import JobStatus, Segment, Transcript
from app.storage.repository import Job, JobRepository

T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo(tmp_path: Path) -> JobRepository:
    repository = JobRepository(tmp_path / "jobs.db")
    repository.init_schema()
    return repository


def _job(job_id: str = "a", created: datetime = T0) -> Job:
    return Job(
        id=job_id,
        status=JobStatus.QUEUED,
        filename="interview.mp3",
        stored_name=f"{job_id}.mp3",
        size_bytes=1234,
        duration_sec=12.5,
        requested_language=None,
        hotwords="Knesset",
        created_at=created,
    )


def test_insert_and_get_roundtrip(repo: JobRepository) -> None:
    repo.insert(_job())

    job = repo.get("a")

    assert job == _job()


def test_get_unknown_is_none(repo: JobRepository) -> None:
    assert repo.get("missing") is None


def test_conditional_transition_succeeds_once(repo: JobRepository) -> None:
    repo.insert(_job())

    first = repo.transition("a", JobStatus.QUEUED, JobStatus.PROCESSING, started_at=T0)
    second = repo.transition("a", JobStatus.QUEUED, JobStatus.CANCELLED, finished_at=T0)

    assert first is True
    assert second is False
    job = repo.get("a")
    assert job is not None
    assert job.status is JobStatus.PROCESSING
    assert job.started_at == T0


def test_illegal_transition_is_refused_before_sql(repo: JobRepository) -> None:
    repo.insert(_job())

    with pytest.raises(ValueError, match="queued -> completed"):
        repo.transition("a", JobStatus.QUEUED, JobStatus.COMPLETED)


def test_complete_stores_transcript(repo: JobRepository) -> None:
    repo.insert(_job())
    repo.transition("a", JobStatus.QUEUED, JobStatus.PROCESSING, started_at=T0)
    transcript = Transcript(
        language="he", language_probability=0.9, duration=12.5, model="ivrit",
        routed_by="detected", segments=[Segment(id=0, start=0, end=1, text="שלום")],
    )  # fmt: skip

    assert repo.complete("a", transcript, finished_at=T0, processing_sec=3.0)

    job = repo.get("a")
    assert job is not None
    assert job.status is JobStatus.COMPLETED
    assert job.transcript == transcript
    assert job.progress == 1.0
    assert job.processing_sec == 3.0


def test_fail_records_error(repo: JobRepository) -> None:
    repo.insert(_job())
    repo.transition("a", JobStatus.QUEUED, JobStatus.PROCESSING, started_at=T0)

    repo.fail("a", "timeout", "Took too long.", finished_at=T0)

    job = repo.get("a")
    assert job is not None
    assert (job.status, job.error_code, job.error_message) == (
        JobStatus.FAILED, "timeout", "Took too long.",
    )  # fmt: skip


def test_progress_and_partial_segments(repo: JobRepository) -> None:
    repo.insert(_job())
    repo.transition("a", JobStatus.QUEUED, JobStatus.PROCESSING, started_at=T0)

    repo.update_progress("a", 0.4, [Segment(id=0, start=0, end=5, text="hi")])

    job = repo.get("a")
    assert job is not None
    assert job.progress == 0.4
    assert [s.text for s in job.partial_segments] == ["hi"]


def test_queue_counts_and_order(repo: JobRepository) -> None:
    repo.insert(_job("b", T0 + timedelta(seconds=2)))
    repo.insert(_job("a", T0))
    repo.insert(_job("c", T0 + timedelta(seconds=3)))
    repo.transition("c", JobStatus.QUEUED, JobStatus.CANCELLED, finished_at=T0)

    assert repo.count_queued() == 2
    assert repo.list_queued() == ["a", "b"]
    assert repo.queue_position("b") == 2
    assert repo.queue_position("c") is None


def test_fail_interrupted_marks_processing_jobs(repo: JobRepository) -> None:
    repo.insert(_job("a"))
    repo.insert(_job("b"))
    repo.transition("a", JobStatus.QUEUED, JobStatus.PROCESSING, started_at=T0)

    assert repo.fail_interrupted(finished_at=T0) == ["a"]

    job = repo.get("a")
    assert job is not None
    assert job.error_code == "interrupted"
    queued = repo.get("b")
    assert queued is not None
    assert queued.status is JobStatus.QUEUED


def test_list_expired_and_delete(repo: JobRepository) -> None:
    repo.insert(_job("old"))
    repo.transition("old", JobStatus.QUEUED, JobStatus.CANCELLED, finished_at=T0)
    repo.insert(_job("new"))

    assert repo.list_expired(T0 + timedelta(seconds=1)) == ["old"]
    first, second = repo.delete("old"), repo.delete("old")
    assert first is True
    assert second is False
    assert repo.get("old") is None


def test_find_completed_by_content_hash(repo: JobRepository) -> None:
    job = _job().model_copy(update={"content_key": "k1"})
    repo.insert(job)

    assert repo.find_completed_by_key("k1") is None
    repo.transition("a", JobStatus.QUEUED, JobStatus.PROCESSING, started_at=T0)
    repo.complete("a", Transcript(language="en", language_probability=1, duration=1,
                                  model="m", routed_by="detected"), finished_at=T0,
                  processing_sec=1)  # fmt: skip

    found = repo.find_completed_by_key("k1")
    assert found is not None
    assert found.id == "a"


def test_insert_completed_is_one_statement_and_reads_back_completed(
    repo: JobRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    transcript = Transcript(
        language="en", language_probability=0.9, duration=12.5, model="m",
        routed_by="detected", segments=[Segment(id=0, start=0, end=1, text="hi")],
    )  # fmt: skip
    job = _job().model_copy(
        update={"status": JobStatus.COMPLETED, "transcript": transcript, "cached_from": "src",
                "started_at": T0, "finished_at": T0, "progress": 1.0, "processing_sec": 0.0}
    )  # fmt: skip
    statements: list[str] = []
    original = repo._execute

    def recording(sql: str, params: tuple[Any, ...] = ()) -> Any:
        statements.append(sql)
        return original(sql, params)

    monkeypatch.setattr(repo, "_execute", recording)

    repo.insert_completed(job)

    assert len(statements) == 1  # no window where the row exists half-written
    stored = repo.get("a")
    assert stored is not None
    assert stored.status is JobStatus.COMPLETED
    assert stored.transcript == transcript
    assert stored.finished_at == T0
    assert stored.cached_from == "src"
