"""Domain exceptions and their HTTP mapping.

Services raise domain errors; the API layer turns them into a consistent JSON
error envelope: {"error": {"code", "message", "details", "request_id"}}.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

log = get_logger(__name__)


class DomainError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: Any = None, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        if code:
            self.code = code


class NotFound(DomainError):
    status_code = 404
    code = "not_found"


class Conflict(DomainError):
    status_code = 409
    code = "conflict"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


class Unauthorized(DomainError):
    status_code = 401
    code = "unauthorized"


class ValidationFailed(DomainError):
    status_code = 422
    code = "validation_failed"


class QuotaExceeded(DomainError):
    status_code = 402
    code = "quota_exceeded"


class RateLimited(DomainError):
    status_code = 429
    code = "rate_limited"


def _envelope(request: Request, status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        return _envelope(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")}
            for e in exc.errors()
        ]
        return _envelope(request, 422, "validation_failed", "Invalid request payload", errors)

    from sqlalchemy.exc import OperationalError
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    @app.exception_handler(PoolTimeout)
    async def _pool_busy(request: Request, exc: PoolTimeout) -> JSONResponse:
        # every database connection of this process is busy: say so quickly instead of hanging (the client retries)
        log.warning("db_pool_exhausted", extra={"path": request.url.path})
        resp = _envelope(request, 503, "busy", "Le service est très sollicité, réessayez dans quelques secondes")
        resp.headers["Retry-After"] = "3"
        return resp

    @app.exception_handler(OperationalError)
    async def _db_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        log.error("db_unavailable", extra={"path": request.url.path, "error": str(exc.orig)[:200] if exc.orig else ""})
        resp = _envelope(request, 503, "db_unavailable", "La base de données ne répond pas, réessayez dans quelques secondes")
        resp.headers["Retry-After"] = "5"
        return resp

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", extra={"path": request.url.path})
        return _envelope(request, 500, "internal_error", "An unexpected error occurred")
