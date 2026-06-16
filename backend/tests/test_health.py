"""Health endpoints + request-logging middleware behavior."""
import app.main as main_module


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy"}


def test_health_sets_request_id_header(client):
    # The request-logging middleware tags every response with a request id.
    r = client.get("/health")
    assert r.headers.get("X-Request-ID")


def test_health_db_healthy(client, monkeypatch):
    # Simulate a reachable database.
    monkeypatch.setattr(main_module, "check_db_connection", lambda: None)
    r = client.get("/health/db")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy"}


def test_health_db_unhealthy(client, monkeypatch):
    # Simulate an unreachable database.
    def boom():
        raise RuntimeError("connection refused")

    monkeypatch.setattr(main_module, "check_db_connection", boom)
    r = client.get("/health/db")
    assert r.status_code == 503
    assert r.json() == {"status": "unhealthy"}
