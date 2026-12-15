"""HTTP routes: parse input, call `Intake` or `JobService`, return a schema. No domain rules."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.api.schemas import API, ConfigOut, JobOut, LimitsOut, ModelsOut, ReadyOut
from app.config import ALLOWED_EXTENSIONS, Settings
from app.domain.formats import MEDIA_TYPES, render
from app.domain.languages import LANGUAGES, RTL_LANGUAGES
from app.domain.models import JobStatus
from app.domain.quality import WORD_PROBABILITY_THRESHOLD
from app.errors import NotReady
from app.services.intake import Intake
from app.services.jobs import JobService

# TRADE-OFF: no authentication, every client sees every job (ADR 0010); production would add
# an auth layer and per-owner jobs (upgrade when the service leaves a trusted network).
router = APIRouter()
api = APIRouter(prefix=API, tags=["transcriptions"])

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
CHUNK = 1024 * 1024
KEEP_ALIVE_SEC = 15.0
ExportFormat = Literal["txt", "srt", "vtt", "json"]


def _jobs(request: Request) -> JobService:
    service: JobService = request.app.state.jobs
    return service


def _intake(request: Request) -> Intake:
    service: Intake = request.app.state.intake
    return service


async def _read_chunks(upload: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await upload.read(CHUNK):
        yield chunk


async def _job_out(jobs: JobService, job_id: str, segments_from: int = 0) -> JobOut:
    job = await jobs.get(job_id)
    position = await jobs.queue_position(job_id) if job.status is JobStatus.QUEUED else None
    return JobOut.from_job(job, position, segments_from)


@router.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@router.get("/health", tags=["ops"], summary="Liveness: 200 while the process is alive")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    tags=["ops"],
    summary="Readiness: 200 when the model is loaded and there is free disk",
    response_model=ReadyOut,
    responses={503: {"model": ReadyOut}},
)
async def ready(request: Request) -> JSONResponse:
    state = _jobs(request).ready
    if state.ready:
        return JSONResponse(ReadyOut(status="ready").model_dump())
    body = ReadyOut(status="not_ready", reason=state.reason, downloaded_mb=state.downloaded_mb)
    return JSONResponse(body.model_dump(), 503)


@api.post(
    "/transcriptions",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a media file; returns a queued job",
    response_model=JobOut,
)
async def create_transcription(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="Audio or video file")],
    language: Annotated[
        str | None, Form(description="ISO code such as 'he' or 'en'; empty = detect")
    ] = None,
    hotwords: Annotated[
        str | None, Form(description="Names and terms to help recognition (optional)")
    ] = None,
) -> JobOut:
    # TRADE-OFF: Starlette spools the multipart body to a temp file (TMPDIR=/data/tmp in the
    # image) before this runs, so the rate limit is checked after the body arrives. Production
    # would rate-limit at the proxy and stream uploads straight to object storage.
    client_ip = request.client.host if request.client else "unknown"
    job = await _intake(request).accept(
        _read_chunks(file), file.filename or "", language, client_ip, hotwords=hotwords
    )
    response.headers["Location"] = f"{API}/transcriptions/{job.id}"
    return await _job_out(_jobs(request), job.id)


@api.get("/transcriptions/{job_id}", response_model=JobOut, summary="Job status and transcript")
async def get_transcription(
    request: Request,
    job_id: str,
    segments_from: Annotated[
        int, Query(ge=0, description="Skip the first N partial segments while processing")
    ] = 0,
) -> JobOut:
    return await _job_out(_jobs(request), job_id, segments_from)


# TRADE-OFF: one open connection per viewer, fanned out in this process only (ADR 0019);
# production would publish job changes through a broker so any worker process can serve them
# (upgrade when the service runs more than one process).
@api.get(
    "/transcriptions/{job_id}/events",
    summary="Server-sent events: the job as it changes, until it is terminal",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def watch_transcription(
    request: Request,
    job_id: str,
    segments_from: Annotated[
        int, Query(ge=0, description="Skip the first N partial segments the client already has")
    ] = 0,
) -> StreamingResponse:
    jobs = _jobs(request)
    await jobs.get(job_id)  # unknown id: the 404 envelope, before any stream starts
    return StreamingResponse(
        _events(jobs, job_id, segments_from),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _events(jobs: JobService, job_id: str, cursor: int) -> AsyncIterator[str]:
    watcher = jobs.watch(job_id)
    pending = asyncio.ensure_future(anext(watcher))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=KEEP_ALIVE_SEC)
            if not done:  # idle: keep proxies from closing the connection
                yield ": keep-alive\n\n"
                continue
            try:
                job = pending.result()
            except StopAsyncIteration:
                return
            position = await jobs.queue_position(job_id) if job.status is JobStatus.QUEUED else None
            yield f"data: {JobOut.from_job(job, position, cursor).model_dump_json()}\n\n"
            if job.status is JobStatus.PROCESSING:
                cursor = max(cursor, len(job.partial_segments))
            pending = asyncio.ensure_future(anext(watcher))
    finally:
        pending.cancel()  # a disconnect lands here; cancelling closes the watcher too


@api.get(
    "/transcriptions/{job_id}/download",
    summary="Download the transcript as txt, srt, vtt or json",
    response_class=Response,
)
async def download_transcription(
    request: Request, job_id: str, format: ExportFormat = "txt"
) -> Response:
    job = await _jobs(request).get(job_id)
    if job.status is not JobStatus.COMPLETED or job.transcript is None:
        raise NotReady()
    stem = job.filename.rsplit(".", 1)[0] or "transcript"
    disposition = (
        f'attachment; filename="transcript.{format}"; '
        f"filename*=UTF-8''{quote(f'{stem}.{format}')}"
    )
    return Response(
        render(job.transcript, format),
        media_type=MEDIA_TYPES[format],
        headers={"Content-Disposition": disposition},
    )


@api.post("/transcriptions/{job_id}/cancel", response_model=JobOut, summary="Stop a job")
async def cancel_transcription(request: Request, job_id: str) -> JobOut:
    jobs = _jobs(request)
    await jobs.cancel(job_id)
    return await _job_out(jobs, job_id)


@api.delete(
    "/transcriptions/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a job, its files and its transcript",
)
async def delete_transcription(request: Request, job_id: str) -> Response:
    await _jobs(request).delete(job_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api.get("/config", response_model=ConfigOut, summary="Limits, formats, languages and models")
async def get_config(request: Request) -> ConfigOut:
    settings: Settings = request.app.state.settings
    jobs = _jobs(request)
    general, hebrew = jobs.model_pair
    return ConfigOut(
        limits=LimitsOut(
            max_upload_mb=settings.max_upload_mb,
            max_duration_sec=settings.max_duration_sec,
            max_queue_size=settings.max_queue_size,
            rate_limit_per_minute=settings.rate_limit_per_minute,
            result_ttl_hours=settings.result_ttl_hours,
        ),
        extensions=[e.lstrip(".") for e in ALLOWED_EXTENSIONS],
        languages=LANGUAGES,
        default_language=settings.default_language or None,
        export_formats=["txt", "srt", "vtt", "json"],
        models=ModelsOut(
            general=general,
            hebrew=hebrew,
            hebrew_routing=hebrew is not None,
            state=jobs.model_state,
            device=settings.device,
            compute_type=settings.compute_type,
        ),
        rtl_languages=sorted(RTL_LANGUAGES),
        low_confidence_word_probability=WORD_PROBABILITY_THRESHOLD,
    )


router.include_router(api)
