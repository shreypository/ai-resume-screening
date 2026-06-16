"""Phase 7, F4 — audit logging: record(), best-effort safety, client-ip, integration."""
import uuid

import app.api.auth as auth_module
from app.models.db_models import AuditLog, User
from app.services import audit_service


def _logs(store):
    return [v for (name, _), v in store.items() if name == "AuditLog"]


def test_record_writes_audit_row(fake_db, fake_user):
    audit_service.record(
        fake_db, action=audit_service.JOB_CREATED, user=fake_user,
        resource="job", resource_id=uuid.uuid4(), metadata={"title": "Eng"},
    )
    logs = _logs(fake_db.store)
    assert len(logs) == 1
    log = logs[0]
    assert isinstance(log, AuditLog)
    assert log.action == audit_service.JOB_CREATED
    assert log.user_email == fake_user.email
    assert log.meta == {"title": "Eng"}


def test_record_without_user_is_anonymous(fake_db):
    audit_service.record(fake_db, action=audit_service.LOGIN, resource="auth")
    log = _logs(fake_db.store)[0]
    assert log.user_id is None
    assert log.user_email == ""


def test_record_is_best_effort_on_failure():
    class BoomDB:
        def add(self, obj):
            pass

        def commit(self):
            raise RuntimeError("db down")

        def rollback(self):
            self.rolled_back = True

    db = BoomDB()
    # Must NOT raise into the caller.
    audit_service.record(db, action="x", resource="y")
    assert getattr(db, "rolled_back", False) is True


def test_client_ip_prefers_forwarded_for():
    class Req:
        headers = {"x-forwarded-for": "1.2.3.4, 5.6.7.8"}
        client = None

    assert audit_service._client_ip(Req()) == "1.2.3.4"


def test_client_ip_falls_back_to_peer():
    class Client:
        host = "9.9.9.9"

    class Req:
        headers = {}
        client = Client()

    assert audit_service._client_ip(Req()) == "9.9.9.9"


def test_client_ip_none_request():
    assert audit_service._client_ip(None) is None


# --- integration: login produces an audit record --------------------------- #
def test_login_writes_audit_log(auth_client, fake_db, monkeypatch):
    from app.core.security import hash_password

    user = User(email="rec@example.com", hashed_password=hash_password("password123"),
                is_active=True)
    user.id = uuid.uuid4()
    user.is_admin = False
    monkeypatch.setattr(auth_module, "get_user_by_email", lambda db, email: user)

    r = auth_client.post("/auth/login",
                         json={"email": "rec@example.com", "password": "password123"})
    assert r.status_code == 200
    actions = {log.action for log in _logs(fake_db.store)}
    assert audit_service.LOGIN in actions
