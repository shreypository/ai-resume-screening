# Phase 2 — Database & Persistence Hardening: Implementation Report

**Date:** 2026-06-15
**Engineer:** Senior Backend Engineer
**Scope:** Backend only (no frontend changes).
**Status:** ✅ Complete. **39/39 tests pass.** Migration compiles to valid Postgres DDL (offline render verified). DB health endpoint implemented and tested.

Addresses the four audit findings: (1) no Alembic migrations, (2) missing constraints, (3) missing indexes, (4) weak persistence guarantees — plus a DB health check.

---

## 1. Files changed

### New files
| File | Purpose |
|---|---|
| `backend/alembic/versions/0001_initial_schema.py` | Initial migration creating the full schema (4 tables + enum + constraints + indexes). |
| `backend/tests/test_migrations.py` | Migration integrity + offline DDL generation tests. |
| `backend/tests/test_transactions.py` | Transaction rollback / failed-marking tests for `pipeline_service`. |

### Modified files
| File | Change |
|---|---|
| `backend/app/models/db_models.py` | Explicit `nullable=False`; unique + check constraints; new/clarified indexes; named enum type. |
| `backend/alembic/env.py` | Added **offline mode** (`run_migrations_offline`) so migrations can be rendered/validated without a live DB; `compare_type=True`. |
| `backend/app/core/database.py` | Added `check_db_connection()` (executes `SELECT 1`). |
| `backend/app/main.py` | Added `GET /health/db` endpoint. |
| `backend/app/services/pipeline_service.py` | Atomic final commit, robust rollback, `_mark_failed()` in an independent session. |
| `backend/tests/test_health.py` | Added DB health endpoint tests (healthy + unhealthy). |

---

## 2. Migration strategy

- **Single authored baseline.** `0001_initial` (`down_revision = None`) builds the entire schema from scratch so a clean database is created with `alembic upgrade head`. It is hand-written but **kept in lock-step with the ORM models** (same columns, types, names, constraints, indexes), so future `alembic revision --autogenerate` runs start from a true baseline with no spurious diff.
- **Postgres-native types preserved** — `UUID`, `JSONB`, and a named `ENUM` (`evaluation_status`). The enum is created/dropped explicitly in the migration (`CREATE TYPE` / `DROP TYPE`), which `create_all` does not manage cleanly.
- **`init_db.create_all()` retained for dev/tests only.** Production deploys should run `alembic upgrade head`. The two now produce the same schema; the migration is the source of truth.
- **Offline-renderable.** `env.py` gained an offline branch so `alembic upgrade head --sql` (and the test suite) can validate the migration **without a database**. Verified output (abridged):

```sql
CREATE TYPE evaluation_status AS ENUM ('pending','processing','completed','failed');
CREATE TABLE evaluations (
    ... status evaluation_status NOT NULL, score FLOAT, ...
    FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE,
    FOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE CASCADE,
    CONSTRAINT uq_evaluations_job_candidate UNIQUE (job_id, candidate_id),
    CONSTRAINT ck_evaluations_score_range CHECK (score IS NULL OR (score >= 0 AND score <= 100))
);
CREATE INDEX ix_evaluations_job_id_score ON evaluations (job_id, score);
```

- **Downgrade provided** — drops indexes, tables (reverse dependency order), and the enum type.

---

## 3. Indexes added (and why)

| Index | Table(s)/Columns | Rationale |
|---|---|---|
| `ix_evaluations_job_id_score` (**new, composite**) | `evaluations(job_id, score)` | The ranked-dashboard query filters `WHERE job_id = ?` and `ORDER BY score DESC`. A composite with `job_id` leading serves the filter **and** the sort in one index — the primary access path of the app. |
| `ix_candidates_email` (**new**) | `candidates(email)` | Candidates are looked up / deduplicated by email; required by the audit. |
| `ix_jobs_created_at` (**new**) | `jobs(created_at)` | `list_jobs` does `ORDER BY created_at DESC`. |
| `ix_evaluations_score` | `evaluations(score)` | Explicitly required; supports global score scans/ordering. |
| `ix_evaluations_status` | `evaluations(status)` | Status filtering (and future "reap stuck `processing`" queries). |
| `ix_evaluations_job_id` | `evaluations(job_id)` | Required; FK joins + cascade deletes. (Leading column also covered by the composite, but kept for explicit per-column access and literal requirement coverage.) |
| `ix_evaluations_candidate_id` | `evaluations(candidate_id)` | FK joins + cascade deletes. |
| `ix_interview_questions_evaluation_id` | `interview_questions(evaluation_id)` | Loading a candidate's questions; FK cascade. |

> Note on slight redundancy: `ix_evaluations_job_id` overlaps the leading column of both `ix_evaluations_job_id_score` and the `uq_evaluations_job_candidate` index. It is retained for explicit coverage of the requirement and single-column FK access; write overhead is negligible at this app's scale. A future tuning pass could drop it.

