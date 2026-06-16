"""Phase 7, F6 — real-time events: broker pub/sub, SSE framing, stream auth."""
import asyncio
import json
import uuid

from app.core.events import (
    CANDIDATE_ADDED, EVALUATION_COMPLETED, Event, EventBroker,
    publish_candidate_added, publish_evaluation_completed,
)
from app.core.security import create_access_token


def test_event_sse_framing():
    frame = Event(type="x.y", data={"a": 1}).sse()
    assert frame.startswith("event: x.y\n")
    assert "data: " in frame and frame.endswith("\n\n")
    payload = json.loads(frame.split("data: ", 1)[1].strip())
    assert payload["type"] == "x.y" and payload["data"] == {"a": 1}


def test_broker_publish_to_subscriber():
    async def run():
        broker = EventBroker()
        q = broker.subscribe()
        broker.publish(Event(type="t", data={"n": 1}))
        event = await asyncio.wait_for(q.get(), timeout=1.0)
        assert event.data == {"n": 1}
        broker.unsubscribe(q)
        assert broker.subscriber_count() == 0

    asyncio.run(run())


def test_broker_fans_out_to_multiple():
    async def run():
        broker = EventBroker()
        q1, q2 = broker.subscribe(), broker.subscribe()
        assert broker.subscriber_count() == 2
        broker.publish(Event(type="t", data={}))
        e1 = await asyncio.wait_for(q1.get(), timeout=1.0)
        e2 = await asyncio.wait_for(q2.get(), timeout=1.0)
        assert e1.type == e2.type == "t"

    asyncio.run(run())


def test_unsubscribe_stops_delivery():
    async def run():
        broker = EventBroker()
        q = broker.subscribe()
        broker.unsubscribe(q)
        broker.publish(Event(type="t", data={}))
        assert q.empty()

    asyncio.run(run())


def test_publish_helpers_shape():
    async def run():
        from app.core import events as ev

        broker = EventBroker()
        # Point the module-global helpers at our local broker.
        original = ev.BROKER
        ev.BROKER = broker
        try:
            q = broker.subscribe()
            publish_evaluation_completed(uuid.uuid4(), status="completed", score=88,
                                         job_id=uuid.uuid4())
            e = await asyncio.wait_for(q.get(), timeout=1.0)
            assert e.type == EVALUATION_COMPLETED
            assert e.data["status"] == "completed" and e.data["score"] == 88

            publish_candidate_added(evaluation_id=uuid.uuid4(),
                                    candidate_id=uuid.uuid4(), job_id=uuid.uuid4())
            e2 = await asyncio.wait_for(q.get(), timeout=1.0)
            assert e2.type == CANDIDATE_ADDED
        finally:
            ev.BROKER = original

    asyncio.run(run())


# --- /events/stream auth --------------------------------------------------- #
def test_stream_requires_token(client):
    r = client.get("/events/stream")
    assert r.status_code == 422  # missing required query param


def test_stream_rejects_bad_token(client):
    r = client.get("/events/stream?token=not-a-jwt")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


def test_stream_rejects_token_without_sub(client):
    import jwt

    from app.core.config import get_settings

    s = get_settings()
    bad = jwt.encode({"type": "access"}, s.jwt_secret_key, algorithm=s.jwt_algorithm)
    r = client.get(f"/events/stream?token={bad}")
    assert r.status_code == 401


def test_stream_token_helper_roundtrip_is_valid():
    # Sanity: a token created by our own helper carries a sub.
    from app.core.security import decode_access_token

    token = create_access_token(uuid.uuid4())
    assert decode_access_token(token)["sub"]
