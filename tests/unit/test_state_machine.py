from __future__ import annotations

import itertools

import pytest

from app.domain.models import TERMINAL_STATUSES, JobStatus, can_transition

ALLOWED = {
    (JobStatus.QUEUED, JobStatus.PROCESSING),
    (JobStatus.QUEUED, JobStatus.CANCELLED),
    (JobStatus.PROCESSING, JobStatus.COMPLETED),
    (JobStatus.PROCESSING, JobStatus.FAILED),
    (JobStatus.PROCESSING, JobStatus.CANCELLED),
}


@pytest.mark.parametrize(("source", "target"), sorted(ALLOWED))
def test_allowed_transitions(source: JobStatus, target: JobStatus) -> None:
    assert can_transition(source, target)


@pytest.mark.parametrize(
    ("source", "target"),
    sorted(set(itertools.product(JobStatus, JobStatus)) - ALLOWED),
)
def test_every_other_transition_is_refused(source: JobStatus, target: JobStatus) -> None:
    assert not can_transition(source, target)


def test_terminal_statuses() -> None:
    assert {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED} == TERMINAL_STATUSES