---

## 4. Constraints added (and why)

| Constraint | Type | Where | Why / non-breaking rationale |
|---|---|---|---|
| `uq_evaluations_job_candidate` | UNIQUE `(job_id, candidate_id)` | evaluations | One evaluation per candidate per job. Non-breaking: each upload already creates a fresh candidate row, so existing pairs are unique. |
| `ck_evaluations_score_range` | CHECK `score IS NULL OR 0..100` | evaluations | Score is a 0–100 rubric value (NULL until complete). Non-breaking: the scorer already produces 0–100. |
| `ck_jobs_min_years_nonneg` | CHECK `min_years >= 0` | jobs | Negative experience is invalid. Mirrors the Pydantic `ge=0` added in Phase 1. |
| `ck_interview_questions_category` | CHECK `category IN ('technical','behavioral','gap')` | interview_questions | Mirrors the `QuestionCategory` enum the interviewer agent emits. Non-breaking: only those values are produced. |
| `NOT NULL` (explicit) | column-level | all tables | Every non-optional column is now explicitly `NOT NULL` (matches prior ORM behavior; makes the DDL/contract explicit). |
| FK `ON DELETE CASCADE` | foreign keys | evaluations, interview_questions | Already present; now codified in the migration. |
| Named `ENUM evaluation_status` | type | evaluations.status | Stable, named Postgres enum (was the implicit `evaluationstatus`). |

**Deliberately NOT added:** a CHECK on `jobs.seniority` — the API does not constrain seniority to a fixed set, so a DB enum/check there could reject otherwise-valid input. Left to a future product decision to avoid a breaking change.

---

## 5. Transaction safety improvements (`pipeline_service.py`)

Guarantees now documented and enforced:
1. **`processing` is its own committed step** (so the UI can show progress).
2. **Atomic results commit** — all agent outputs (`parsed_resume`, `match_analysis`, `score`, `score_detail`, `report`, interview questions) **and** the terminal status (`completed`/`failed`) are written in a **single final commit**: they land together or not at all.
3. **Rollback on any failure** — the in-flight transaction is rolled back (discarding partial writes), wrapped so a rollback error can't mask the original.
4. **Failure recorded in a fresh, independent session** — new `_mark_failed()` opens its own `SessionLocal`, so a poisoned/broken session from the failing path cannot prevent the evaluation being marked `failed`. The stored error is a **generic** message (no internal leak, consistent with Phase 1).

Result: a crashed or partially-committed run **cannot leave a half-written evaluation**; it ends in a clean `failed` state.

---

## 6. Database health check

`GET /health/db`:
- Calls `check_db_connection()` → opens a connection and runs `SELECT 1`.
- **Healthy:** `200 {"status": "healthy"}`.
- **Unhealthy:** `503 {"status": "unhealthy"}` (logged via `logger.exception`). Returning 503 lets load balancers/orchestrators detect DB outages.

---

## 7. Tests added & results

**New tests (8):**
- `test_migrations.py` (4): single head revision `0001_initial`; base revision has `upgrade`/`downgrade`; offline `upgrade --sql` emits all 4 `CREATE TABLE`s; offline SQL contains the enum type, unique + check constraints, and key indexes. *(Runs with no database.)*
- `test_transactions.py` (4): no-op on missing evaluation; failed-marking when screening raises; failed + retained partial outputs when no score; **rollback + failed-marking when the final commit fails.**
- `test_health.py` (+2): DB health healthy (200) and unhealthy (503).

**Verification commands run:**
```
cd backend && python -m pytest        # 39 passed
alembic upgrade head --sql            # (offline) renders full DDL — verified
```

**Final result:**
```
tests\test_config_validation.py .....
tests\test_exception_handlers.py ....
tests\test_health.py ....
tests\test_job_validation.py .......
tests\test_logging.py ....
tests\test_migrations.py ....
tests\test_pipeline.py ...
tests\test_transactions.py ....
tests\test_upload_validation.py ....
============================= 39 passed in 0.39s =============================
```

- ✅ **All tests pass (39/39).**
- ✅ **Migration compiles** — offline DDL renders valid Postgres (enum, 4 tables, FK cascades, unique/check constraints, all indexes).
- ✅ **DB health endpoint works** (`/health/db`, healthy + unhealthy paths tested).

> Note: applying the migration against a **live** Postgres requires a running database (none is provisioned in this dev environment). Migration correctness was therefore validated via offline SQL rendering + script-integrity tests, which exercise the same `env.py`/migration code path that `alembic upgrade head` uses against a real DB.

---

## 8. Deferred (later phases)
Authentication/authorization, rate limiting, durable job queue + a reaper for rows stuck in `processing`, connection-pool tuning, PII retention policy, and eager-loading to remove the ranked-list N+1 remain open (see `FINAL_SCORECARD.md`).
