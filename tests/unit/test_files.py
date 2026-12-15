from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.errors import FileTooLarge
from app.storage.files import FileStore


async def _chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


@pytest.fixture
def store(tmp_path: Path) -> FileStore:
    files = FileStore(tmp_path)
    files.ensure_dirs()
    return files


async def test_save_writes_stream_and_hashes_it(store: FileStore) -> None:
    saved = await store.save(_chunks(b"abc", b"def"), "job1", ".mp3", max_bytes=100)

    assert saved.path == store.uploads_dir / "job1.mp3"
    assert saved.path.read_bytes() == b"abcdef"
    assert saved.size_bytes == 6
    assert saved.sha256 == "bef57ec7f53a6d40beb640a780a639c83bc29ac8a9816f1fc6c5c6dcd93c4721"


async def test_over_limit_deletes_partial_file(store: FileStore) -> None:
    with pytest.raises(FileTooLarge):
        await store.save(_chunks(b"x" * 60, b"x" * 60), "job1", ".mp3", max_bytes=100)

    assert list(store.uploads_dir.iterdir()) == []


def test_paths_ignore_user_supplied_names(store: FileStore) -> None:
    assert store.media_path("job1", ".mp3").parent == store.uploads_dir
    assert store.work_path("job1") == store.work_dir / "job1.wav"


def test_safe_extension() -> None:
    assert FileStore.extension_of("../../etc/Passwd.MP3") == ".mp3"
    assert FileStore.extension_of("noext") == ""


def test_delete_job_files_is_idempotent(store: FileStore) -> None:
    store.media_path("j", ".mp3").write_bytes(b"x")
    store.work_path("j").write_bytes(b"y")

    store.delete_job_files("j", "j.mp3")
    store.delete_job_files("j", "j.mp3")

    assert list(store.uploads_dir.iterdir()) == []
    assert list(store.work_dir.iterdir()) == []


def test_ensure_dirs_creates_the_spool_directory_for_TMPDIR(tmp_path: Path) -> None:
    FileStore(tmp_path / "data").ensure_dirs()

    assert (tmp_path / "data" / "tmp").is_dir()


def test_free_disk_is_positive(store: FileStore) -> None:
    assert store.free_bytes() > 0
