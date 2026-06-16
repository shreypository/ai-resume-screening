# DATABASE AUDIT

**Scope:** `models/db_models.py`, `core/database.py`, `alembic/`
**Date:** 2026-06-15
**Verdict:** The schema design is good — proper UUID PKs, JSONB for rich payloads, indexed FKs, an indexed scalar `score` for ranking, cascade deletes, server-side timestamps. The fatal issue is **operational, not structural: there are zero Alembic migrations**, so there is no managed path to create or evolve the schema in production. A few missing constraints/indexes round it out.

---

## Models & columns — GOOD

| Table | Notes |
|---|---|
| `jobs` | `id uuid PK`, `title`, `description`, `required_skills JSONB`, `min_years int`, `seniority str`, `created_at`. Clean. |
| `candidates` | `id uuid PK`, `full_name`, `email`, `resume_url`, `raw_text`, `created_at`. Strings default `""`. |
| `evaluations` | `id uuid PK`, `job_id FK`, `candidate_id FK`, `status enum`, `score float (nullable, indexed)`, `parsed_resume/match_analysis/score_detail/report JSONB`, `error text`, `created_at`, `updated_at` (onupdate). Well modeled. |
| `interview_questions` | `id uuid PK`, `evaluation_id FK`, `category`, `question`, `rationale`, `what_good_looks_like`. |

- SQLAlchemy 2.0 `Mapped[]` typing throughout — modern and correct.
- `EvaluationStatus` modeled as a native PostgreSQL `ENUM` via `Enum(EvaluationStatus)`.

## Relationships — GOOD

- `Job 1—N Evaluation`, `Candidate 1—N Evaluation`, `Evaluation 1—N InterviewQuestionRow`.
- `back_populates` on both sides; `cascade="all, delete-orphan"` on parent collections; `ondelete="CASCADE"` on FK columns (both ORM-level and DB-level cascade — consistent). ✅
- **Lazy-loading caveat:** `evaluations.py` reads `ev.candidate.full_name` per row in a loop → **N+1 query** on the ranked-list endpoint. Add `joinedload(Evaluation.candidate)`. Same for `ev.questions` in the detail endpoint (1 extra query, acceptable).

## Indexes — DECENT

Present: `evaluations.job_id`, `evaluations.candidate_id`, `evaluations.status`, `evaluations.score`, `interview_questions.evaluation_id`.

Missing / recommended:
- **Composite `(job_id, score DESC)`** on `evaluations` — the ranked-list query filters by `job_id` and orders by `score DESC NULLS LAST`. A composite index serves it far better than two single-column indexes.
- `candidates.email` — no index; fine now (no lookup by email) but likely needed later.
- `jobs.created_at` — `list_jobs` orders by `created_at DESC` with no index (small table, low priority).

## Constraints — WEAK SPOTS

- **No unique constraint on `evaluations(job_id, candidate_id)`** — the same candidate can be evaluated against the same job multiple times. Each upload also creates a brand-new `candidate` row (no dedup by email), so duplicate people accumulate silently. Whether that's intended is a product decision, but it's unconstrained today.
- **No `CHECK` on `score`** (0–100) at the DB level — relies entirely on app logic.
- **No `NOT NULL` enforcement intent mismatch:** many string columns default to `""` rather than being nullable — reasonable, but `candidates.full_name`/`email` being `""` means "unknown" is conflated with "empty."
- `seniority` is a free `String(50)` with an app default `"mid"` — no enum/check, so any value persists (frontend constrains it, API does not).

## Alembic migrations — CRITICAL FAILURE

- `alembic.ini`, `alembic/env.py`, and `script.py.mako` are all present and correctly wired (`target_metadata = Base.metadata`, URL from settings, autogenerate-ready).
- **`alembic/versions/` is EMPTY.** There is not a single migration revision. Consequences:
  - `alembic upgrade head` does nothing — the README's documented production path **does not create the schema**.
  - The only working schema-creation is `init_db.create_all()`, invoked in `docker-compose`. `create_all` **cannot evolve** an existing schema (no ALTERs), so the first model change in production has no migration path and no rollback.
  - Native PG `ENUM` types are especially painful to evolve without migrations.
- `env.py` calls `run_migrations_online()` at import and has **no offline mode** branch — minor, but non-standard.

## Other observations

- `score_detail` column exists in the model but is **omitted from the ARCHITECTURE.md data-model diagram** (which lists only `parsed_resume`, `match_analysis`, `report`) — doc drift.
- `raw_text` (full resume text) is stored in `candidates` indefinitely with no retention policy — PII implications (see SECURITY_AUDIT.md).
- `engine = create_engine(..., pool_pre_ping=True)` — good. But default pool size; no tuning for the threadpool-driven background tasks. Under load, background tasks + request handlers can exhaust the default pool (5+10). Set explicit `pool_size`/`max_overflow`.

---

## Database priorities
1. **Generate an initial Alembic migration** and switch deploy to `alembic upgrade head`; retire `create_all` (or restrict to tests). — *blocking for production*
2. Add composite index `evaluations(job_id, score DESC)`; fix the N+1 with eager loading.
3. Decide on and enforce a uniqueness/dedup policy for candidates/evaluations.
4. Add a `CHECK (score BETWEEN 0 AND 100)` and tune the connection pool.
5. Add a PII retention policy for `candidates.raw_text`.
