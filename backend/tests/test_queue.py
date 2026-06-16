"""Phase 7, F2 — task queue: in-memory queue, dispatch, worker, factory, upload flow."""
import threading
import time

import pytest

from app.core.queue import InMemoryTaskQueue, get_task_queue


@pytest.fixture
def q():
    return InMemoryTaskQueue(worker_enabled=False)


def test_enqueue_increases_depth(q):
    assert q.pending() == 0
    q.enqueue("task", {"a": 1})
    q.enqueue("task", {"a": 2})
    assert q.pending() == 2


def test_enqueue_returns_job_id(q):
    job_id = q.enqueue("task", {})
    assert isinstance(job_id, str) and len(job_id) > 0


def test_process_next_dispatches_to_handler(q):
    seen = []
    q.register("task", lambda payload: seen.append(payload))
    q.enqueue("task", {"x": 42})
    assert q.process_next() is True
    assert seen == [{"x": 42}]
    assert q.pending() == 0


def test_process_next_empty_returns_false(q):
    assert q.process_next() is False


def test_drain_runs_all(q):
    count = {"n": 0}
    q.register("task", lambda p: count.__setitem__("n", count["n"] + 1))
    for _ in range(5):
        q.enqueue("task", {})
    assert q.drain() == 5
    assert count["n"] == 5


def test_missing_handler_is_logged_not_raised(q):
    q.enqueue("unregistered", {})
    # No handler -> dispatch is a no-op, queue is still drained.
    assert q.process_next() is True
    assert q.pending() == 0


def test_handler_exception_does_not_crash_queue(q):
    def boom(payload):
        raise RuntimeError("handler failed")

    q.register("task", boom)
    q.enqueue("task", {})
    # Exception is swallowed; job is consumed.
    assert q.process_next() is True
    assert q.pending() == 0


def test_disabled_worker_start_is_noop(q):
    q.start()  # worker_enabled=False -> no threads
    q.enqueue("task", {})
    time.sleep(0.05)
    assert q.pending() == 1  # nothing consumed it


def test_enabled_worker_processes_jobs():
    done = threading.Event()
    queue = InMemoryTaskQueue(worker_enabled=True, worker_count=1)
    queue.register("task", lambda p: done.set())
    queue.start()
    try:
        queue.enqueue("task", {})
        assert done.wait(timeout=2.0) is True
    finally:
        queue.stop()


def test_factory_returns_memory_queue():
    get_task_queue.cache_clear()
    queue = get_task_queue()
    assert isinstance(queue, InMemoryTaskQueue)
    get_task_queue.cache_clear()


def test_factory_unknown_provider_raises(monkeypatch):
    import app.core.config as cfg

    get_task_queue.cache_clear()
    s = cfg.get_settings()
    monkeypatch.setattr(s, "queue_provider", "bogus")
    with pytest.raises(ValueError):
        get_task_queue()
    get_task_queue.cache_clear()


# --- upload flow integration (queued, not executed inline) ----------------- #
def test_upload_enqueues_and_returns_queued(client, fake_db, fake_user, monkeypatch):
    """A valid upload is accepted (202), persisted as 'queued', and enqueued."""
    import uuid as _uuid

    import app.api.candidates as candidates_mod
    from app.core.queue import get_task_queue

    # Seed a job owned by the current user into the fake DB.
    job_id = _uuid.uuid4()

    class _Job:
        id = job_id
        owner_id = fake_user.id

    fake_db.store[("Job", str(job_id))] = _Job()
    # Skip real PDF parsing.
    monkeypatch.setattr(candidates_mod, "extract_text", lambda *a, **k: "resume text")

    # Same cached queue instance the endpoint uses (worker disabled in tests).
    depth_before = get_task_queue().pending()

    r = client.post(
        f"/jobs/{job_id}/candidates",
        files={"file": ("cv.pdf", b"%PDF-1.4 hello", "application/pdf")},
    )
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "queued"
    assert get_task_queue().pending() == depth_before + 1
