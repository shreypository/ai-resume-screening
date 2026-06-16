# BACKEND AUDIT

**Scope:** `backend/app`
**Date:** 2026-06-15
**Verdict:** Architecturally clean and idiomatic FastAPI/SQLAlchemy 2.0/Pydantic v2. The code is readable and the layering is disciplined. However it is a **prototype dressed as production**: zero logging, no auth, no input validation depth, fragile background-task durability, and no startup configuration validation. Several real bugs and many production gaps.

---

## FastAPI architecture — GOOD (with gaps)

- Clean app factory-ish setup in `main.py`; three routers registered; `/health` endpoint present.
- Thin routes, work pushed to services — correct separation.
- **Gap:** No global exception handler. Unhandled errors return default 500s with no structured body and no log line.
- **Gap:** No request ID / correlation ID, no middleware for logging or timing.
- **Gap:** No API versioning (`/v1`). Routes are mounted at root.
- **Gap:** OpenAPI metadata is set but no `responses=` documentation, no examples.

## Route registration — GOOD

- `jobs` (`/jobs`), `candidates` (`/jobs/{job_id}/candidates`), `evaluations` (`/jobs/{job_id}/evaluations`, `/evaluations/{id}`) all register cleanly.
- Status codes are correct and deliberate: `201` create job, `202` accepted upload, `404` not found, `413` too large, `400/422` extraction failures. This is better than most.
- **Minor:** `evaluations.py` router has no `prefix`; paths are spelled out per-route. Works, but inconsistent with the other two routers.

## Dependency injection — GOOD

- `Depends(get_db)` generator session pattern is correct; session closed in `finally`.
- `get_settings()` is `@lru_cache`'d — good.
- **Issue:** The background task (`run_evaluation`) correctly creates its **own** `SessionLocal()` instead of reusing the request session — this is the right call (the request session is closed when the response returns). Good catch by the author.

## SQLAlchemy models — GOOD

- Modern `Mapped[]` / `mapped_column` typing, `DeclarativeBase`, UUID PKs, JSONB columns, server-side timestamps, cascade deletes, indexed FKs. Genuinely solid. (See DATABASE_AUDIT.md.)

## Pydantic schemas — GOOD (one coupling smell)

- `schemas/api.py` (transport) vs `schemas/agent_io.py` (agent contracts) split is clean.
- `from_attributes=True` used where reading from ORM.
- **Smell:** API detail responses type fields as bare `dict` (`parsed_resume: Optional[dict]`, etc.) — the rich structure is unvalidated/undocumented at the API boundary. Clients get untyped JSON blobs. Consider typed response models.

## Alembic integration — BROKEN IN PRACTICE

- `alembic/env.py` is wired to `Base.metadata` and reads `database_url` from settings — correct setup.
- **But `alembic/versions/` is empty.** There are zero migrations. The documented "production" path (`alembic upgrade head`) does nothing. The actual schema comes from `init_db.create_all()` invoked in `docker-compose`. This is a critical inconsistency between docs and reality. (See DATABASE_AUDIT.md.)

## Service layer design — GOOD

- `pipeline_service.run_evaluation` is well structured: sets `processing`, runs graph, persists each output defensively (`if x is not None`), backfills candidate name/email, replaces interview questions, derives final status from presence of a score. Clean.
- `resume_extractor` is small and focused; lazy imports of pdfplumber/docx.
- **Issue:** `run_evaluation` is a sync `def` run via Starlette's threadpool from `BackgroundTasks`. Acceptable, but **tasks are in-process and non-durable** — a restart/crash loses any in-flight evaluation, leaving rows stuck in `processing` forever with no reaper. (Acknowledged in README as "swap for Celery," but there is no recovery for orphaned `processing` rows.)

## Error handling — WEAK

- Every agent and the service wrap work in broad `except Exception` (`# noqa: BLE001`). Failures are captured but:
  - **No logging anywhere** — failures vanish into a DB `error` string or stdout `print`. Debugging a prod incident would be near-impossible.
  - `ev.error = str(e)` stores raw exception text and **exposes it via the API** (`EvaluationDetail.error`) → information disclosure (see SECURITY_AUDIT.md).
  - `HTTPException(400, str(e))` in upload leaks internal extractor messages to clients.
- The error-aggregation in state uses a list, but LangGraph has no reducer on `errors` (see AGENT_AUDIT.md) so multi-node failures lose all but the last.

## Logging — ABSENT (critical for production)

- `grep` for `logging`/`getLogger`/`logger.` across `backend/app` returns **nothing**. The only diagnostic output is `print("Tables created.")` in `init_db`. There is no structured logging, no log levels, no exception tracebacks captured. This alone disqualifies the service from production operation.

## Configuration management — DECENT

- `pydantic-settings` `BaseSettings` with `.env`, sane defaults, typed fields. Good.
- **Issue:** `anthropic_api_key`/`openai_api_key` default to `""`. There is **no startup validation** that a key is present for the selected provider. The app boots fine, then every evaluation fails at LLM-call time — a silent, late failure. Add a fail-fast check.
- **Issue:** `database_url` defaults to a localhost DSN — a misconfigured prod deploy would silently try localhost.
- `cors_origins: list[str]` is parsed from env as JSON by pydantic-settings; `.env.example` correctly uses `["http://localhost:5173"]`. Works, but undocumented that it must be JSON.
- `llm.py` sets `max_tokens=2000` for Anthropic but **not** for OpenAI — inconsistent token budgeting; large structured outputs could truncate differently per provider.

---

## Bugs / incomplete / placeholders found

| # | Location | Issue | Severity |
|---|---|---|---|
| B1 | `api/candidates.py:30` | `data = await file.read()` reads the **entire** upload into memory **before** the size check on line 32 → memory-exhaustion DoS with a large file. | HIGH |
| B2 | whole backend | **No logging** anywhere. | HIGH |
| B3 | `core/config.py` | No fail-fast validation that the selected provider's API key is set. Evaluations fail silently at runtime. | HIGH |
| B4 | `pipeline_service.py` | In-process background task; no reaper for rows stuck in `processing` after a crash/restart. | HIGH |
| B5 | `api/evaluations.py:42` & `pipeline_service` | Raw exception strings persisted to `ev.error` and returned to clients. | MED |
| B6 | `api/jobs.py`, `evaluations.py` | List endpoints have **no pagination/limit** → unbounded result sets as data grows. | MED |
| B7 | `core/llm.py` | `max_tokens` set for Anthropic only; not OpenAI. | LOW |
| B8 | `api/evaluations.py:8` | Unused import `EvaluationStatus`. | LOW |
| B9 | `pipeline_service.py:74` | `except Exception` then re-fetches `ev`; if the *first* `db.commit()` partially succeeded the rollback semantics are subtle but acceptable. No retry. | LOW |
| B10 | `main.py` | `allow_methods=["*"], allow_headers=["*"]` with `allow_credentials=True` — works only because origins are explicit; fragile if origins ever set to `*`. | LOW |

**No `TODO`/`FIXME`/mock/placeholder logic** was found in backend code (the only "placeholder" hits are HTML input placeholders in the frontend). The implementation is genuinely complete for its scope — the gaps are operational, not stubbed.

---

## Backend priorities
1. Add structured logging + a global exception handler (B2).
2. Stream/limit uploads before reading into memory (B1).
3. Fail-fast on missing API key at startup (B3).
4. Stop leaking raw exceptions to clients/DB (B5).
5. Add a `processing`-row reaper or move to a durable queue (B4).
6. Add pagination to list endpoints (B6).
