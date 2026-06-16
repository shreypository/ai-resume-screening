"""Authorization: authentication required + ownership enforcement (anti-IDOR)."""
import uuid

from app.core.security import create_access_token
from tests.conftest import FakeJob, FakeUser


class FakeEvalWithJob:
    """Evaluation whose parent job carries the owner_id used for the check."""

    def __init__(self, owner_id, eid=None):
        self.id = eid or uuid.uuid4()
        self.job = FakeJob(owner_id=owner_id)
        self.candidate_id = uuid.uuid4()
        self.status = type("S", (), {"value": "completed"})()
        self.score = 80.0
        self.parsed_resume = None
        self.match_analysis = None
        self.score_detail = None
        self.report = None
        self.questions = []
        self.error = None
        self.candidate = type("C", (), {"full_name": "X", "email": "x@x.com", "resume_url": ""})()


def _auth(uid):
    return {"Authorization": f"Bearer {create_access_token(uid)}"}


# ---- authentication required ----
def test_jobs_require_authentication(auth_client):
    r = auth_client.get(f"/jobs/{uuid.uuid4()}")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


def test_invalid_token_rejected(auth_client):
    r = auth_client.get(f"/jobs/{uuid.uuid4()}",
                        headers={"Authorization": "Bearer not.a.valid.token"})
    assert r.status_code == 401


def test_inactive_user_rejected(auth_client, fake_db):
    uid = uuid.uuid4()
    fake_db.store[("User", str(uid))] = FakeUser(id=uid, is_active=False)
    r = auth_client.get(f"/jobs/{uuid.uuid4()}", headers=_auth(uid))
    assert r.status_code == 401


# ---- ownership: jobs ----
def test_owner_can_read_own_job(auth_client, fake_db):
    uid = uuid.uuid4()
    jid = uuid.uuid4()
    fake_db.store[("User", str(uid))] = FakeUser(id=uid)
    fake_db.store[("Job", str(jid))] = FakeJob(owner_id=uid, id=jid)
    r = auth_client.get(f"/jobs/{jid}", headers=_auth(uid))
    assert r.status_code == 200


def test_idor_other_users_job_is_404(auth_client, fake_db):
    uid = uuid.uuid4()
    other = uuid.uuid4()
    jid = uuid.uuid4()
    fake_db.store[("User", str(uid))] = FakeUser(id=uid)
    fake_db.store[("Job", str(jid))] = FakeJob(owner_id=other, id=jid)
    r = auth_client.get(f"/jobs/{jid}", headers=_auth(uid))
    # 404 (not 403): existence of another user's job is not disclosed.
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"


# ---- ownership: evaluations ----
def test_idor_other_users_evaluation_is_404(auth_client, fake_db):
    uid = uuid.uuid4()
    other = uuid.uuid4()
    eid = uuid.uuid4()
    fake_db.store[("User", str(uid))] = FakeUser(id=uid)
    fake_db.store[("Evaluation", str(eid))] = FakeEvalWithJob(owner_id=other, eid=eid)
    r = auth_client.get(f"/evaluations/{eid}", headers=_auth(uid))
    assert r.status_code == 404


def test_owner_can_read_own_evaluation(auth_client, fake_db):
    uid = uuid.uuid4()
    eid = uuid.uuid4()
    fake_db.store[("User", str(uid))] = FakeUser(id=uid)
    fake_db.store[("Evaluation", str(eid))] = FakeEvalWithJob(owner_id=uid, eid=eid)
    r = auth_client.get(f"/evaluations/{eid}", headers=_auth(uid))
    assert r.status_code == 200
    assert r.json()["score"] == 80.0


# ---- ownership: upload ----
def test_cannot_upload_to_other_users_job(auth_client, fake_db):
    uid = uuid.uuid4()
    other = uuid.uuid4()
    jid = uuid.uuid4()
    fake_db.store[("User", str(uid))] = FakeUser(id=uid)
    fake_db.store[("Job", str(jid))] = FakeJob(owner_id=other, id=jid)
    r = auth_client.post(
        f"/jobs/{jid}/candidates",
        headers=_auth(uid),
        files={"file": ("resume.pdf", b"%PDF-1.4 hi", "application/pdf")},
    )
    assert r.status_code == 404
