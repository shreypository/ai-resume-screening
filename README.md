# AI Resume Screening & Interview Assistant

An agentic recruitment platform. Recruiters post a job, upload candidate resumes,
and a **multi-agent LangGraph pipeline** parses each resume, matches it against the
job, scores it on a transparent rubric, generates tailored interview questions, and
writes a recommendation. Candidates surface in a ranked dashboard.

**Stack:** Python · FastAPI · LangChain + LangGraph · PostgreSQL · React

> See [`ARCHITECTURE.md`](./ARCHITECTURE.md) for the full agent workflow and data model.

## The five agents

| # | Agent | Input → Output |
|---|-------|----------------|
| 1 | **Parser** | raw resume text → structured profile (skills, experience, education, years) |
| 2 | **Matcher** | profile + job → matched/missing/transferable skills, relevance, fit |
| 3 | **Scorer** | match analysis → weighted 0–100 score (skills 40 / exp 30 / seniority 20 / edu 10) |
| 4 | **Interviewer** | strengths + gaps → 6 tailored questions (technical / behavioral / gap) |
| 5 | **Reporter** | everything → recruiter summary + advance / hold / reject |

The scorer's *weighting* is deterministic Python so the overall number is auditable;
the LLM only rates each dimension.

## Quick start (Docker)

```bash
cp backend/.env.example backend/.env   # add your ANTHROPIC_API_KEY
docker compose up --build
```

- API → http://localhost:8000  (docs at `/docs`)
- Web → http://localhost:5173

## Local dev (without Docker)

**Backend**
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                  # set DATABASE_URL + ANTHROPIC_API_KEY
python -m app.init_db                 # create tables (or: alembic upgrade head)
uvicorn app.main:app --reload
```

**Frontend**
```bash
cd frontend
npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

## API

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/jobs` | create a job |
| `GET`  | `/jobs` | list jobs |
| `POST` | `/jobs/{id}/candidates` | upload a resume (multipart) → starts pipeline, returns `202` |
| `GET`  | `/jobs/{id}/evaluations` | candidates ranked by score |
| `GET`  | `/evaluations/{id}` | full drill-down for one candidate |

The upload endpoint returns immediately; screening runs as a background task and
the evaluation moves `pending → processing → completed` (the dashboard polls).

## Tests

```bash
cd backend && pytest
```

Tests exercise the LangGraph wiring and the deterministic scorer with a fake LLM —
no API key or network needed.

## Project layout

```
ai-resume-screening/
├── ARCHITECTURE.md          full workflow + data model
├── docker-compose.yml       db + api + web
├── backend/
│   ├── app/
│   │   ├── main.py          FastAPI app
│   │   ├── agents/          ← the agentic pipeline
│   │   │   ├── parser_agent.py
│   │   │   ├── matcher_agent.py
│   │   │   ├── scorer_agent.py
│   │   │   ├── interviewer_agent.py
│   │   │   ├── reporter_agent.py
│   │   │   ├── orchestrator.py   LangGraph wiring
│   │   │   └── state.py
│   │   ├── api/             jobs, candidates, evaluations routes
│   │   ├── services/        resume_extractor, pipeline_service
│   │   ├── models/          SQLAlchemy tables
│   │   ├── schemas/         agent_io (agent contracts) + api models
│   │   └── core/            config, database, llm factory
│   └── tests/
└── frontend/
    └── src/
        ├── pages/JobView.jsx
        ├── components/{JobForm,EvaluationDetail}.jsx
        └── api/client.js
```

## Production notes (next steps)
- Swap the FastAPI BackgroundTask for **Celery/RQ** — `run_evaluation` works unchanged.
- Store resume files in **S3/R2** instead of just the filename.
- Add **LangSmith** tracing (set `LANGCHAIN_TRACING_V2=true`) to inspect each agent run.
- Add auth (recruiters/orgs) and rate limiting before exposing publicly.
