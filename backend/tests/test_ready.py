"""Phase 7, F5 — health & readiness checks + /ready endpoint."""
import app.core.health as health


def test_check_vector_system_ok():
    result = health.check_vector_system()
    assert result.name == "vector_system"
    assert result.healthy is True


def test_check_storage_ok():
    result = health.check_storage()
    assert result.name == "storage"
    assert result.healthy is True


def test_check_queue_ok():
    result = health.check_queue()
    assert result.name == "queue"
    assert result.healthy is True


def test_check_database_failure_is_caught(monkeypatch):
    def boom():
        raise RuntimeError("connection refused")

    monkeypatch.setattr(health, "check_db_connection", boom)
    result = health.check_database()
    assert result.healthy is False
    assert result.name == "database"


def test_readiness_aggregates_checks(monkeypatch):
    monkeypatch.setattr(health, "check_db_connection", lambda: None)
    result = health.readiness()
    assert result["ready"] is True
    names = {c["name"] for c in result["checks"]}
    assert names == {"database", "vector_system", "storage", "queue"}


def test_readiness_false_when_one_fails(monkeypatch):
    monkeypatch.setattr(health, "check_db_connection",
                        lambda: (_ for _ in ()).throw(RuntimeError("down")))
    result = health.readiness()
    assert result["ready"] is False


# --- HTTP endpoints -------------------------------------------------------- #
def test_ready_endpoint_healthy(client, monkeypatch):
    import app.core.health as h

    monkeypatch.setattr(h, "check_db_connection", lambda: None)
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True
    assert isinstance(body["checks"], list)


def test_ready_endpoint_unhealthy_returns_503(client, monkeypatch):
    import app.core.health as h

    monkeypatch.setattr(h, "check_db_connection",
                        lambda: (_ for _ in ()).throw(RuntimeError("down")))
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["ready"] is False


def test_health_endpoint_still_200(client):
    # Liveness unchanged from earlier phases.
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy"}
