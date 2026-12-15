"""Domain types and the job state machine. Pure: no disk, network, model or clock."""

from __future__ import annotations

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


RoutedBy = Literal["detected", "requested"]


class Transcript(BaseModel):
    """The result of a completed job."""

    language: str
    language_probability: float
    duration: float
    model: str
    routed_by: RoutedBy
    segments: list[Segment] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def text(self) -> str:
        return " ".join(segment.text.strip() for segment in self.segments).strip()
