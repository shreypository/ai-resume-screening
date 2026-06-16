# Phase 5 — AI Recruiter Intelligence: Implementation Report

**Date:** 2026-06-15
**Scope:** Backend (`backend/`) + Frontend (`frontend/`).
**Status:** ✅ Complete. **Backend 137/137 tests pass** (was 85, **+52**) · **Frontend 18/18 tests pass** (was 12, **+6**) · **production build compiles**. Every feature works under `LLM_PROVIDER=mock` with **zero external API calls**.

This phase turns the screening tool into an **AI Recruiter Copilot**: comparison, chat, skill-gap analysis, ranking explanations, analytics, and job insights — all on top of the existing parse → match → score → interview → report pipeline.

---

## 1. Architecture decisions

| Decision | Why |
|---|---|
| **A single normalized "candidate view"** (`services/candidate_view.py`) | Five features need the same slice of an evaluation (score, breakdown, matched/missing skills, recommendation…). Routes build a list of plain `dict` views from ORM rows; services consume only those. Services never import SQLAlchemy, stay pure, and are trivially unit-testable (a test just builds dicts). |
| **Intelligence is deterministic Python, not LLM calls** (comparison, ranking explanation, skill-gap, analytics, insights) | Recruiters need auditable, reproducible reasoning. Comparing structured evaluations is set math and aggregation — an LLM would add cost, latency and non-determinism for no benefit. It also means these features are identical under `mock` and real providers. |
| **Only chat uses the LLM** | It's the one genuinely generative feature. It routes to `mock_chat_answer` (deterministic, offline) under `LLM_PROVIDER=mock`, or a real model via the new `chat_model()` seam otherwise. |
| **Business logic in services, routes stay thin** | Every route does: ownership check → load → `build_view` → delegate → return. Matches the existing codebase convention. |
| **Ownership enforced on every endpoint** | Each route 404s (never 403) on missing/not-owned resources via the parent job's `owner_id`, preventing IDOR — consistent with the existing `evaluations`/`jobs` routes. |

### Data flow
```
ORM Evaluation ─ build_view() ─► view dict ─► service (pure) ─► JSON response
                                     ▲
              comparison / analytics / insights / skill-gap / chat-context
```

---

## 2. Files changed

### New backend files
| File | Purpose |
|---|---|
| `app/services/candidate_view.py` | `build_view(ev)` — ORM row → shared view dict (null-safe for pending/failed). |
| `app/services/comparison_service.py` | **F1** `compare_candidates` (ranking, dimension leaders, thematic standouts, strength/weakness/missing comparison, common gaps, recommendation) + **F4** `explain_ranking` (pairwise, with score deltas). |
| `app/services/skill_gap_service.py` | **F3** `analyze_skill_gap` + `learning_path_for` over a curated learning-path knowledge base with difficulty (easy/medium/hard). |
| `app/services/analytics_service.py` | **F5** `compute_analytics` + **F6** `compute_insights`. |
| `app/services/chat_service.py` | **F2** `build_chat_context`, `generate_chat_answer` (mock/real routing). |
| `app/api/comparison.py` | `POST /jobs/{id}/compare`, `POST /jobs/{id}/explain-ranking`. |
| `app/api/analytics.py` | `GET /jobs/{id}/analytics`, `GET /jobs/{id}/insights`. |
| `app/api/skill_gap.py` | `GET /evaluations/{id}/skill-gap`. |
| `app/api/chat.py` | `GET`/`POST /evaluations/{id}/chat` (with persistence). |
| `alembic/versions/0003_chat_messages.py` | `chat_messages` table migration. |
| `tests/_intel_factories.py` + `tests/test_candidate_view.py`, `test_comparison.py`, `test_skill_gap.py`, `test_analytics.py`, `test_chat.py`, `test_intelligence_api.py` | 52 new tests. |

### Modified backend files
| File | Change |
|---|---|
| `app/core/mock_llm.py` | Added `mock_chat_answer(context, question)` — deterministic, intent-routed recruiter answers. |
| `app/core/llm.py` | Added `chat_model()` free-text seam for real providers (guards against mock mode). |
| `app/models/db_models.py` | Added `ChatMessage` model. |
| `app/schemas/api.py` | `ComparisonRequest`, `ExplainRankingRequest`, `ChatRequest`, `ChatMessageOut`, `ChatTurnOut`. |
| `app/main.py` | Registered the four new routers. |
| `tests/test_migrations.py`, `tests/test_config_validation.py` | Updated for the new head revision and pinned provider in two ambient-`.env`-sensitive tests. |

