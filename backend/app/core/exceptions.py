"""Custom exceptions + centralized handlers producing a consistent JSON envelope.

Every error the API returns has the shape:

    {"success": false, "error": "<machine_code>", "message": "<human text>"}

`error` is a stable, machine-readable code; `message` is safe to show a user.
Internal details (stack traces, raw DB/LLM errors) are logged, never returned.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("app.error")


# --------------------------------------------------------------------------- #
# Domain exceptions
# --------------------------------------------------------------------------- #
class AppError(Exception):
    """Base for all application errors. Maps to a consistent JSON response."""

    status_code: int = 500
    error: str = "internal_error"

    def __init__(self, message: str | None = None):
        self.message = message or "An unexpected error occurred."
        super().__init__(self.message)


class ConfigurationError(AppError):
    """Raised at startup when required configuration is missing/invalid."""

    status_code = 500
    error = "configuration_error"


class ResourceNotFoundError(AppError):
    status_code = 404
    error = "not_found"


class AuthenticationError(AppError):
    """Caller is not authenticated (missing/invalid/expired credentials)."""

    status_code = 401
    error = "unauthorized"


class AuthorizationError(AppError):
    """Caller is authenticated but not permitted to perform the action."""

    status_code = 403
    error = "forbidden"


class ConflictError(AppError):
    """A uniqueness/state conflict (e.g. email already registered)."""

    status_code = 409
    error = "conflict"


class FileUploadError(AppError):
    status_code = 400
    error = "file_upload_error"


class UnsupportedFileTypeError(FileUploadError):
    status_code = 415
    error = "unsupported_file_type"


class FileTooLargeError(FileUploadError):
    status_code = 413
    error = "file_too_large"


class EmptyResumeError(FileUploadError):
    status_code = 422
    error = "empty_resume"


class LLMError(AppError):
    """A failure talking to the LLM provider (timeout, rate limit, bad output)."""

    status_code = 502
    error = "llm_error"


# --------------------------------------------------------------------------- #
# Envelope helper
# --------------------------------------------------------------------------- #
def _envelope(status_code: int, error: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"success": False, "error": error, "message": message},
    )


# --------------------------------------------------------------------------- #
# Handlers
# --------------------------------------------------------------------------- #
async def _app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    # 5xx app errors are unexpected enough to warrant a stack trace.
    if exc.status_code >= 500:
        logger.exception("AppError on %s %s: %s", request.method, request.url.path, exc.message)
    else:
        logger.info("AppError(%s) on %s %s: %s",
                    exc.error, request.method, request.url.path, exc.message)
    return _envelope(exc.status_code, exc.error, exc.message)


async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Summarize pydantic/FastAPI validation problems into one readable message.
    problems = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
        problems.append(f"{loc}: {err.get('msg')}" if loc else str(err.get("msg")))
    message = "; ".join(problems) or "Request validation failed."
    logger.info("validation error on %s %s: %s", request.method, request.url.path, message)
    return _envelope(422, "validation_error", message)


async def _database_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("database error on %s %s", request.method, request.url.path)
    return _envelope(500, "database_error", "A database error occurred. Please try again.")


async def _http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # Reuse FastAPI's HTTPException but reshape it into our envelope.
    code = {
        400: "bad_request", 401: "unauthorized", 403: "forbidden",
        404: "not_found", 409: "conflict", 413: "file_too_large",
        415: "unsupported_file_type", 422: "unprocessable_entity",
    }.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    logger.info("http error %s on %s %s: %s",
                exc.status_code, request.method, request.url.path, message)
    return _envelope(exc.status_code, code, message)


async def _unexpected_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled exception on %s %s", request.method, request.url.path)
    return _envelope(500, "internal_error", "An unexpected error occurred.")


def register_exception_handlers(app: FastAPI) -> None:
    """Wire all handlers onto the app. Order is by specificity (FastAPI matches by type)."""
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(SQLAlchemyError, _database_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(Exception, _unexpected_handler)
