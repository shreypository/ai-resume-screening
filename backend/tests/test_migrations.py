"""Migration integrity + offline DDL generation (no live database required)."""
import contextlib
import io
import os

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND = os.path.dirname(os.path.dirname(__file__))


def _cfg() -> Config:
    # Build a Config that does NOT read alembic.ini (so we don't reconfigure
    # logging via fileConfig). A dummy URL is enough for offline rendering.
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(BACKEND, "alembic"))
    cfg.set_main_option("sqlalchemy.url", "postgresql+psycopg://u:p@localhost/db")
    return cfg


def test_single_head_revision():
    script = ScriptDirectory.from_config(_cfg())
    heads = script.get_heads()
    assert list(heads) == ["0005_phase7"]


def test_revisions_have_upgrade_and_downgrade():
    script = ScriptDirectory.from_config(_cfg())
    base = script.get_revision("0001_initial")
    assert base.down_revision is None  # it is the base revision
    chain = ["0001_initial", "0002_users_and_ownership", "0003_chat_messages",
             "0004_shortlists", "0005_phase7"]
    for child, parent in zip(chain[1:], chain[:-1]):
        rev = script.get_revision(child)
        assert rev.down_revision == parent
    for name in chain:
        rev = script.get_revision(name)
        assert callable(rev.module.upgrade)
        assert callable(rev.module.downgrade)


def test_offline_upgrade_emits_all_tables():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        command.upgrade(_cfg(), "head", sql=True)
    sql = buf.getvalue().lower()

    for table in ("jobs", "candidates", "evaluations", "interview_questions",
                  "users", "chat_messages", "shortlists", "audit_logs"):
        assert f"create table {table}" in sql, f"missing CREATE TABLE for {table}"


def test_offline_upgrade_emits_user_and_ownership():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        command.upgrade(_cfg(), "head", sql=True)
    sql = buf.getvalue().lower()

    assert "create unique index ix_users_email" in sql
    assert "owner_id" in sql
    assert "ix_jobs_owner_id" in sql


def test_offline_upgrade_emits_constraints_and_indexes():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        command.upgrade(_cfg(), "head", sql=True)
    sql = buf.getvalue().lower()

    # enum type, unique + check constraints, key indexes
    assert "create type evaluation_status" in sql
    assert "uq_evaluations_job_candidate" in sql
    assert "ck_evaluations_score_range" in sql
    assert "ck_jobs_min_years_nonneg" in sql
    assert "ix_evaluations_job_id_score" in sql
    assert "ix_candidates_email" in sql
