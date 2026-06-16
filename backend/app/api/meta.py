"""Phase 7 — operational endpoints: readiness, metrics, real-time events.

  * ``GET /ready``         — readiness probe (F5); 503 if any dependency is down.
  * ``GET /metrics``       — observability snapshot (F3); JSON, no Prometheus dep.
  * ``GET /events/stream`` — Server-Sent Events stream (F6) for live dashboard
    updates.

(``GET /health`` / ``GET /health/db`` live in ``app.main`` and are unchanged.)

SSE auth note
-------------
The browser ``EventSource`` API cannot set an ``Authorization`` header, so the
stream accepts the JWT as a ``?token=`` query parameter and validates it with the
same ``decode_access_token`` used by the header-based dependency.
"""
from __future__ import annotations

import asyncio

import jwt
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.events import BROKER
from app.core.exceptions import AuthenticationError
from app.core.health import readiness
from app.core.logging import get_logger
from app.core.metrics import METRICS, QUEUE_DEPTH
from app.core.queue import get_task_queue
from app.core.security import decode_access_token

router = APIRouter(tags=["meta"])
logger = get_logger("app.api.meta")

_HEARTBEAT_SECONDS = 20.0


@router.get("/ready")
def ready():
    """Readiness probe — 200 when all dependencies are healthy, else 503."""
    result = readiness()
    status = 200 if result["ready"] else 503
    return JSONResponse(status_code=status, content=result)


@router.get("/metrics")
def metrics():
    """Operational metrics snapshot (counters, timers, gauges)."""
    # Refresh the on-demand queue-depth gauge before snapshotting.
    try:
        METRICS.set_gauge(QUEUE_DEPTH, get_task_queue().pending())
    except Exception:
        pass
    return METRICS.snapshot()


@router.get("/events/stream")
async def events_stream(token: str = Query(..., description="JWT access token")):
    """Server-Sent Events stream of live platform events."""
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        raise AuthenticationError("Invalid or expired token.")
    if not payload.get("sub"):
        raise AuthenticationError("Invalid token.")

    async def event_generator():
        queue = BROKER.subscribe()
        try:
            # Prelude so the client's onopen fires immediately.
            yield ": connected\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                    yield event.sse()
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # comment frame keeps the connection warm
        finally:
            BROKER.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
