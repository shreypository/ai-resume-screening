"""Structured logging: config, request middleware, and an agent-execution wrapper.

Deliberately built on the stdlib `logging` module (no extra deps). One place
configures the root logger; everything else just does `logging.getLogger(__name__)`.
"""
from __future__ import annotations

import functools
import logging
import sys
import time
import uuid
from typing import Any, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

_CONFIGURED = False

_LOG_FORMAT = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"


def setup_logging(level: str = "INFO", *, sql_echo: bool = False) -> None:
    """Configure the root logger once. Idempotent."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    log_level = getattr(logging, str(level).upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(log_level)

    # SQLAlchemy is chatty; only surface SQL when explicitly asked (sql_echo).
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if sql_echo else logging.WARNING
    )

    _CONFIGURED = True
    logging.getLogger("app").info("logging configured (level=%s, sql_echo=%s)", level, sql_echo)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log every HTTP request: method, path, status, duration, request id."""

    async def dispatch(self, request: Request, call_next):
        logger = logging.getLogger("app.request")
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        logger.info("→ %s %s [%s]", request.method, request.url.path, rid)
        try:
            response = await call_next(request)
        except Exception:
            elapsed = (time.perf_counter() - start) * 1000
            logger.exception(
                "✗ %s %s [%s] unhandled error after %.1fms",
                request.method, request.url.path, rid, elapsed,
            )
            raise
        elapsed = (time.perf_counter() - start) * 1000
        log = logger.warning if response.status_code >= 500 else logger.info
        log(
            "← %s %s [%s] %s %.1fms",
            request.method, request.url.path, rid, response.status_code, elapsed,
        )
        response.headers["X-Request-ID"] = rid
        return response


def log_agent(node_name: str) -> Callable:
    """Wrap a LangGraph node so each agent's execution is logged.

    Logs start, success, reported errors, and crashes — without changing the
    node's `state -> dict` contract.
    """
    logger = logging.getLogger(f"app.agents.{node_name}")

    def decorator(fn: Callable[[Any], dict]) -> Callable[[Any], dict]:
        @functools.wraps(fn)
        def wrapper(state: Any) -> dict:
            logger.info("agent '%s' start", node_name)
            start = time.perf_counter()
            try:
                result = fn(state) or {}
            except Exception:
                logger.exception("agent '%s' crashed", node_name)
                raise
            elapsed = (time.perf_counter() - start) * 1000
            errors = result.get("errors") if isinstance(result, dict) else None
            if errors:
                logger.warning("agent '%s' completed with errors in %.1fms: %s",
                               node_name, elapsed, errors)
            else:
                logger.info("agent '%s' ok in %.1fms", node_name, elapsed)
            return result

        return wrapper

    return decorator
