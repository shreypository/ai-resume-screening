"""Lightweight security middleware: headers, rate limiting, request-size cap.

All stdlib + Starlette — no extra dependencies. The rate limiter is a simple
in-memory fixed-window counter keyed by client IP. It is per-process (fine for a
single worker / dev); a multi-worker deployment should move this to Redis.
"""
from __future__ import annotations

import time

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("app.security")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"success": False, "error": code, "message": message},
    )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add a baseline set of hardening response headers."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("X-XSS-Protection", "0")  # modern browsers; legacy filter off
        h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        h.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests whose Content-Length exceeds a hard cap (413)."""

    def __init__(self, app, *, max_mb: int | None = None):
        super().__init__(app)
        self._max_mb = max_mb

    async def dispatch(self, request: Request, call_next):
        max_mb = self._max_mb if self._max_mb is not None else get_settings().max_request_mb
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                size = int(content_length)
            except ValueError:
                size = 0
            if size > max_mb * 1024 * 1024:
                logger.warning("rejected oversized request (%s bytes) to %s",
                               size, request.url.path)
                return _error(413, "request_too_large",
                              f"Request body exceeds the {max_mb}MB limit.")
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window per-IP rate limiter. Stricter on /auth (brute-force guard)."""

    def __init__(self, app, *, enabled: bool | None = None, default_limit: int | None = None,
                 auth_limit: int | None = None, window: int = 60):
        super().__init__(app)
        self._enabled = enabled
        self._default = default_limit
        self._auth = auth_limit
        self.window = window
        self._buckets: dict[tuple, int] = {}

    def _config(self):
        s = get_settings()
        enabled = s.rate_limit_enabled if self._enabled is None else self._enabled
        default = s.rate_limit_per_minute if self._default is None else self._default
        auth = s.auth_rate_limit_per_minute if self._auth is None else self._auth
        return enabled, default, auth

    async def dispatch(self, request: Request, call_next):
        enabled, default_limit, auth_limit = self._config()
        if not enabled:
            return await call_next(request)

        ip = request.client.host if request.client else "unknown"
        is_auth = request.url.path.startswith("/auth")
        limit = auth_limit if is_auth else default_limit
        window_id = int(time.time() // self.window)
        key = (ip, "auth" if is_auth else "default", window_id)

        count = self._buckets.get(key, 0) + 1
        self._buckets[key] = count
        # Opportunistic prune of stale windows so the dict can't grow unbounded.
        if len(self._buckets) > 4096:
            self._buckets = {k: v for k, v in self._buckets.items() if k[2] >= window_id}

        if count > limit:
            logger.warning("rate limit exceeded: ip=%s scope=%s path=%s",
                           ip, key[1], request.url.path)
            return _error(429, "rate_limited", "Too many requests. Please slow down.")
        return await call_next(request)
