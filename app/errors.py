"""Every error the API can return, one subclass per `error.code`.

The table in `docs/architecture.md` lists them; add a code there and here together.
"""

from __future__ import annotations


class AppError(Exception):
    status_code: int = 500
    code: str = "internal_error"
    message: str = "Something went wrong. Please try again."
    headers: dict[str, str] | None = None

    def __init__(
        self, message: str | None = None, *, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message or self.message)
        self.message = message or type(self).message
        if headers is not None:
            self.headers = headers


class InvalidRequest(AppError):
    status_code = 400
    code = "invalid_request"
    message = "The request is invalid."


class NotFound(AppError):
    status_code = 404
    code = "not_found"
    message = "Transcription not found. It may have been deleted or expired."


class NotReady(AppError):
    status_code = 409
    code = "not_ready"
    message = "The transcription is not finished yet."


class Conflict(AppError):
    status_code = 409
    code = "conflict"
    message = "The transcription has already finished."


class FileTooLarge(AppError):
    status_code = 413
    code = "file_too_large"
    message = "The file is larger than the upload limit."


class MediaTooLong(AppError):
    status_code = 413
    code = "media_too_long"
    message = "The audio is longer than the duration limit."


class UnsupportedMedia(AppError):
    status_code = 415
    code = "unsupported_media"
    message = "This file type is not supported, or the file has no audio."


class MediaUnreadable(AppError):
    status_code = 422
    code = "media_unreadable"
    message = "The file could not be decoded as audio or video."


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"
    message = "Too many uploads. Please wait a minute and try again."


class QueueFull(AppError):
    status_code = 503
    code = "queue_full"
    message = "The service is busy. Please try again in a minute."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message, headers={"Retry-After": "60"})


class ModelUnavailable(AppError):
    status_code = 503
    code = "model_unavailable"
    message = "The transcription model failed to load. Check the server logs."


class InternalError(AppError):
    pass
