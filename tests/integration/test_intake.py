"""Intake.accept through its interface (ADR 0012): every rejection leaves nothing on disk."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

from app.config import Settings
from app.domain.models import JobStatus
from app.engines.fake import FakeEngine
from app.errors import (
    FileTooLarge,
    InvalidRequest,
    MediaTooLong,
    MediaUnreadable,
    RateLimited,
    UnsupportedMedia,
)
from app.services.intake import Intake
from app.services.jobs import JobService
from app.services.media import Media
from app.services.rate_limit import RateLimiter
from app.storage.files import FileStore
from app.storage.repository import JobRepository
from tests import media_fixtures as fx


async def _stream(path: Path) -> AsyncIterator[bytes]:
    yield await asyncio.to_thread(path.read_bytes)


@pytest.fixture
async def intake(tmp_path: Path) -> AsyncIterator[Intake]:
    settings = Settings(data_dir=tmp_path / "data", max_upload_mb=1, max_duration_sec=5,
                        rate_limit_per_minute=3, log_json=False)  # fmt: skip
    files = FileStore(settings.data_dir)
    gate = threading.Event()
    jobs = JobService(JobRepository(settings.db_path), FakeEngine(load_gate=gate), Media(), files,
                      settings=settings)  # fmt: skip
    await jobs.start()
    yield Intake(jobs, files, Media(), RateLimiter(settings.rate_limit_per_minute), settings)
    gate.set()
    await jobs.stop(grace=0)


def _leftovers(intake: Intake) -> list[Path]:
    return list(intake.files.uploads_dir.iterdir())


async def test_valid_file_becomes_a_queued_job(intake: Intake, tmp_path: Path) -> None:
    tone = fx.tone(tmp_path / "tone.mp3", seconds=2)

    job = await intake.accept(_stream(tone), "My Talk.MP3", "he", "10.0.0.1", hotwords=" Knesset ")

    assert job.status is JobStatus.QUEUED
    assert job.filename == "My Talk.MP3"
    assert job.requested_language == "he"
    assert job.hotwords == "Knesset"
    assert [p.name for p in _leftovers(intake)] == [f"{job.id}.mp3"]


@pytest.mark.parametrize(
    ("filename", "language", "error"),
    [
        ("notes.txt", None, UnsupportedMedia),
        ("audio.mp3", "xx", InvalidRequest),
        ("", None, InvalidRequest),
    ],
)
async def test_cheap_rejections(  # type: ignore[no-untyped-def]
    intake: Intake, tmp_path: Path, filename, language, error
) -> None:
    tone = fx.tone(tmp_path / "tone.wav")

    with pytest.raises(error):
        await intake.accept(_stream(tone), filename, language, "10.0.0.1")

    assert _leftovers(intake) == []


@pytest.mark.parametrize(
    ("make", "error"),
    [
        (lambda p: fx.not_media(p / "fake.mp3"), MediaUnreadable),
        (lambda p: fx.video_without_audio(p / "silent.mp4"), UnsupportedMedia),
        (lambda p: fx.tone(p / "long.wav", seconds=6), MediaTooLong),
    ],
)
async def test_probe_rejections_delete_the_file(
    intake: Intake, tmp_path: Path, make: Callable[[Path], Path], error: type[Exception]
) -> None:
    path = make(tmp_path)

    with pytest.raises(error):
        await intake.accept(_stream(path), path.name, None, "10.0.0.1")

    assert _leftovers(intake) == []


async def test_oversized_stream_is_rejected(intake: Intake) -> None:
    async def big() -> AsyncIterator[bytes]:
        for _ in range(3):
            yield b"x" * 600_000

    with pytest.raises(FileTooLarge):
        await intake.accept(big(), "big.wav", None, "10.0.0.1")

    assert _leftovers(intake) == []


async def test_rate_limit_comes_first(intake: Intake, tmp_path: Path) -> None:
    text = fx.not_media(tmp_path / "x.txt")
    for _ in range(3):
        with pytest.raises(UnsupportedMedia):
            await intake.accept(_stream(text), "x.txt", None, "10.0.0.9")

    with pytest.raises(RateLimited) as caught:
        await intake.accept(_stream(text), "x.txt", None, "10.0.0.9")

    assert caught.value.headers is not None
    assert int(caught.value.headers["Retry-After"]) > 0
