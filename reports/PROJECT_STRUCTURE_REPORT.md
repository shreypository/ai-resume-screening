# PROJECT STRUCTURE REPORT

**Scope:** Entire repository (`D:\AI_RESUME_SCREENING`)
**Date:** 2026-06-15
**Verdict:** Structure is clean, consistent, and well-organized for a prototype. The layering is genuinely good. The structural defects are *omissions* (no migrations, no production frontend artifact, no CI) rather than *messes*.

---

## 1. Folder structure consistency — GOOD

```
AI_RESUME_SCREENING/
├── ARCHITECTURE.md / README.md          accurate, high quality
├── docker-compose.yml
├── backend/
│   ├── alembic/ (env.py, script.py.mako, versions/<EMPTY>)
│   ├── app/
│   │   ├── agents/   parser, matcher, scorer, interviewer, reporter, orchestrator, state
│   │   ├── api/      jobs, candidates, evaluations
│   │   ├── core/     config, database, llm
│   │   ├── models/   db_models
│   │   ├── schemas/  agent_io, api
│   │   ├── services/ pipeline_service, resume_extractor
│   │   ├── init_db.py, main.py
│   └── tests/ test_pipeline.py
└── frontend/src/  App, main, pages/, components/, api/, styles/
```

The declared layering (api → services → agents → core/models/schemas) is respected. No layering violations were found: `api/` never imports `agents/` directly, agents never import providers directly (they go through `core/llm.py`). This is above average discipline.

## 2. Missing files — SEVERAL, some critical

| Missing | Severity | Impact |
|---|---|---|
| **`backend/alembic/versions/*` (empty dir)** | **CRITICAL** | No migration scripts exist. `alembic upgrade head` is a no-op. The README/architecture claim Alembic is the production path, but the schema only exists via `Base.metadata.create_all()`. There is **no migration history at all**. |
| `backend/.dockerignore` | HIGH | `COPY . .` in the backend Dockerfile will copy a local `.env` (secrets) and `__pycache__`/`.venv` into the image. |
| `frontend/.dockerignore` | MED | `node_modules` copied into build context unnecessarily; slow builds. |
| `frontend/nginx.conf` / prod serve config | HIGH | Frontend container runs the Vite **dev server** — there is no production build/serving path. |
| `LICENSE` | LOW | Absent. |
| CI config (`.github/workflows`) | MED | No automated test/lint/build gating. |
| `pyproject.toml` / linter config (ruff/black/mypy) | MED | Code uses `# noqa: BLE001` comments implying ruff is expected, but no config is checked in. |
| `frontend` lockfile (`package-lock.json`) | MED | Not present → non-reproducible installs; `npm install` (not `npm ci`) in Dockerfile. |
| `backend` test config (`pytest.ini`/`conftest.py`) | LOW | Tests rely on import path `app.*`; works only if run from `backend/`. No `conftest.py` to set rootdir. |

## 3. Dead files — NONE significant

- `init_db.py` is **not** dead — it is the actual schema-creation path used by `docker-compose.yml` (`python -m app.init_db`).
- `alembic/` is effectively dead weight today (configured but unused, no versions), but it's scaffolding, not garbage.
- Empty `__init__.py` files (`api`, `agents`, `models`, `schemas`, `services`) are correct package markers.

## 4. Duplicate functionality — MINOR

- **Two schema-creation paths:** `init_db.create_all()` AND Alembic. They will drift. Pick one (Alembic for anything beyond a demo) and delete or clearly mark the other "dev only."
- `agent_io.py` Pydantic models double as both agent contracts *and* the JSONB payloads returned by the API. This is intentional reuse (documented), not accidental duplication — but it couples the LLM output schema to the public API response shape, which is a latent risk if you ever want to evolve them independently.

## 5. Circular dependencies — NONE

Import graph is a clean DAG:
`main → api → {services, schemas, core, models}`; `services → agents → {core, schemas}`; `models → core.database`. No cycles. `from __future__ import annotations` is used appropriately where forward refs appear.

## 6. Import issues — MINOR

- `app/api/evaluations.py` imports `EvaluationStatus` but never uses it — dead import.
- `alembic/env.py` and `init_db.py` both import `db_models` purely for table registration side-effects (`# noqa: F401`) — correct and intentional.
- All imports are absolute (`app.*`); no relative-import fragility. Good.
- Tests import internal modules (`app.agents.X as X_mod`) and call `orchestrator._build_graph()` (a private function) — tight coupling to internals, acceptable for white-box testing but brittle.

---

## Structural priorities
1. **Create an initial Alembic migration** (or delete the Alembic scaffolding and own `create_all` honestly). The current half-state is the worst of both worlds.
2. **Add `.dockerignore` to both services** before any image is built (secret-leak risk).
3. **Add a production frontend build** (Dockerfile multi-stage → nginx). The current image cannot go to production.
4. Add a lockfile + `npm ci`, and a `conftest.py`/`pytest.ini`.
5. Remove the unused `EvaluationStatus` import in `evaluations.py`.
