# Phase 4.5 — Mock LLM Provider: Implementation Report

**Date:** 2026-06-15
**Scope:** Backend (`backend/`). No frontend changes, no schema/migration changes.
**Status:** ✅ Complete. **Backend 85/85 tests pass** (73 pre-existing + 12 new). The full pipeline — parse → match → score → interview → report — runs entirely offline with `LLM_PROVIDER=mock` and **zero external API calls**.

---

## 1. Goal

Add a first-class `LLM_PROVIDER=mock` mode so the entire application can be exercised end-to-end (Register → Login → Create Job → Upload Resume → Pipeline → Evaluation stored → Ranking displayed) without an Anthropic/OpenAI key and without incurring LLM cost.

---

## 2. Files changed

### New files
| File | Purpose |
|---|---|
| `backend/app/core/mock_llm.py` | The mock provider. Deterministic, offline generators for all five agent schemas. |
| `backend/tests/test_mock_provider.py` | 12 tests: provider init/wiring, per-agent output, deterministic scoring, full pipeline, report generation. |

### Modified files
| File | Change |
|---|---|
| `backend/app/core/llm.py` | `structured_llm()` short-circuits to `mock_structured_llm()` when `llm_provider == "mock"`; `_base_model()` guards against being reached in mock mode. |
| `backend/app/core/config.py` | `assert_valid()` allows `mock` without any API key (only `DATABASE_URL` required); logs an info line; provider comment updated to include `mock`. |
| `backend/.env.example` | Documents `LLM_PROVIDER=mock` as a no-key, offline option. |

**Not touched:** agents (`parser/matcher/scorer/interviewer/reporter`), the LangGraph orchestrator, the pipeline service, DB models, and the API layer. The mock is a pure provider swap behind the existing `structured_llm` seam.

---

## 3. Mock architecture

### The integration seam
Agents never import a provider; each builds a chain as `prompt | structured_llm(Schema, reasoning=...)` and calls `.invoke({...})`. So the provider only needs to (a) compose with `|` after a prompt and (b) return an instance of the requested schema. The mock returns a `langchain_core.runnables.RunnableLambda`, which satisfies both — meaning **agents and the orchestrator are completely unchanged.**

```
LLM_PROVIDER=mock
        │
structured_llm(Schema)  ──►  mock_structured_llm(Schema)  ──►  RunnableLambda
        │                                                          │
prompt | runnable  ── .invoke(inputs) ──► ChatPromptValue ─────────┘
                                                │
                              _to_text() flattens to a string
                                                │
                        dispatch on Schema type → _mock_<agent>()
                                                │
                                  validated Pydantic model instance
```

### Input recovery
The lambda receives the **rendered** prompt (a `ChatPromptValue`), not the original input dict. Rather than change the agents, the mock recovers what it needs by parsing the labelled lines the existing prompts already emit — `Required skills: …`, `Skills: …`, `Matched: …`, `Seniority fit: …`, `SCORE: 75/100`, etc. Helpers `_to_text`, `_field` (colon-terminated label match so `Required skills:` / `Missing skills:` never collide with `Skills:`), `_csv`, and `_int` keep this robust.

### Per-agent generators
| Agent | Schema | How the mock produces it |
|---|---|---|
| **Parser** | `ParsedResume` | Heuristics on the `<resume>…</resume>` body: regex email/phone, first-plausible-line name, word-boundary scan against a ~60-entry skill vocabulary (with canonicalization, e.g. `ReactJS → React`), year-range detection for experience entries + a `total_years` estimate, degree/institution keyword match for education. |
| **Matcher** | `MatchAnalysis` | Keyword overlap of required vs. candidate skills → `matched`/`missing`/`transferable`; `experience_relevance` blended from coverage + years; `seniority_fit` from total vs. min years; templated `strengths`/`concerns`. |
| **Scorer** | `ScoreResult` | Per-dimension 0–100: `skills` = matched/(matched+missing)×100; `experience` = parsed relevance; `seniority` from fit (`match`=90, `under`=55, `over`=65); `education` = 70 baseline. `overall` is left 0 — the **scorer agent** applies the deterministic weights (0.40/0.30/0.20/0.10), exactly as in production. |
| **Interviewer** | `InterviewQuestionSet` | 5–10 questions tailored to detected skills/gaps: up to 3 technical (matched), 2 behavioral (templates), up to 3 gap-probing (missing). Clamped to the 5–10 window. |
| **Reporter** | `ScreeningReport` | Reads `overall` from the prompt; `recommendation` = advance (≥70) / hold (≥50) / reject (<50), with missing-core-skills nuance; templated headline, summary, strengths, risks. |

