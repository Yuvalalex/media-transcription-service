"""HTTP response shapes. Built from domain objects; no logic beyond presentation."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.domain.models import Job, JobStatus, Segment, Transcript

API = "/api/v1"


class ErrorInfo(BaseModel):
    code: str
    message: str


class Links(BaseModel):
    self: str
    cancel: str
    download: dict[str, str]


class JobOut(BaseModel):
    id: str
    status: JobStatus
    filename: str
    size_bytes: int
    duration_sec: float
    requested_language: str | None
    hotwords: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    progress: float
    queue_position: int | None
    processing_sec: float | None
    rtf: float | None
    cached_from: str | None
    error: ErrorInfo | None
    partial_segments: list[Segment] | None
    transcript: Transcript | None
    links: Links

    @classmethod
    def from_job(
        cls, job: Job, queue_position: int | None = None, segments_from: int = 0
    ) -> JobOut:
        base = f"{API}/transcriptions/{job.id}"
        rtf = (
            round(job.processing_sec / job.duration_sec, 3)
            if job.processing_sec and job.duration_sec and not job.cached_from
            else None
        )
        return cls(
            id=job.id,
            status=job.status,
            filename=job.filename,
            size_bytes=job.size_bytes,
            duration_sec=round(job.duration_sec, 3),
            requested_language=job.requested_language,
            hotwords=job.hotwords,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            progress=job.progress,
            queue_position=queue_position,
            processing_sec=job.processing_sec,
            rtf=rtf,
            cached_from=job.cached_from,
            error=ErrorInfo(code=job.error_code, message=job.error_message or "")
            if job.error_code
            else None,
            partial_segments=job.partial_segments[segments_from:]
            if job.status is JobStatus.PROCESSING
            else None,
            transcript=job.transcript,
            links=Links(
                self=base,
                cancel=f"{base}/cancel",
                download={f: f"{base}/download?format={f}" for f in ("txt", "srt", "vtt", "json")},
            ),
        )


class LimitsOut(BaseModel):
    max_upload_mb: int
    max_duration_sec: int
    max_queue_size: int
    rate_limit_per_minute: int
    result_ttl_hours: int


class ModelsOut(BaseModel):
    general: str
    hebrew: str | None
    hebrew_routing: bool
    state: str
    device: str
    compute_type: str


class ConfigOut(BaseModel):
    limits: LimitsOut
    extensions: list[str]
    languages: dict[str, str]
    default_language: str | None
    export_formats: list[str]
    models: ModelsOut
    rtl_languages: list[str]
    low_confidence_word_probability: float


class ReadyOut(BaseModel):
    status: str
    reason: str | None = None
    downloaded_mb: int | None = None  # only while reason is model_loading
