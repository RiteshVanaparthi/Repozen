"""HTTP middleware: request IDs, security headers, CSRF and access logging."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from repozen.config import get_settings
from repozen.logging_setup import get_logger

logger = get_logger("repozen.access")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT_PREFIXES = (
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/password-reset",
    "/api/v1/webhooks/",
    "/healthz",
    "/readyz",
)
CSRF_EXEMPT_EXACT: set[str] = set()
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}\Z")
_TRACE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}\Z")
_W3C_TRACE_ID_RE = re.compile(r"[0-9a-fA-F]{32}\Z")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        settings = get_settings()
        candidate_request_id = request.headers.get("X-Request-ID", "")
        request_id = (
            candidate_request_id
            if _REQUEST_ID_RE.fullmatch(candidate_request_id)
            else str(uuid.uuid4())
        )
        trace_id = _extract_trace_id(request)
        request.state.request_id = request_id
        request.state.trace_id = trace_id
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration = (time.perf_counter() - start) * 1000
            logger.exception(
                "unhandled request error",
                extra={
                    "request_id": request_id,
                    "trace_id": trace_id,
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round(duration, 1),
                },
            )
            raise
        duration = (time.perf_counter() - start) * 1000
        security_headers = {
            "X-Request-ID": request_id,
            "X-Trace-ID": trace_id,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
            "Cross-Origin-Opener-Policy": "same-origin",
        }
        if settings.secure_cookies:
            security_headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if not request.url.path.startswith("/docs"):
            security_headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
            )
        for name, value in security_headers.items():
            response.headers[name] = value

        # CSRF and origin enforcement. Double-submit cookie + Origin allow-list.
        path = request.url.path
        if request.method in UNSAFE_METHODS and _requires_csrf(path):
            origin = request.headers.get("origin")
            allowed = set(settings.allowed_origins) | {settings.public_web_url}
            if origin and origin.rstrip("/") not in {o.rstrip("/") for o in allowed}:
                logger.warning("blocked cross-origin request", extra={"path": path})
                response = Response(
                    content=(
                        '{"error":{"code":"origin_not_allowed",'
                        '"message":"Origin not allowed"}}'
                    ),
                    status_code=403,
                    media_type="application/json",
                    headers=security_headers,
                )
                return response
            cookie_token = request.cookies.get(settings.csrf_cookie_name)
            header_token = request.headers.get("X-CSRF-Token")
            session_cookie = request.cookies.get(settings.session_cookie_name)
            has_session = cookie_token or session_cookie
            csrf_invalid = not cookie_token or not header_token or cookie_token != header_token
            if has_session and csrf_invalid:
                logger.warning("csrf validation failed", extra={"path": path})
                response = Response(
                    content=(
                        '{"error":{"code":"csrf_failed",'
                        '"message":"CSRF validation failed"}}'
                    ),
                    status_code=403,
                    media_type="application/json",
                    headers=security_headers,
                )
                return response

        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "trace_id": trace_id,
                "method": request.method,
                "path": path,
                "status_code": response.status_code,
                "duration_ms": round(duration, 1),
            },
        )
        return response


def _extract_trace_id(request: Request) -> str:
    """Extract an OpenTelemetry W3C traceparent or X-Trace-ID, or generate one."""
    traceparent = request.headers.get("traceparent", "").strip()
    if traceparent:
        parts = traceparent.split("-")
        if len(parts) >= 4 and _W3C_TRACE_ID_RE.fullmatch(parts[1]) and parts[1] != "0" * 32:
            return parts[1]
    header_trace = request.headers.get("X-Trace-ID", "").strip()
    if _TRACE_ID_RE.fullmatch(header_trace):
        return header_trace
    return uuid.uuid4().hex


def _requires_csrf(path: str) -> bool:
    if path in CSRF_EXEMPT_EXACT:
        return False
    return not any(path.startswith(prefix) for prefix in CSRF_EXEMPT_PREFIXES)
