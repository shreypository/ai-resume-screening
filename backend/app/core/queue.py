"""Phase 7, Feature 2 — Background job queue abstraction.

``TaskQueue`` decouples *accepting* work from *doing* work. The resume-upload
route enqueues a job and returns immediately (202); a worker later pulls the job
and runs the (slow) LangGraph pipeline. Business logic depends only on this
interface, so the executor is switched with one env var (``QUEUE_PROVIDER``).

Concrete providers
------------------
  * ``InMemoryTaskQueue`` — a thread-safe ``queue.Queue`` drained by one or more
    daemon worker threads. The offline default. When ``worker_enabled`` is False
    (tests), no thread runs but ``enqueue`` still records the job and ``pending``
    reflects depth, and ``process_next``/``drain`` let tests execute jobs
    synchronously and deterministically.
  * ``RedisTaskQueue`` — RQ/redis-shaped skeleton (import-safe; redis imported
    lazily).

Handlers are registered by name (``register("run_evaluation", fn)``) and invoked
with the job payload dict. Handler exceptions are logged and never crash the
worker. Queue depth is published to metrics and over SSE.
"""
from __future__ import annotations

import queue as _queue
import threading
import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable
from functools import lru_cache

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("app.core.queue")

Handler = Callable[[dict], None]


class TaskQueue(ABC):
    """Vendor-neutral background job queue."""

    name: str = "base"

    def __init__(self):
        self._handlers: dict[str, Handler] = {}

    def register(self, task_name: str, handler: Handler) -> None:
        self._handlers[task_name] = handler

    @abstractmethod
    def enqueue(self, task_name: str, payload: dict) -> str:
        """Submit a job; return its id. Does not block on execution."""

    @abstractmethod
    def pending(self) -> int:
        """Approximate number of jobs waiting to be processed (queue depth)."""

    def start(self) -> None:
        """Begin processing (no-op for queues without an owned worker)."""

    def stop(self) -> None:
        """Stop processing and release resources."""

    def _dispatch(self, task_name: str, payload: dict) -> None:
        handler = self._handlers.get(task_name)
        if handler is None:
            logger.error("queue: no handler registered for task '%s'", task_name)
            return
        try:
            handler(payload)
        except Exception:
            logger.exception("queue: handler '%s' failed", task_name)


class InMemoryTaskQueue(TaskQueue):
    """In-process queue drained by daemon worker threads."""

    name = "memory"

    def __init__(self, *, worker_enabled: bool = True, worker_count: int = 1):
        super().__init__()
        self._q: _queue.Queue[tuple[str, str, dict]] = _queue.Queue()
        self._worker_enabled = worker_enabled
        self._worker_count = max(1, worker_count)
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._started = False

    def enqueue(self, task_name: str, payload: dict) -> str:
        job_id = str(uuid.uuid4())
        self._q.put((job_id, task_name, payload))
        logger.info("queue: enqueued %s (task=%s, depth=%d)", job_id, task_name, self.pending())
        return job_id

    def pending(self) -> int:
        return self._q.qsize()

    # --- synchronous draining (tests) ----------------------------------- #
    def process_next(self, timeout: float | None = None) -> bool:
        """Pull and run one job synchronously. Returns False if the queue is empty."""
        try:
            job_id, task_name, payload = self._q.get(timeout=timeout) if timeout \
                else self._q.get_nowait()
        except _queue.Empty:
            return False
        try:
            self._dispatch(task_name, payload)
        finally:
            self._q.task_done()
        return True

    def drain(self) -> int:
        """Run all currently-queued jobs synchronously; return how many ran."""
        n = 0
        while self.process_next():
            n += 1
        return n

    # --- worker lifecycle ----------------------------------------------- #
    def start(self) -> None:
        if self._started or not self._worker_enabled:
            return
        self._started = True
        self._stop.clear()
        for i in range(self._worker_count):
            t = threading.Thread(target=self._worker_loop, name=f"queue-worker-{i}",
                                 daemon=True)
            t.start()
            self._threads.append(t)
        logger.info("queue: started %d worker(s)", self._worker_count)

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads.clear()
        self._started = False

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id, task_name, payload = self._q.get(timeout=0.25)
            except _queue.Empty:
                continue
            logger.info("queue: worker running %s (task=%s)", job_id, task_name)
            try:
                self._dispatch(task_name, payload)
            finally:
                self._q.task_done()


class RedisTaskQueue(TaskQueue):
    """Redis/RQ-backed queue (skeleton). redis is imported lazily."""

    name = "redis"

    def __init__(self, url: str):
        super().__init__()
        self._url = url
        self._client = None

    def _ensure_client(self):
        if self._client is None:
            try:
                import redis  # lazy
            except ImportError as e:  # pragma: no cover - exercised via message
                raise RuntimeError(
                    "Redis queue requires the 'redis' package. Install it or use "
                    "QUEUE_PROVIDER=memory."
                ) from e
            self._client = redis.Redis.from_url(self._url)
        return self._client

    def enqueue(self, task_name: str, payload: dict) -> str:  # pragma: no cover - skeleton
        import json
        job_id = str(uuid.uuid4())
        self._ensure_client().rpush(
            "jobs", json.dumps({"id": job_id, "task": task_name, "payload": payload})
        )
        return job_id

    def pending(self) -> int:  # pragma: no cover - skeleton
        return int(self._ensure_client().llen("jobs"))


@lru_cache
def get_task_queue() -> TaskQueue:
    """Factory: build the queue named by ``QUEUE_PROVIDER`` (cached singleton)."""
    settings = get_settings()
    provider = settings.queue_provider
    if provider == "memory":
        return InMemoryTaskQueue(
            worker_enabled=settings.queue_worker_enabled,
            worker_count=settings.queue_worker_count,
        )
    if provider == "redis":
        return RedisTaskQueue(url=settings.redis_url)
    raise ValueError(f"Unknown queue_provider: {provider}")
