"""Phase 7, F11 — cache abstraction: in-memory TTL cache, null cache, metrics, factory."""
import time

import pytest

from app.core.cache import (
    InMemoryCache, NullCache, cache_key, get_cache_provider,
)
from app.core.metrics import CACHE_HITS, CACHE_MISSES, METRICS


@pytest.fixture
def cache():
    return InMemoryCache(default_ttl=60)


def test_set_and_get(cache):
    cache.set("k", {"v": 1})
    assert cache.get("k") == {"v": 1}


def test_get_miss_returns_none(cache):
    assert cache.get("absent") is None


def test_ttl_expiry(cache):
    cache.set("k", "v", ttl=1)
    assert cache.get("k") == "v"
    # Force expiry by rewinding the stored expires_at.
    cache._store["k"] = (time.time() - 1, "v")
    assert cache.get("k") is None


def test_delete(cache):
    cache.set("k", "v")
    cache.delete("k")
    assert cache.get("k") is None


def test_clear(cache):
    cache.set("a", 1)
    cache.set("b", 2)
    cache.clear()
    assert cache.get("a") is None and cache.get("b") is None


def test_cached_none_is_distinct_from_miss(cache):
    cache.set("k", None)
    # A stored None is a hit (the key exists); miss returns None too, so we
    # assert via the metrics delta instead.
    hits_before = METRICS.counter(CACHE_HITS)
    cache.get("k")
    assert METRICS.counter(CACHE_HITS) == hits_before + 1


def test_get_records_hit_and_miss_metrics(cache):
    hits = METRICS.counter(CACHE_HITS)
    misses = METRICS.counter(CACHE_MISSES)
    cache.get("nope")
    cache.set("yes", 1)
    cache.get("yes")
    assert METRICS.counter(CACHE_MISSES) == misses + 1
    assert METRICS.counter(CACHE_HITS) == hits + 1


# --- cache_key ------------------------------------------------------------- #
def test_cache_key_is_stable():
    assert cache_key("a", 1, {"x": 2}) == cache_key("a", 1, {"x": 2})


def test_cache_key_differs_on_input():
    assert cache_key("a", 1) != cache_key("a", 2)


# --- NullCache ------------------------------------------------------------- #
def test_null_cache_always_misses():
    c = NullCache()
    c.set("k", "v")
    assert c.get("k") is None


# --- factory --------------------------------------------------------------- #
def test_factory_returns_memory_cache():
    get_cache_provider.cache_clear()
    assert isinstance(get_cache_provider(), InMemoryCache)
    get_cache_provider.cache_clear()


def test_factory_returns_null_when_disabled(monkeypatch):
    import app.core.config as cfg

    get_cache_provider.cache_clear()
    s = cfg.get_settings()
    monkeypatch.setattr(s, "cache_enabled", False)
    assert isinstance(get_cache_provider(), NullCache)
    get_cache_provider.cache_clear()
