"""Phase 7, Feature 3 — System observability (in-process metrics).

A tiny, thread-safe metrics registry with no external dependency (no Prometheus
client required). It tracks three kinds of series:

  * counters   — monotonically increasing totals (uploads, evaluations, ...).
  * timers     — durations; exposed as count + average + last (seconds).
  * gauges     — point-in-time values that go up and down (queue depth).

plus an ``active_users`` TTL set (distinct users seen in the last N minutes).

The registry is a process-global singleton (``METRICS``) so call sites can do
``metrics.inc("uploads")`` cheaply from anywhere. ``snapshot()`` renders the
whole thing as JSON for ``GET /metrics``. Gauges that are computed on demand
(e.g. queue depth) are registered as callables via ``register_gauge``.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager


class MetricsRegistry:
    """Thread-safe in-process metrics."""

    def __init__(self, *, active_window_seconds: int = 15 * 60):
        self._lock = threading.Lock()
        self._counters: dict[str, float] = defaultdict(float)
        self._timer_count: dict[str, int] = defaultdict(int)
        self._timer_total: dict[str, float] = defaultdict(float)
        self._timer_last: dict[str, float] = {}
        self._gauges: dict[str, float] = {}
        self._gauge_fns: dict[str, Callable[[], float]] = {}
        self._active_users: dict[str, float] = {}
        self._active_window = active_window_seconds

    # --- counters -------------------------------------------------------- #
    def inc(self, name: str, amount: float = 1.0) -> None:
        with self._lock:
            self._counters[name] += amount

    def counter(self, name: str) -> float:
        with self._lock:
            return self._counters.get(name, 0.0)

    # --- timers ---------------------------------------------------------- #
    def observe(self, name: str, seconds: float) -> None:
        with self._lock:
            self._timer_count[name] += 1
            self._timer_total[name] += seconds
            self._timer_last[name] = seconds

    @contextmanager
    def timer(self, name: str):
        """Context manager that records elapsed wall-clock seconds under ``name``."""
        start = time.perf_counter()
        try:
            yield
        finally:
            self.observe(name, time.perf_counter() - start)

    # --- gauges ---------------------------------------------------------- #
    def set_gauge(self, name: str, value: float) -> None:
        with self._lock:
            self._gauges[name] = value

    def register_gauge(self, name: str, fn: Callable[[], float]) -> None:
        """Register a gauge computed on demand at snapshot time."""
        with self._lock:
            self._gauge_fns[name] = fn

    # --- active users ---------------------------------------------------- #
    def mark_active_user(self, user_id) -> None:
        if user_id is None:
            return
        with self._lock:
            self._active_users[str(user_id)] = time.time()

    def active_user_count(self) -> int:
        cutoff = time.time() - self._active_window
        with self._lock:
            # Prune expired entries while counting.
            for uid in [u for u, ts in self._active_users.items() if ts < cutoff]:
                del self._active_users[uid]
            return len(self._active_users)

    # --- rendering ------------------------------------------------------- #
    def snapshot(self) -> dict:
        with self._lock:
            counters = dict(self._counters)
            timers = {
                name: {
                    "count": self._timer_count[name],
                    "avg_seconds": round(self._timer_total[name] / self._timer_count[name], 6)
                    if self._timer_count[name] else 0.0,
                    "last_seconds": round(self._timer_last.get(name, 0.0), 6),
                }
                for name in self._timer_count
            }
            gauges = dict(self._gauges)
            gauge_fns = dict(self._gauge_fns)
        # Evaluate on-demand gauges outside the lock (they may take the lock).
        for name, fn in gauge_fns.items():
            try:
                gauges[name] = fn()
            except Exception:
                gauges[name] = -1.0
        gauges["active_users"] = self.active_user_count()
        return {"counters": counters, "timers": timers, "gauges": gauges}

    def reset(self) -> None:
        """Clear all series (used by tests)."""
        with self._lock:
            self._counters.clear()
            self._timer_count.clear()
            self._timer_total.clear()
            self._timer_last.clear()
            self._gauges.clear()
            self._gauge_fns.clear()
            self._active_users.clear()


# Process-global singleton.
METRICS = MetricsRegistry()


# Stable metric-name constants so call sites don't drift.
UPLOADS = "uploads_total"
EVALUATIONS_PROCESSED = "evaluations_processed_total"
EVALUATION_SECONDS = "evaluation_processing_seconds"
SEARCH_REQUESTS = "search_requests_total"
CHAT_REQUESTS = "chat_requests_total"
CACHE_HITS = "cache_hits_total"
CACHE_MISSES = "cache_misses_total"
QUEUE_DEPTH = "queue_depth"
