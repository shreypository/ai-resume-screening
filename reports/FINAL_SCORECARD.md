# FINAL SCORECARD — Production Readiness Due Diligence

**Project:** AI Resume Screening & Interview Assistant
**Reviewer:** Senior Staff Engineer (technical due diligence, pre-launch)
**Date:** 2026-06-15
**Bottom line:** This is an **excellent prototype / strong technical demo** with genuinely clean architecture and an elegant agent design — but it is **not production-ready**. The blocking gaps are operational and security-related, not architectural: no authentication, no database migrations, a dev-server frontend, no logging, and no LLM retry/observability. Estimated **4–6 focused engineering weeks** to reach a defensible production launch.

---

## Scores

| Category | Score | One-line justification |
|---|---|---|
| **Architecture** | **7.5 / 10** | Clean layering, no circular deps, elegant LangGraph agent design with deterministic scoring. Loses points for in-process background tasks and doc/impl drift (parallel-vs-linear graph, missing `score_detail` in diagram). |
| **Backend** | **6 / 10** | Idiomatic FastAPI/SQLAlchemy 2.0/Pydantic v2, complete (no stubs/TODOs). But **zero logging**, no startup config validation, upload-buffering DoS, raw-exception leakage, no pagination. |
| **Frontend** | **5 / 10** | Correct core flow, clean components, good defensive guards. But no router, primitive error handling (`alert`), **polling that never stops**, no prod build path, no tests. |
| **Database** | **6 / 10** | Solid schema (UUID PKs, JSONB, indexed FKs/score, cascades). **Killed by zero Alembic migrations** + missing composite index + N+1 in ranking query. |
| **Security** | **2 / 10** | 🔴 **No auth, no authorization (IDOR), no rate limiting.** Prompt injection, upload DoS, PII with no retention, secret-leak risk via missing `.dockerignore`. SQLi/XSS well-handled (the only bright spots). |
| **Production Readiness** | **3 / 10** | Boots locally, but frontend ships the dev server, schema via `create_all`, single worker + non-durable tasks, no observability/TLS/healthcheck/restart policy. |

**Weighted overall: ~4.5 / 10** — "impressive build, do not launch yet."

---

## What's genuinely good (don't lose it)
- Disciplined layering (api → services → agents → core/models/schemas); no circular dependencies.
- The agent pipeline: focused nodes, Pydantic-structured outputs, **deterministic scoring weights in Python** (auditable), graceful per-node failure isolation, fakeable LLMs for testing.
- Modern stack used correctly: SQLAlchemy 2.0 `Mapped[]`, Pydantic v2, `pydantic-settings`, JSONB for rich payloads, indexed scalar score for ranking.
- Honest, accurate documentation (README/ARCHITECTURE) that mostly matches the code.
- Clean API contract — frontend/backend agree on every route, payload, and field.

---

# TOP 20 ISSUES TO FIX FIRST (ranked by impact)

| # | Severity | Area | Issue | Where |
|---|---|---|---|---|
| 1 | 🔴 Blocker | Security | **No authentication** — entire API anonymous; anyone can read all candidate PII and burn LLM budget. | all routes (S1) |
| 2 | 🔴 Blocker | Security | **No authorization / IDOR** — any `GET /evaluations/{id}` returns any candidate's full assessment; no tenant scoping. | `api/evaluations.py` (S2) |
| 3 | 🔴 Blocker | DB/Deploy | **Zero Alembic migrations** (`versions/` empty); schema only via `create_all` → no prod evolution/rollback path. | `alembic/versions/`, `init_db.py` (D2) |
| 4 | 🔴 Blocker | Deploy | **Frontend runs the Vite dev server** in its container; no production build/serve. | `frontend/Dockerfile` (D1) |
| 5 | 🔴 High | Security | **No rate limiting / quota** → financial DoS via unauthenticated upload loop (5 LLM calls each). | `api/candidates.py` (S3) |
| 6 | 🔴 High | Security | **Upload read into memory before size check** → memory-exhaustion DoS. | `api/candidates.py:30` (S4/B1) |
| 7 | 🔴 High | Backend | **No logging anywhere** — failures vanish into a DB string; prod is undebuggable. | whole backend (B2) |
| 8 | 🔴 High | Security | **Secret-leak risk: no `.dockerignore`** + `COPY . .` bakes local `.env`/keys into images. | both Dockerfiles (S8/D3) |
| 9 | 🟠 High | Agents | **No LLM retries or timeouts** — a single transient 429/503 fails the whole evaluation; a hung call hangs a worker. | all agent nodes (Agent§retry) |
| 10 | 🟠 High | Security | **Prompt injection** — resume text injected unescaped into prompts can inflate its own score/recommendation. | `parser_agent.py` + downstream (S5) |
| 11 | 🟠 High | Deploy | **Single worker + in-process background tasks**, non-durable: restart loses in-flight runs; rows stuck `processing` with no reaper. | `pipeline_service.py`, compose (D4/B4) |
| 12 | 🟠 Med | Backend | **No startup validation of API key** → app boots green, every evaluation fails silently at runtime. | `core/config.py` (B3) |
| 13 | 🟠 Med | Security | **Raw exception text leaked** to clients and persisted in `ev.error`. | `evaluations.py`, `candidates.py`, `pipeline_service.py` (S7/B5) |
| 14 | 🟠 Med | Frontend | **Polling never stops** — 3s `setInterval` runs forever regardless of status; wasted browser+API load. | `JobView.jsx` (FE§polling) |
| 15 | 🟠 Med | DB | **N+1 query** in ranked list (`ev.candidate` per row) + **missing composite index** `(job_id, score DESC)`. | `evaluations.py`, models (DB§indexes) |
| 16 | 🟠 Med | Testing | **~10–15% effective coverage** — no API, persistence, extractor, or failure-path tests despite `httpx` installed. | `tests/` (Test audit) |
| 17 | 🟡 Med | Security | **PII retention/erasure absent** — resume text + AI judgments stored indefinitely; GDPR/automated-decision exposure. | `candidates` table (S10) |
| 18 | 🟡 Med | Agents | **`errors` state has no reducer** → multi-node failures overwrite, losing all but the last error. | `state.py` (Agent§state) |
| 19 | 🟡 Med | Backend | **No pagination** on `GET /jobs` and `/evaluations` → unbounded responses as data grows. | `jobs.py`, `evaluations.py` (B6) |
| 20 | 🟡 Low | Deploy | **No API healthcheck, restart policy, resource limits, or TLS/reverse proxy.** | `docker-compose.yml` (D5) |

---

## Recommended sequencing
- **Phase 1 (launch blockers, ~2 wks):** #1–4, #8 — auth/authz, migrations, prod frontend, secret hygiene.
- **Phase 2 (hardening, ~2 wks):** #5–13 — rate limiting, upload safety, logging, retries/timeouts, prompt-injection, durable queue, fail-fast config, stop leaking errors.
- **Phase 3 (quality/scale, ~1–2 wks):** #14–20 — polling fix, query perf, test coverage, PII policy, pagination, ops resilience.

**Recommendation: do not launch publicly until Phase 1 + the security items of Phase 2 are complete.** The foundation is strong enough that this is a fixable, well-scoped path — not a rewrite.
