"""Domain errors rendered as RFC 7807 problem+json responses."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .context import request_id_var

log = logging.getLogger("errors")


class AppError(Exception):
    status_code = 400
    code = "bad_request"
    title = "Bad Request"

    def __init__(self, detail: str, *, code: str | None = None, rule: str | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        if code:
            self.code = code
        self.rule = rule


class NotFound(AppError):
    status_code, code, title = 404, "not_found", "Not Found"


class Conflict(AppError):
    status_code, code, title = 409, "conflict", "Conflict"


class Forbidden(AppError):
    status_code, code, title = 403, "forbidden", "Forbidden"


class Unauthorized(AppError):
    status_code, code, title = 401, "unauthorized", "Unauthorized"


class BusinessRuleViolation(AppError):
    status_code, code, title = 422, "business_rule_violation", "Business Rule Violation"


class UpstreamError(AppError):
    status_code, code, title = 502, "upstream_error", "Upstream Service Error"


class TooManyRequests(AppError):
    status_code, code, title = 429, "rate_limited", "Too Many Requests"


def problem(status: int, title: str, detail: str, code: str, rule: str | None = None, errors: list | None = None) -> JSONResponse:
    body: dict = {
        "type": f"https://errors.insuranext.example/{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code,
        "request_id": request_id_var.get(),
    }
    if rule:
        body["rule"] = rule
    if errors is not None:
        body["errors"] = errors
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return problem(exc.status_code, exc.title, exc.detail, exc.code, exc.rule)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Output guardian: never echo submitted input values back (may contain PII).
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return problem(422, "Validation Error", "Request validation failed", "validation_error", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return problem(exc.status_code, "HTTP Error", str(exc.detail), f"http_{exc.status_code}")

    @app.exception_handler(StaleDataError)
    async def _stale(_: Request, exc: StaleDataError) -> JSONResponse:
        return problem(409, "Conflict", "Resource was modified concurrently, retry", "concurrent_modification")

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return problem(500, "Internal Server Error", "An unexpected error occurred", "internal_error")
