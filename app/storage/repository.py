"""All SQL lives here. Every status change goes through `transition` (ADR 0003)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from app.domain.models import Job, JobStatus, Segment, Transcript, can_transition
from app.storage.db import connect, init_schema

__all__ = ["Job", "JobRepository"]

_SEGMENTS = TypeAdapter(list[Segment])
_COLUMNS = (
    "id", "status", "filename", "stored_name", "size_bytes", "duration_sec",
    "requested_language", "hotwords", "content_key", "created_at", "cached_from",
)  # fmt: skip


def _ts(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class JobRepository:
    def __init__(self, path: Path) -> None:
        self.path = path

    def init_schema(self) -> None:
        init_schema(self.path)

    def _execute(self, sql: str, params: tuple[Any, ...] = ()) -> _Result:
        with connect(self.path) as connection:
            cursor = connection.execute(sql, params)
            rows = cursor.fetchall()  # materialise before the connection closes
            return _Result(rows, cursor.rowcount)

    def insert(self, job: Job) -> None:
        values = job.model_dump(include=set(_COLUMNS))
        values["status"] = job.status.value
        values["created_at"] = _ts(job.created_at)
        placeholders = ", ".join("?" for _ in _COLUMNS)
        self._execute(
            f"INSERT INTO jobs ({', '.join(_COLUMNS)}) VALUES ({placeholders})",  # noqa: S608
            tuple(values[c] for c in _COLUMNS),
        )

    def insert_completed(self, job: Job) -> None:
        """A content-cache hit: born `completed`, no transition needed."""
        assert job.transcript is not None
        values = job.model_dump(include=set(_COLUMNS))
        values["status"] = JobStatus.COMPLETED.value
        values["created_at"] = _ts(job.created_at)
        columns = (*_COLUMNS, "result_json", "progress", "started_at", "finished_at",
                   "processing_sec")  # fmt: skip
        params = (*(values[c] for c in _COLUMNS), job.transcript.model_dump_json(exclude={"text"}),
                  1, _ts(job.started_at), _ts(job.finished_at), 0)  # fmt: skip
        placeholders = ", ".join("?" for _ in columns)
        self._execute(
            f"INSERT INTO jobs ({', '.join(columns)}) VALUES ({placeholders})",  # noqa: S608
            params,
        )

    def get(self, job_id: str) -> Job | None:
        rows = self._execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchall()
        return _to_job(rows[0]) if rows else None

    def transition(self, job_id: str, source: JobStatus, target: JobStatus, **fields: Any) -> bool:
        """Conditional UPDATE: succeeds for exactly one caller when two race."""
        if not can_transition(source, target):
            raise ValueError(f"Illegal transition {source} -> {target}")
        sets = ["status = ?"] + [f"{name} = ?" for name in fields]
        params = [target.value] + [
            _ts(v) if isinstance(v, datetime) else v for v in fields.values()
        ]
        result = self._execute(
            f"UPDATE jobs SET {', '.join(sets)} WHERE id = ? AND status = ?",  # noqa: S608
            (*params, job_id, source.value),
        )
        return result.rowcount == 1

    def complete(
        self,
        job_id: str,
        transcript: Transcript,
        *,
        finished_at: datetime,
        processing_sec: float,
        cacheable: bool = True,
    ) -> bool:
        extra = {} if cacheable else {"content_key": None}  # never a cache source (ADR 0016)
        return self.transition(
            job_id,
            JobStatus.PROCESSING,
            JobStatus.COMPLETED,
            result_json=transcript.model_dump_json(exclude={"text"}),
            partial_json=None,
            progress=1.0,
            finished_at=finished_at,
            processing_sec=round(processing_sec, 3),
            **extra,
        )

    def fail(self, job_id: str, code: str, message: str, *, finished_at: datetime) -> bool:
        return self.transition(
            job_id, JobStatus.PROCESSING, JobStatus.FAILED,
            error_code=code, error_message=message, finished_at=finished_at, partial_json=None,
        )  # fmt: skip

    def update_progress(self, job_id: str, progress: float, partial: list[Segment]) -> None:
        self._execute(
            "UPDATE jobs SET progress = ?, partial_json = ? WHERE id = ? AND status = ?",
            (
                round(min(max(progress, 0.0), 1.0), 4),
                _SEGMENTS.dump_json(partial).decode(),
                job_id,
                JobStatus.PROCESSING.value,
            ),
        )

    def count_queued(self) -> int:
        rows = self._execute(
            "SELECT COUNT(*) FROM jobs WHERE status = ?", (JobStatus.QUEUED.value,)
        ).fetchall()
        return int(rows[0][0])

    def list_queued(self) -> list[str]:
        rows = self._execute(
            "SELECT id FROM jobs WHERE status = ? ORDER BY created_at, rowid",
            (JobStatus.QUEUED.value,),
        ).fetchall()
        return [row[0] for row in rows]

    def queue_position(self, job_id: str) -> int | None:
        """1-based position among queued jobs, or None when the job is not queued."""
        queued = self.list_queued()
        return queued.index(job_id) + 1 if job_id in queued else None

    def fail_interrupted(self, *, finished_at: datetime) -> list[str]:
        rows = self._execute(
            "UPDATE jobs SET status = ?, error_code = 'interrupted', "
            "error_message = 'The service restarted while this file was being transcribed.', "
            "finished_at = ?, partial_json = NULL WHERE status = ? RETURNING id",
            (JobStatus.FAILED.value, _ts(finished_at), JobStatus.PROCESSING.value),
        ).fetchall()
        return [row[0] for row in rows]

    def list_expired(self, finished_before: datetime) -> list[str]:
        rows = self._execute(
            "SELECT id FROM jobs WHERE finished_at IS NOT NULL AND finished_at < ?",
            (_ts(finished_before),),
        ).fetchall()
        return [row[0] for row in rows]

    def delete(self, job_id: str) -> bool:
        return self._execute("DELETE FROM jobs WHERE id = ?", (job_id,)).rowcount == 1

    def find_completed_by_key(self, content_key: str) -> Job | None:
        rows = self._execute(
            "SELECT * FROM jobs WHERE content_key = ? AND status = ? "
            "ORDER BY finished_at DESC LIMIT 1",
            (content_key, JobStatus.COMPLETED.value),
        ).fetchall()
        return _to_job(rows[0]) if rows else None


class _Result:
    """Rows and rowcount captured before the per-operation connection closes."""

    def __init__(self, rows: list[sqlite3.Row], rowcount: int) -> None:
        self._rows = rows
        self.rowcount = rowcount

    def fetchall(self) -> list[sqlite3.Row]:
        return self._rows


def _to_job(row: sqlite3.Row) -> Job:
    data = dict(row)
    result = data.pop("result_json")
    partial = data.pop("partial_json")
    return Job(
        **{k: v for k, v in data.items() if k not in ("created_at", "started_at", "finished_at")},
        created_at=_dt(data["created_at"]),
        started_at=_dt(data["started_at"]),
        finished_at=_dt(data["finished_at"]),
        transcript=Transcript.model_validate_json(result) if result else None,
        partial_segments=_SEGMENTS.validate_json(partial) if partial else [],
    )
