# Architecture — AI Resume Screening & Interview Assistant

An agentic recruitment platform. A recruiter creates a job, uploads candidate
resumes, and a multi-agent LangGraph pipeline parses each resume, matches it
against the job, scores it with a transparent rubric, generates tailored
interview questions, and writes a recruiter-facing summary. Results land in a
ranked dashboard.

```
┌──────────────┐     ┌──────────────────────────────┐     ┌──────────────┐
│   React SPA  │────▶│        FastAPI backend        │────▶│  PostgreSQL  │
│ (recruiter   │ HTTP│  REST API + background tasks   │ ORM │   (state)    │
│  dashboard)  │◀────│                                │◀────│              │
└──────────────┘     └───────────────┬───────────────┘     └──────────────┘
                                      │ invokes
                                      ▼
                        ┌───────────────────────────┐
                        │   LangGraph orchestrator   │
                        │   (the agentic workflow)   │
                        └───────────────────────────┘
```

## The agentic workflow

The screening pipeline is a **LangGraph state machine**. One shared `ScreeningState`
object flows through five agent nodes. Each node is a focused LLM call with a
structured (Pydantic-validated) output, so one agent's failure doesn't corrupt
the others and every step is independently testable.

```
                   raw resume text + job description
                                │
                                ▼
        ┌───────────────────────────────────────────────┐
        │  1. PARSER AGENT                               │
        │  raw text → structured profile                 │
        │  (name, contact, skills[], experience[],       │
        │   education[], total_years)                     │
        └───────────────────────────┬───────────────────┘
                                    ▼
        ┌───────────────────────────────────────────────┐
        │  2. MATCHER AGENT                              │
        │  profile + job → match analysis                │
        │  (matched_skills, missing_skills,              │
        │   experience_relevance, seniority_fit, notes)  │
        └───────────────────────────┬───────────────────┘
                                    ▼
        ┌───────────────────────────────────────────────┐
        │  3. SCORER AGENT                               │
        │  match analysis → weighted score 0–100         │
        │  rubric: skills 40 / experience 30 /           │
        │  seniority 20 / education 10  (+ rationale)    │
        └───────────────────────────┬───────────────────┘
                                    ▼
              ┌──────────────────────┴───────────────────┐
              ▼                                          ▼
   ┌──────────────────────┐              ┌──────────────────────────┐
   │ 4. INTERVIEWER AGENT │              │ 5. REPORTER AGENT        │
   │ strengths + gaps →   │              │ everything →             │
   │ tailored questions   │              │ recruiter summary +      │
   │ (technical/behavioral│              │ recommendation           │
   │  /gap-probing)       │              │ (advance / hold / reject)│
   └──────────┬───────────┘              └────────────┬─────────────┘
              └──────────────────┬────────────────────┘
                                 ▼
                          persist Evaluation
                                 │
                                 ▼
                          ranked dashboard
```

### Why a graph and not one big prompt
- **Separation of concerns** — each agent has one job and a small, verifiable schema.
- **Observability** — LangGraph emits a trace per node; you can see exactly where a run went wrong.
- **Partial recovery** — if the interviewer agent fails, parse/match/score are still saved.
- **Swappable models** — the parser can run on a cheap model, the reporter on a stronger one.
- **Deterministic ordering** — score must exist before questions/report run; the graph enforces it.

### State object (`agents/state.py`)
```python
class ScreeningState(TypedDict):
    # inputs
    raw_resume_text: str
    job: dict
    # produced by each node
    parsed_resume:      ParsedResume      | None
    match_analysis:     MatchAnalysis     | None
    score:              ScoreResult       | None
    interview_questions: list[InterviewQuestion] | None
    report:             ScreeningReport   | None
    # bookkeeping
    errors: list[str]
```

## Backend layers

```
api/         HTTP routes — thin, validate input, kick off work, read results
services/    orchestration glue — extract text, run pipeline, persist
agents/      the LangGraph workflow + individual agents
core/        cross-cutting — LLM client factory, scoring weights
models/      SQLAlchemy ORM tables
schemas/     Pydantic request/response + agent output contracts
```

Screening runs as a **FastAPI background task**. The upload endpoint returns
immediately with an `evaluation` row in `status=pending`; the pipeline updates
it to `processing` → `completed` (or `failed`). The frontend polls for status.
In production, swap the background task for a Celery/RQ worker (the
`pipeline_service` interface stays identical).

## Data model (PostgreSQL)

```
jobs ─────────────┐
  id (uuid)       │
  title           │ 1
  description     │
  required_skills │
  min_years       │
  seniority       │
                  │ N
candidates ───────┤        evaluations ──────────────────────┐
  id (uuid)       └──────▶   id (uuid)                        │
  full_name                  job_id        → jobs             │
  email                      candidate_id  → candidates       │
  resume_url                 status        pending|...|failed │
  raw_text                   score         0–100              │
                             parsed_resume  jsonb             │
                             match_analysis jsonb             │
                             report         jsonb             │
                                                              │ 1
                                                              │
                              interview_questions ────────────┘ N
                                id (uuid)
                                evaluation_id → evaluations
                                category  technical|behavioral|gap
                                question
                                rationale
```

JSON agent outputs are stored as `jsonb` so the dashboard can render rich detail
without extra joins, while the scalar `score` column stays indexable for ranking
(`ORDER BY score DESC`).

## Request lifecycle (resume upload → ranked result)

1. `POST /jobs` — recruiter creates a job (skills, min years, seniority).
2. `POST /jobs/{id}/candidates` (multipart) — upload resume PDF/DOCX.
3. Backend extracts text (`services/resume_extractor.py`), creates a `candidate`
   and a `pending` `evaluation`, returns `202` with the evaluation id.
4. Background task runs the LangGraph pipeline and writes results.
5. `GET /jobs/{id}/evaluations` — dashboard shows candidates ranked by score with
   status badges; clicking one opens parse detail, match breakdown, interview
   questions, and the recommendation.

## Tech stack
- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2
- **Agents:** LangChain + LangGraph, model-agnostic LLM (Anthropic / OpenAI)
- **Text extraction:** pdfplumber, python-docx
- **DB:** PostgreSQL 15
- **Frontend:** React 18 + Vite
- **Infra:** Docker Compose (db + api + web)
