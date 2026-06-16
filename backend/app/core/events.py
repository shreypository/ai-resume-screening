"""Phase 7, Feature 6 — Real-time event broker (for Server-Sent Events).

A tiny in-process pub/sub. Each SSE connection ``subscribe()``s and receives an
``asyncio.Queue``; ``publish(event)`` fans an event out to every live
subscriber. Producers (the pipeline worker, the upload route, the queue) call
the module-level helpers ``publish_*`` so they never import the broker's guts.

This is deliberately single-process (matches the in-memory queue/cache). A
multi-replica deployment would back this with Redis pub/sub behind the same
``publish``/``subscribe`` surface — documented as a known limitation.

Thread-safety note
-------------------
Producers may run on worker threads (the queue worker), while subscribers live
on the asyncio event loop. ``publish`` is safe to call from any thread: it
captures the loop each subscriber registered on and uses
``call_soon_threadsafe`` to enqueue, so no event is lost or raised across the
thread boundary.
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

from app.core.logging import get_logger

logger = get_logger("app.core.events")

# Event type constants.
EVALUATION_COMPLETED = "evaluation.completed"
CANDIDATE_ADDED = "candidate.added"
QUEUE_STATUS = "queue.status"


@dataclass
class Event:
    type: str
    data: dict = field(default_factory=dict)

    def sse(self) -> str:
        """Render as a Server-Sent Events frame."""
        payload = json.dumps({"type": self.type, "data": self.data, "ts": time.time()})
        return f"event: {self.type}\ndata: {payload}\n\n"


@dataclass(eq=False)  # identity-hashed so instances can live in a set
class _Subscriber:
    queue: asyncio.Queue
    loop: asyncio.AbstractEventLoop


class EventBroker:
    """In-process fan-out pub/sub for SSE subscribers."""

    def __init__(self, max_queue: int = 100):
        self._subscribers: set[_Subscriber] = set()
        self._max_queue = max_queue

    def subscribe(self) -> asyncio.Queue:
        sub = _Subscriber(queue=asyncio.Queue(maxsize=self._max_queue),
                          loop=asyncio.get_event_loop())
        self._subscribers.add(sub)
        logger.info("events: subscriber added (total=%d)", len(self._subscribers))
        return sub.queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        for sub in list(self._subscribers):
            if sub.queue is queue:
                self._subscribers.discard(sub)
                break
        logger.info("events: subscriber removed (total=%d)", len(self._subscribers))

    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(self, event: Event) -> None:
        """Fan an event out to all subscribers (safe from any thread)."""
        for sub in list(self._subscribers):
            self._deliver(sub, event)

    def _deliver(self, sub: _Subscriber, event: Event) -> None:
        def _put():
            try:
                sub.queue.put_nowait(event)
            except asyncio.QueueFull:
                # Slow consumer: drop the oldest, keep the newest (best-effort).
                try:
                    sub.queue.get_nowait()
                    sub.queue.put_nowait(event)
                except Exception:
                    pass

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is sub.loop:
            _put()
        else:
            # Crossing from a worker thread onto the subscriber's loop.
            try:
                sub.loop.call_soon_threadsafe(_put)
            except RuntimeError:  # pragma: no cover - loop already closed
                pass


# Process-global broker.
BROKER = EventBroker()


def publish_event(event_type: str, data: dict[str, Any]) -> None:
    BROKER.publish(Event(type=event_type, data=data))


def publish_evaluation_completed(evaluation_id, *, status: str, score=None, job_id=None) -> None:
    publish_event(EVALUATION_COMPLETED, {
        "evaluation_id": str(evaluation_id),
        "status": status,
        "score": score,
        "job_id": str(job_id) if job_id is not None else None,
    })


def publish_candidate_added(*, evaluation_id, candidate_id, job_id) -> None:
    publish_event(CANDIDATE_ADDED, {
        "evaluation_id": str(evaluation_id),
        "candidate_id": str(candidate_id),
        "job_id": str(job_id),
    })


def publish_queue_status(*, depth: int, evaluation_id=None, status: str | None = None) -> None:
    publish_event(QUEUE_STATUS, {
        "depth": depth,
        "evaluation_id": str(evaluation_id) if evaluation_id is not None else None,
        "status": status,
    })
