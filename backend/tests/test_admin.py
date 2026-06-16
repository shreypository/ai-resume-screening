"""Phase 7B — admin API: authorization + metrics + audit-log viewer."""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.auth import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.db_models import AuditLog, Candidate, Evaluation, Job, User


class _AdminUser:
    def __init__(self):
        self.id = uuid.uuid4()
        self.email = "admin@example.com"
        self.full_name = "Admin"
        self.is_active = True
        self.is_admin = True
        self.created_at = datetime.now(timezone.utc)


class _Query:
    def __init__(self, rows):
        self._rows = rows

    def filter(self, *a, **k):
        return self

    def order_by(self, *a, **k):
        return self

    def offset(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def count(self):
        return len(self._rows)

    def all(self):
        return self._rows


class _CountingDB:
    def __init__(self, data):
        self._data = data  # model -> rows

    def query(self, model):
        return _Query(self._data.get(model, []))

    def close(self):
        pass


@pytest.fixture
def admin_data():
    log = AuditLog(action="login", resource="auth", user_email="rec@example.com")
    log.id = uuid.uuid4()
    log.timestamp = datetime.now(timezone.utc)
    log.meta = {"k": "v"}
    log.resource_id = None
    log.ip = "1.2.3.4"
    return {
        User: [object(), object(), object()],          # 3 users
        Job: [object(), object()],                      # 2 jobs
        Candidate: [object()],                          # 1 candidate
        Evaluation: [object(), object(), object(), object()],  # 4 evaluations
        AuditLog: [log],
    }


@pytest.fixture
def admin_client(admin_data):
    db = _CountingDB(admin_data)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: _AdminUser()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


# --- authorization --------------------------------------------------------- #
def test_admin_metrics_requires_auth(auth_client):
    r = auth_client.get("/admin/metrics")
    assert r.status_code == 401


def test_admin_metrics_forbidden_for_non_admin(client):
    # The default `client` fixture's user is not an admin.
    r = client.get("/admin/metrics")
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"


def test_admin_audit_logs_forbidden_for_non_admin(client):
    r = client.get("/admin/audit-logs")
    assert r.status_code == 403


# --- metrics --------------------------------------------------------------- #
def test_admin_metrics_shape_and_totals(admin_client):
    r = admin_client.get("/admin/metrics")
    assert r.status_code == 200
    body = r.json()
    assert body["totals"] == {"users": 3, "jobs": 2, "candidates": 1, "evaluations": 4}
    for key in ("activity", "performance", "cache", "queue"):
        assert key in body
    assert "active_users" in body
    assert "hit_rate" in body["cache"]


# --- audit logs ------------------------------------------------------------ #
def test_admin_audit_logs_returns_entries(admin_client):
    r = admin_client.get("/admin/audit-logs")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["logs"][0]["action"] == "login"
    assert body["logs"][0]["user_email"] == "rec@example.com"
    assert body["logs"][0]["timestamp"] is not None


def test_admin_audit_logs_pagination_params(admin_client):
    r = admin_client.get("/admin/audit-logs?limit=10&offset=5&action=login")
    assert r.status_code == 200
    assert r.json()["limit"] == 10
    assert r.json()["offset"] == 5


def test_admin_audit_logs_rejects_bad_limit(admin_client):
    r = admin_client.get("/admin/audit-logs?limit=9999")
    assert r.status_code == 422


# --- health ---------------------------------------------------------------- #
def test_admin_health_summary(admin_client, monkeypatch):
    import app.core.health as h

    monkeypatch.setattr(h, "check_db_connection", lambda: None)
    r = admin_client.get("/admin/health")
    assert r.status_code == 200
    assert "ready" in r.json() and "checks" in r.json()


# --- /auth/me -------------------------------------------------------------- #
def test_auth_me_returns_admin_flag(admin_client):
    r = admin_client.get("/auth/me")
    assert r.status_code == 200
    assert r.json()["is_admin"] is True
    assert r.json()["email"] == "admin@example.com"
