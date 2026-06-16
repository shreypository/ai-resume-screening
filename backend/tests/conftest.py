"""Shared test setup.

Sets required env BEFORE the app is imported (startup validation runs at import
time), then overrides the DB dependency with an in-memory fake so HTTP tests
never touch Postgres. Rate limiting is disabled so the shared TestClient IP isn't
throttled across the suite.
"""
import os
import tempfile
import uuid
from datetime import datetime, timezone

# Must be set before importing app.* .
os.environ.setdefault("ANTHROPIC_API_KEY", "test-anthropic-key")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-do-not-use-in-prod")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
# Phase 7: keep the background worker off so the HTTP suite stays synchronous and
# offline (enqueue still records jobs); store uploads under a throwaway temp dir.
os.environ.setdefault("QUEUE_WORKER_ENABLED", "false")
os.environ.setdefault(
    "STORAGE_LOCAL_DIR", os.path.join(tempfile.gettempdir(), "resume_test_uploads")
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings

get_settings.cache_clear()  # pick up the test environment

from app.core.auth import get_current_user  # noqa: E402
from app.core.database import get_db  # noqa: E402
from app.main import app  # noqa: E402


class FakeUser:
    """Stand-in for the authenticated User dependency."""

    def __init__(self, id=None, is_active=True, email="me@example.com"):
        self.id = id or uuid.uuid4()
        self.email = email
        self.full_name = "Test User"
        self.is_active = is_active


class FakeJob:
    def __init__(self, owner_id=None, id=None):
        self.id = id or uuid.uuid4()
        self.owner_id = owner_id or uuid.uuid4()
        self.title = "Engineer"
        self.description = "A real description."
        self.required_skills = ["python"]
        self.min_years = 2
        self.seniority = "mid"
        self.created_at = datetime.now(timezone.utc)


class FakeSession:
    """In-memory Session stand-in.

    `store` maps (ModelName, str(pk)) -> object. Supports add/commit/refresh with
    id+timestamp assignment and unique-email enforcement for User (so register
    flows behave realistically without a real database).
    """

    def __init__(self, store=None):
        self.store = store or {}
        self._pending = []
        self._user_emails = set()
        self.committed = 0
        self.rolled_back = 0

    def get(self, model, pk):
        return self.store.get((model.__name__, str(pk)))

    def add(self, obj):
        self._pending.append(obj)

    def flush(self):
        self._assign(self._pending)

    def commit(self):
        for obj in self._pending:
            if type(obj).__name__ == "User":
                email = getattr(obj, "email", None)
                if email is not None and email in self._user_emails:
                    self._pending = []
                    raise IntegrityError("INSERT", None, Exception("duplicate email"))
        self._assign(self._pending)
        for obj in self._pending:
            if type(obj).__name__ == "User":
                self._user_emails.add(getattr(obj, "email", None))
            oid = getattr(obj, "id", None)
            if oid is not None:
                self.store[(type(obj).__name__, str(oid))] = obj
        self._pending = []
        self.committed += 1

    def refresh(self, obj):
        self._assign([obj])

    def delete(self, obj):
        oid = getattr(obj, "id", None)
        if oid is not None:
            self.store.pop((type(obj).__name__, str(oid)), None)

    def rollback(self):
        self._pending = []
        self.rolled_back += 1

    def close(self):
        pass

    @staticmethod
    def _assign(objs):
        for obj in objs:
            if getattr(obj, "id", None) is None:
                try:
                    obj.id = uuid.uuid4()
                except Exception:
                    pass
            if hasattr(obj, "created_at") and getattr(obj, "created_at", None) is None:
                try:
                    obj.created_at = datetime.now(timezone.utc)
                except Exception:
                    pass


@pytest.fixture
def fake_db():
    return FakeSession()


@pytest.fixture
def fake_user():
    return FakeUser()


@pytest.fixture
def client(fake_db, fake_user):
    """Authenticated client: DB faked + current user stubbed."""
    def _db():
        yield fake_db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def auth_client(fake_db):
    """Client that exercises the REAL auth dependency (no current-user override)."""
    def _db():
        yield fake_db

    app.dependency_overrides[get_db] = _db
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()
