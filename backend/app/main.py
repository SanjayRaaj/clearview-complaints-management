"""ASGI application factory and process entry point (T-2.4).

Cross-cutting behaviour lives here: generic errors, security headers, body-size limit, redacting logs,
loopback/private bind validation. Nothing internal (stack trace, SQL, path, host) is returned to a client.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.api import router
from backend.app.review import AuditWriteError, DispatchFailedError, ReviewError
from backend.app.settings import Settings
from backend.app.tools import FaultPlan

log = logging.getLogger("clearview.api")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
_SECRET_PATTERNS = (
    re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*"),  # JWT
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)(password|secret|token)=[^&\s]+"),
)


class RedactingFilter(logging.Filter):
    """Removes bearer tokens, JWTs and key=value secrets from every log record (INV-09)."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern in _SECRET_PATTERNS:
            message = pattern.sub("[redacted]", message)
        record.msg, record.args = message, None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"level": record.levelname, "logger": record.name, "message": record.getMessage()}
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = record.exc_info[0].__name__  # type name only, never the traceback
        return json.dumps(payload)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter())
    root = logging.getLogger("clearview")
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    root.propagate = False


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message})


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="Clearview Complaints (DEMO)",
        version="0.1.0",
        description="DEMO. Synthetic data only. Four agents: Triage, Evidence, Policy, Draft.",
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.faults = FaultPlan(enabled=settings.fault_injection)
    app.include_router(router)

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if request.method in {"POST", "PUT", "PATCH"}:
            length = request.headers.get("content-length")
            if length is None and request.headers.get("transfer-encoding"):
                return _error(411, "Invalid request")
            if length is not None and (not length.isdigit() or int(length) > settings.max_body_bytes):
                return _error(413, "Invalid request")
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        return response

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, __: Exception) -> JSONResponse:
        return _error(422, "Invalid request")  # never echo the offending input

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, StarletteHTTPException)  # noqa: S101 - narrowing for the type checker
        response = _error(exc.status_code, str(exc.detail) if exc.status_code < 500 else "Internal error")
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(ReviewError)
    async def _review(_: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, ReviewError)  # noqa: S101
        log.info("review_rejected code=%s", exc.code)
        return _error(exc.status_code, exc.message)

    @app.exception_handler(AuditWriteError)
    async def _audit(_: Request, __: Exception) -> JSONResponse:
        log.error("audit_write_failed")
        return _error(503, "Internal error")

    @app.exception_handler(DispatchFailedError)
    async def _dispatch(_: Request, __: Exception) -> JSONResponse:
        log.error("dispatch_failed")
        return _error(502, "Dispatch failed")

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_error type=%s", type(exc).__name__)
        return _error(500, "Internal error")

    return app


def main() -> None:
    configure_logging()
    settings = Settings.from_env()  # raises ConfigError for a bad bind host before anything listens
    uvicorn.run(
        create_app(settings),
        host=settings.bind_host,
        port=settings.bind_port,
        log_level="info",
        server_header=False,
        timeout_keep_alive=5,
    )


if __name__ == "__main__":
    main()
