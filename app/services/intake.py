"""Intake: turn an uploaded stream into a queued job, or reject it with nothing left behind.

See ADR 0012.

Checks run cheapest first, so a bad file never reaches the disk or ffprobe.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

from app.config import ALLOWED_EXTENSIONS, Settings
from app.domain.languages import is_supported
from app.domain.models import Job
from app.errors import InvalidRequest, MediaTooLong, RateLimited, UnsupportedMedia
from app.services.jobs import JobService, NewJob
from app.services.media import Media
from app.services.rate_limit import RateLimiter
from app.storage.files import INCOMING_PREFIX, FileStore

MAX_HOTWORDS_CHARS = 500


class Intake:
    def __init__(
        self,
        jobs: JobService,
        files: FileStore,
        media: Media,
        limiter: RateLimiter,
        settings: Settings,
    ) -> None:
        self.jobs = jobs
        self.files = files
        self.media = media
        self.limiter = limiter
        self.settings = settings

    async def accept(
        self,
        stream: AsyncIterator[bytes],
        filename: str,
        language: str | None,
        client_ip: str,
        *,
        hotwords: str | None = None,
    ) -> Job:
        retry_after = self.limiter.check(client_ip)
        if retry_after is not None:
            raise RateLimited(headers={"Retry-After": str(retry_after)})

        extension = self._check_input(filename)
        language = self._check_language(language)
        hotwords = self._check_hotwords(hotwords)
        await self.jobs.ensure_capacity()

        # Saved under a temporary id; JobService renames it to the job id on submit.
        stored = await self.files.save(
            stream,
            f"{INCOMING_PREFIX}{uuid.uuid4()}",
            extension,
            max_bytes=self.settings.max_upload_bytes,
        )
        try:
            info = await asyncio.to_thread(self.media.probe, stored.path)
            if info.duration > self.settings.max_duration_sec:
                raise MediaTooLong(
                    f"The audio is {info.duration / 60:.0f} minutes long; "
                    f"the limit is {self.settings.max_duration_sec / 60:.0f} minutes."
                )
            return await self.jobs.submit(
                NewJob(
                    media_path=stored.path,
                    filename=filename,
                    size_bytes=stored.size_bytes,
                    duration_sec=info.duration,
                    sha256=stored.sha256,
                    language=language,
                    hotwords=hotwords,
                )
            )
        except BaseException:
            await asyncio.to_thread(stored.path.unlink, missing_ok=True)
            raise

    @staticmethod
    def _check_input(filename: str) -> str:
        if not filename:
            raise InvalidRequest("Attach a file in the 'file' field.")
        extension = FileStore.extension_of(filename)
        if extension not in ALLOWED_EXTENSIONS:
            allowed = ", ".join(e.lstrip(".") for e in ALLOWED_EXTENSIONS)
            raise UnsupportedMedia(
                f"'{extension or 'no extension'}' is not supported. Use: {allowed}."
            )
        return extension

    def _check_language(self, language: str | None) -> str | None:
        code = (language or self.settings.default_language or "").strip().lower()
        if code in ("", "auto"):
            return None
        if not is_supported(code):
            raise InvalidRequest(f"Unknown language code '{code}'.")
        return code

    @staticmethod
    def _check_hotwords(hotwords: str | None) -> str | None:
        cleaned = " ".join((hotwords or "").split())
        if len(cleaned) > MAX_HOTWORDS_CHARS:
            raise InvalidRequest(f"Names and terms are limited to {MAX_HOTWORDS_CHARS} characters.")
        return cleaned or None