### Determinism
Every generator is a pure function of its input — no randomness, no clocks. The same resume + job always yields the same parse, scores, questions, and report. This is what makes "repeatable scoring" hold and what lets the pipeline be asserted exactly in tests.

---

## 4. Configuration

`.env`:
```ini
LLM_PROVIDER=mock
# ANTHROPIC_API_KEY / OPENAI_API_KEY not required
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/recruiter
```

Startup validation (`Settings.assert_valid`) now treats `mock` as a complete provider: it requires only `DATABASE_URL` and logs `LLM_PROVIDER=mock: using the offline deterministic provider; no external LLM API calls will be made.` The existing "missing key" path is unchanged for `anthropic`/`openai`.

---

## 5. Verified end-to-end (offline smoke run)

```
$ LLM_PROVIDER=mock python -c "run_screening(resume, job)"
ERRORS: []
PARSED: Jane Doe | jane.doe@example.com | skills: ['Python','Django','PostgreSQL','AWS','Docker','Git'] | yrs: 8.0
MATCH  matched: ['Python','AWS','PostgreSQL']  missing: ['Kubernetes']  fit: match
SCORE  overall: 81  breakdown: {skills:75, experience:86, seniority:90, education:70}
QUESTIONS: 6
REPORT: "Good fit with minor gaps — 81/100"  rec: advance
```

The success-criteria flow (Register → Login → Create Job → Upload Resume → Pipeline → Evaluation stored → Ranking) is fully supported: the mock returns valid Pydantic models, so `pipeline_service.run_evaluation` persists `parsed_resume`, `match_analysis`, `score`/`score_detail`, `report`, and `InterviewQuestionRow`s exactly as with a real provider, and ranking sorts on the stored `score`.

---

## 6. Test results

```
$ python -m pytest -q
85 passed in 2.81s
```

New file `tests/test_mock_provider.py` (12 tests):
- **Init/config:** mock passes validation with no API key; mock still requires `DATABASE_URL`; `structured_llm` routes to the mock; unknown schema raises.
- **Per-agent:** parser extracts name/email/skills/experience/education; matcher keyword overlap (matched/missing/seniority).
- **Deterministic scoring:** two runs are byte-identical (overall, breakdown, recommendation); scores in 0–100; skills dimension reflects 3/4 coverage = 75.
- **Full pipeline + report:** runs offline with no errors, all five outputs present, 5–10 questions, valid recommendation, headline contains the score, question categories mixed.

Pre-existing `tests/test_pipeline.py` (which fakes the LLM via `monkeypatch`) is unaffected — the mock is an additional path, not a replacement.

---

## 7. Limitations

- **Heuristic parsing, not understanding.** Name = first plausible line; skills = vocabulary match (unknown/niche skills are missed); `total_years` sums year ranges and can over-count overlapping roles (e.g. the smoke run's 8.0). Good enough for end-to-end validation, **not** for evaluating real candidates.
- **Skill matching is lexical.** Synonyms not in the vocabulary, or required skills phrased differently from the resume, won't match — semantic nuance is exactly what the real LLM provides.
- **Templated qualitative text.** Strengths/concerns/summary/questions are templates filled from detected skills; they read plausibly but are not genuinely reasoned.
- **Prompt-format coupling.** The mock parses the agents' rendered prompts. If an agent prompt's labelled lines (`Required skills:`, `Matched:`, `SCORE: n/100`, …) are renamed, the corresponding mock generator must be updated in lockstep.
- **Fixed `education` score (70).** That dimension isn't present in the scorer's prompt, so the mock uses a constant baseline rather than deriving it.

---

## 8. How to run

```bash
cd backend
echo "LLM_PROVIDER=mock" >> .env          # plus DATABASE_URL
uvicorn app.main:app --reload             # boots with no API key
python -m pytest -q                       # 85 passed
```