### New / modified frontend files
| File | Change |
|---|---|
| `src/components/Analytics.jsx` *(new)* | Stat cards + top/missing skills + score distribution + skill shortages (F5/F6). |
| `src/components/ComparePanel.jsx` *(new)* | Comparison drawer: recommendation banner, comparison table, standouts, common gaps, ranking explanation (F1/F4). |
| `src/components/CandidateChat.jsx` *(new)* | Chat panel with suggested prompts, optimistic send, persisted history (F2). |
| `src/components/SkillGap.jsx` *(new)* | Learning paths with difficulty badges (F3). |
| `src/api/client.js` | Six new methods (compare, explainRanking, getAnalytics, getInsights, getSkillGap, getChat, askChat) — no duplicated fetch logic. |
| `src/components/EvaluationContent.jsx` | Tabbed: **Profile / Skill Gap / Chat** for completed evaluations. |
| `src/pages/JobView.jsx` | Ranking/Analytics segmented toggle; per-row compare checkboxes; "Compare (n)" → `ComparePanel`. |
| `src/styles/app.css` | Phase 5 styles (cards, tabs, chat bubbles, comparison, distribution bars) + responsive rules. Same dark design tokens, no UI framework added. |
| `src/api/client.test.js` *(new)* | 6 tests for the new client methods. |

---

## 3. API endpoints

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/jobs/{job_id}/compare` | `{evaluation_ids: [≥2]}` | ranking, dimension_leaders, highlights, comparison, common_missing_skills, recommendation |
| POST | `/jobs/{job_id}/explain-ranking` | `{evaluation_id_a, evaluation_id_b}` | higher/lower, overall_delta, score_deltas, reasons, summary |
| GET | `/jobs/{job_id}/analytics` | — | totals, avg/high/low, advance/hold/reject rates, top_skills, most_missing_skills |
| GET | `/jobs/{job_id}/insights` | — | common skills, common missing, skill_shortages, score_distribution |
| GET | `/evaluations/{id}/skill-gap` | — | matched/missing/transferable + learning_recommendations + overall difficulty |
| GET | `/evaluations/{id}/chat` | — | persisted chat history (oldest first) |
| POST | `/evaluations/{id}/chat` | `{question}` | `{question, answer}` (both persisted) |

All require a Bearer JWT and enforce job/evaluation ownership (404 otherwise). Requests validate via Pydantic (e.g. ≥2 ids to compare, non-blank question, distinct ids to explain).

---

## 4. UI changes

- **Job view** gains a **Ranking ⇄ Analytics** segmented control. Ranking rows get a compare checkbox (completed only); selecting ≥2 enables **Compare (n)**, opening a wide drawer with the recommendation banner, side-by-side table, standouts ("best leadership", "best backend"), shared gaps, and a **why-A-beats-B** explanation with score deltas.
- **Analytics view**: visual stat cards (candidates, avg/high/low, advance/hold/reject %), top & most-missing skills, score-distribution bars, and required-skill shortages.
- **Evaluation detail** (drawer + page) becomes **tabbed**: Profile (unchanged) · **Skill Gap** (learning paths + difficulty) · **Chat** (suggested questions, conversation, persisted history).
- Pure CSS in the existing dark design language; responsive down to mobile; no external UI dependency added.

---

## 5. Mock-mode behavior (zero external calls)

- Comparison, explain-ranking, skill-gap, analytics, insights are **provider-independent** (pure Python) — identical output in mock and real modes.
- Chat under `LLM_PROVIDER=mock` calls `mock_chat_answer`, which routes the question to an intent (leadership, backend/projects, concerns, summary, fit, experience, …) and answers from the candidate's resume, matched/missing skills, strengths/concerns, score and recommendation. **Deterministic**: same context + question → same answer.

The full success-criteria flow works offline: Create Job → Upload Multiple Resumes → Compare → Chat → Understand Ranking → View Skill Gaps → View Analytics → Decide.

---

## 6. Test results

```
backend:  python -m pytest -q   →  137 passed
frontend: npm test              →   18 passed   (4 files)
frontend: npm run build         →   built (52 modules)
```

**New backend tests (52)** by area: candidate view (3), comparison + explain (10), skill-gap (7), analytics + insights (9), chat (11), HTTP contract/ownership/validation (12). Total project tests now exceed the 100+ target with no regressions.

---

## 7. Known limitations

- **Comparison/insights logic is lexical**, inheriting the match analysis: skill matching, thematic "standouts" and shortages are keyword/set based, so synonyms outside the vocabulary won't be recognized. Good for ranking auditability; not a semantic judgment.
- **Skill-gap learning paths** come from a curated KB (~11 skills) with a generic four-step fallback for everything else; difficulty is a fixed label per skill, not personalized to the candidate's adjacent experience.
- **Mock chat is templated**, not reasoned — it surfaces the right grounded facts per intent but won't synthesize across the resume the way a real model does. Real providers use the full context + recent history.
- **Chat history HTTP path requires a real database** (it uses `db.query`); unit tests cover the answer generation and context building directly, and the HTTP tests cover ownership/validation (which short-circuit before any query). End-to-end persistence is exercised against Postgres, not the in-memory fake session.
- **Analytics are computed on demand** per request (no caching/materialization); fine at current pool sizes, would want aggregation/caching for very large jobs.
- **`chat_messages` requires migration `0003`** to be applied before chat works against a real DB.
