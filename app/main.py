"""Application factory and lifespan."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import (
    BodySizeLimitMiddleware,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
)
from app.api.routes import STATIC_DIR, router
from app.config import Settings, get_settings
from app.engines import build_engine
from app.engines.base import Engine
from app.errors import AppError
from app.logging import configure_logging, get_logger
from app.services.intake import Intake
from app.services.jobs import JobService
from app.services.media import Media
from app.services.rate_limit import RateLimiter
from app.storage.files import FileStore
from app.storage.repository import JobRepository

log = get_logger("app.main")

_STATUS_CODES = {
    400: "invalid_request",
    404: "not_found",
    405: "invalid_request",
    413: "file_too_large",
    422: "invalid_request",
}


def _error_response(
    request: Request, status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    request_id = request.scope.get("state", {}).get("request_id", "")
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request_id}},
        status_code=status,
        headers=headers,
    )


SHUTDOWN_GRACE_SEC = 10.0


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    files = FileStore(settings.data_dir)
    media = Media()
    jobs = JobService(
        JobRepository(settings.db_path),
        engine or build_engine(settings),
        media,
        files,
        settings=settings,
    )
    intake = Intake(jobs, files, media, RateLimiter(settings.rate_limit_per_minute), settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await jobs.start()
        log.info("service.started", models=jobs.engine.model_names, device=settings.device)
        yield
        await jobs.stop(SHUTDOWN_GRACE_SEC)
        log.info("service.stopped")

    app = FastAPI(
        title="Media Transcription Service",
        version="0.1.0",
        summary="Upload an audio or video file, get a timestamped transcript.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.jobs = jobs
    app.state.intake = intake

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(request, exc.status_code, exc.code, exc.message, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, "internal_error")
        message = str(exc.detail)
        if exc.status_code == 413:
            message = f"The file is larger than the {settings.max_upload_mb} MB upload limit."
        return _error_response(request, exc.status_code, code, message, dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", ()) if p not in ("body", "query"))
        message = (
            f"Invalid value for '{field}': {first.get('msg', 'invalid')}."
            if field
            else "Invalid request."
        )
        return _error_response(request, 400, "invalid_request", message)

    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    # Starlette runs the last-added middleware first: request id wraps the size limit.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_upload_bytes + 1024 * 1024)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)
    return app


def app_factory() -> FastAPI:
    """Entry point for `uvicorn --factory app.main:app_factory`."""
    return create_app()
