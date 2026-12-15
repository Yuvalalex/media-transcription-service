"""Every path under DATA_DIR.

User-supplied filenames never reach the disk: files are `{job_id}{ext}`.
"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import BinaryIO

from app.errors import FileTooLarge

INCOMING_PREFIX = "incoming-"


@dataclass(frozen=True, slots=True)
class StoredMedia:
    path: Path
    size_bytes: int
    sha256: str


class FileStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.uploads_dir = data_dir / "uploads"
        self.work_dir = data_dir / "work"
        self.tmp_dir = data_dir / "tmp"  # the image sets TMPDIR here: spooled upload bodies

    def ensure_dirs(self) -> None:
        for directory in (self.data_dir, self.uploads_dir, self.work_dir, self.tmp_dir):
            directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def extension_of(filename: str) -> str:
        return PurePath(filename).suffix.lower()

    def media_path(self, job_id: str, extension: str) -> Path:
        return self.uploads_dir / f"{job_id}{extension}"

    def work_path(self, job_id: str) -> Path:
        return self.work_dir / f"{job_id}.wav"

    async def save(
        self, stream: AsyncIterator[bytes], job_id: str, extension: str, *, max_bytes: int
    ) -> StoredMedia:
        """Write the stream to `{job_id}{ext}`, counting bytes; a partial file never survives."""
        path = self.media_path(job_id, extension)
        digest = hashlib.sha256()
        size = 0
        handle: BinaryIO = await asyncio.to_thread(path.open, "wb")
        try:
            async for chunk in stream:
                size += len(chunk)
                if size > max_bytes:
                    raise FileTooLarge(
                        f"The file is larger than the {max_bytes // (1024 * 1024)} MB upload limit."
                    )
                digest.update(chunk)
                await asyncio.to_thread(handle.write, chunk)
        except BaseException:
            await asyncio.to_thread(handle.close)
            await asyncio.to_thread(path.unlink, missing_ok=True)
            raise
        await asyncio.to_thread(handle.close)
        return StoredMedia(path=path, size_bytes=size, sha256=digest.hexdigest())

    def delete_job_files(self, job_id: str, stored_name: str) -> None:
        (self.uploads_dir / PurePath(stored_name).name).unlink(missing_ok=True)
        self.work_path(job_id).unlink(missing_ok=True)

    def delete_orphan_spool_files(self) -> int:
        """Remove `incoming-*` files an upload left behind when the process was killed."""
        orphans = list(self.uploads_dir.glob(f"{INCOMING_PREFIX}*"))
        for path in orphans:
            path.unlink(missing_ok=True)
        return len(orphans)

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.data_dir).free
