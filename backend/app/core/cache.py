"""Phase 7, Feature 11 — Caching abstraction.

``CacheProvider`` is a vendor-neutral key/value cache with per-entry TTL.
Business logic calls ``get_cache_provider()`` and never touches a cache vendor
directly, so the backend is switched with one env var (``CACHE_PROVIDER``).

Concrete providers
------------------
  * ``InMemoryCache`` — process-local dict with expiry; the offline default.
  * ``RedisCache``    — redis-py-shaped skeleton (import-safe; redis imported
    lazily). Values are JSON-serialized.

Every ``get`` records a hit/miss into the metrics registry, so the cache's
effectiveness is observable via ``GET /metrics``. A convenience
``cache_key(*parts)`` builds a stable, collision-resistant key from arbitrary
arguments (used by search / analytics call sites).
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from abc import ABC, abstractmethod
from functools import lru_cache
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.metrics import CACHE_HITS, CACHE_MISSES, METRICS

logger = get_logger("app.core.cache")

_MISS = object()  # sentinel distinct from a cached ``None``


def cache_key(*parts: Any) -> str:
    """Build a stable cache key from arbitrary parts (hashing long/complex ones)."""
    raw = "|".join(
        p if isinstance(p, str) else json.dumps(p, sort_keys=True, default=str)
        for p in parts
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class CacheProvider(ABC):
    """Key/value cache with per-entry TTL."""

    name: str = "base"

    @abstractmethod
    def get(self, key: str) -> Any | None:
        """Return the cached value, or ``None`` on miss/expiry."""

    @abstractmethod
    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        """Store ``value`` under ``key`` with a TTL in seconds (None = default)."""

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def clear(self) -> None: ...


class InMemoryCache(CacheProvider):
    """Thread-safe in-process cache with lazy expiry."""

    name = "memory"

    def __init__(self, default_ttl: int = 300):
        self._default_ttl = default_ttl
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, Any]] = {}  # key -> (expires_at, value)

    def get(self, key: str) -> Any | None:
        now = time.time()
        with self._lock:
            entry = self._store.get(key, _MISS)
            if entry is _MISS:
                hit = False
            else:
                expires_at, value = entry
                if expires_at < now:
                    del self._store[key]
                    hit = False
                else:
                    hit = True
        if hit:
            METRICS.inc(CACHE_HITS)
            return value
        METRICS.inc(CACHE_MISSES)
        return None

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        ttl = self._default_ttl if ttl is None else ttl
        with self._lock:
            self._store[key] = (time.time() + ttl, value)

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


class RedisCache(CacheProvider):
    """Redis-backed cache (skeleton). redis-py is imported lazily."""

    name = "redis"

    def __init__(self, url: str, default_ttl: int = 300):
        self._url = url
        self._default_ttl = default_ttl
        self._client = None

    def _ensure_client(self):
        if self._client is None:
            try:
                import redis  # lazy: keep the dependency optional
            except ImportError as e:  # pragma: no cover - exercised via message
                raise RuntimeError(
                    "Redis cache requires the 'redis' package. Install it or use "
                    "CACHE_PROVIDER=memory."
                ) from e
            self._client = redis.Redis.from_url(self._url)
        return self._client

    def get(self, key: str) -> Any | None:  # pragma: no cover - network path
        raw = self._ensure_client().get(key)
        if raw is None:
            METRICS.inc(CACHE_MISSES)
            return None
        METRICS.inc(CACHE_HITS)
        return json.loads(raw)

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:  # pragma: no cover
        ttl = self._default_ttl if ttl is None else ttl
        self._ensure_client().set(key, json.dumps(value, default=str), ex=ttl)

    def delete(self, key: str) -> None:  # pragma: no cover - network path
        self._ensure_client().delete(key)

    def clear(self) -> None:  # pragma: no cover - network path
        self._ensure_client().flushdb()


class NullCache(CacheProvider):
    """No-op cache used when caching is disabled. Always misses."""

    name = "null"

    def get(self, key: str) -> Any | None:
        METRICS.inc(CACHE_MISSES)
        return None

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        pass

    def delete(self, key: str) -> None:
        pass

    def clear(self) -> None:
        pass


@lru_cache
def get_cache_provider() -> CacheProvider:
    """Factory: build the provider named by ``CACHE_PROVIDER`` (cached)."""
    settings = get_settings()
    if not settings.cache_enabled:
        return NullCache()
    provider = settings.cache_provider
    if provider == "memory":
        return InMemoryCache(default_ttl=settings.cache_default_ttl)
    if provider == "redis":
        return RedisCache(url=settings.redis_url, default_ttl=settings.cache_default_ttl)
    raise ValueError(f"Unknown cache_provider: {provider}")
