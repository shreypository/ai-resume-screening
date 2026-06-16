"""Phase 7, F3 — observability: metrics registry + GET /metrics endpoint."""
import pytest

from app.core.metrics import MetricsRegistry


@pytest.fixture
def reg():
    return MetricsRegistry(active_window_seconds=60)


def test_counter_increments(reg):
    reg.inc("uploads")
    reg.inc("uploads", 2)
    assert reg.counter("uploads") == 3


def test_counter_default_zero(reg):
    assert reg.counter("never_touched") == 0.0


def test_timer_records_avg_and_count(reg):
    reg.observe("op", 0.2)
    reg.observe("op", 0.4)
    snap = reg.snapshot()
    assert snap["timers"]["op"]["count"] == 2
    assert snap["timers"]["op"]["avg_seconds"] == pytest.approx(0.3)


def test_timer_context_manager(reg):
    with reg.timer("block"):
        pass
    assert reg.snapshot()["timers"]["block"]["count"] == 1


def test_set_gauge(reg):
    reg.set_gauge("queue_depth", 5)
    assert reg.snapshot()["gauges"]["queue_depth"] == 5


def test_registered_gauge_is_evaluated_at_snapshot(reg):
    values = iter([3, 7])
    reg.register_gauge("dynamic", lambda: next(values))
    assert reg.snapshot()["gauges"]["dynamic"] == 3
    assert reg.snapshot()["gauges"]["dynamic"] == 7


def test_failing_gauge_does_not_break_snapshot(reg):
    reg.register_gauge("bad", lambda: 1 / 0)
    assert reg.snapshot()["gauges"]["bad"] == -1.0


def test_active_users_distinct_and_windowed(reg):
    reg.mark_active_user("u1")
    reg.mark_active_user("u1")
    reg.mark_active_user("u2")
    assert reg.active_user_count() == 2


def test_active_users_expire(reg):
    import time as _t

    reg.mark_active_user("u1")
    # Rewind the recorded timestamp beyond the window.
    reg._active_users["u1"] = _t.time() - 120
    assert reg.active_user_count() == 0


def test_mark_active_ignores_none(reg):
    reg.mark_active_user(None)
    assert reg.active_user_count() == 0


def test_snapshot_includes_active_users_gauge(reg):
    assert "active_users" in reg.snapshot()["gauges"]


def test_reset_clears_all(reg):
    reg.inc("x")
    reg.observe("t", 0.1)
    reg.reset()
    snap = reg.snapshot()
    assert snap["counters"] == {} and snap["timers"] == {}


# --- HTTP endpoint --------------------------------------------------------- #
def test_metrics_endpoint_shape(client):
    r = client.get("/metrics")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"counters", "timers", "gauges"}
    assert "queue_depth" in body["gauges"]
    assert "active_users" in body["gauges"]
