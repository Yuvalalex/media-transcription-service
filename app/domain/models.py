"""Domain types and the job state machine. Pure: no disk, network, model or clock."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, computed_field


class JobStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})

_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.QUEUED: frozenset({JobStatus.PROCESSING, JobStatus.CANCELLED}),
    JobStatus.PROCESSING: frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}),
}


def can_transition(source: JobStatus, target: JobStatus) -> bool:
    return target in _TRANSITIONS.get(source, frozenset())


class Word(BaseModel):
    word: str
    start: float
    end: float
    probability: float


SegmentFlag = Literal["possible_hallucination", "low_confidence"]


class Segment(BaseModel):
    """One timed piece of transcript text. Times are seconds from the start of the media."""

    id: int
    start: float
    end: float
    text: str
    avg_logprob: float = 0.0
    no_speech_prob: float = 0.0
    compression_ratio: float = 1.0
    words: list[Word] = Field(default_factory=list)
    flags: list[SegmentFlag] = Field(default_factory=list)
    model: str | None = None  # the model that produced this text (ADR 0020)


RoutedBy = Literal["detected", "requested"]


class TranscriptMetrics(BaseModel):
    """How a transcript was produced (ADR 0020). Defaults keep older stored JSON loadable."""

    windows: int = 0
    escalated: int = 0
    breaker_open: bool = False
    models: dict[str, int] = Field(default_factory=dict)  # segments per model
    first_segment_sec: float | None = None


class Transcript(BaseModel):
    """The result of a completed job."""

    language: str
    language_probability: float
    duration: float
    model: str
    routed_by: RoutedBy
    segments: list[Segment] = Field(default_factory=list)
    metrics: TranscriptMetrics | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def text(self) -> str:
        return " ".join(segment.text.strip() for segment in self.segments).strip()


class Job(BaseModel):
    """One request to transcribe one media file: a row of the `jobs` table."""

    id: str
    status: JobStatus
    filename: str
    stored_name: str
    size_bytes: int
    duration_sec: float
    requested_language: str | None
    hotwords: str | None = None
    content_key: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: float = 0.0
    processing_sec: float | None = None
    error_code: str | None = None
    error_message: str | None = None
    transcript: Transcript | None = None
    partial_segments: list[Segment] = Field(default_factory=list)
    cached_from: str | None = None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES
