# AGENT SYSTEM AUDIT

**Scope:** `backend/app/agents` + `schemas/agent_io.py`
**Date:** 2026-06-15
**Verdict:** This is the strongest part of the codebase. The five-agent LangGraph design is well-reasoned: focused nodes, Pydantic-structured outputs, deterministic scoring weights in Python, graceful per-node failure isolation. The weaknesses are operational: **no retries, no timeouts, no LLM logging/tracing, no prompt-injection defense, and a state-reducer gap on `errors`.**

---

## Per-agent analysis

### 1. Parser (`parser_agent.py`)
- **Input:** `state["raw_resume_text"]`.
- **Output:** `{"parsed_resume": ParsedResume | None, errors?}`.
- **Prompt:** Good — explicitly instructs faithfulness ("do not invent skills"), normalization, years estimation. Low hallucination risk.
- **Structured output:** `ParsedResume` via `with_structured_output(reasoning=False)` (cheap model). Defaults make every field optional → schema validation won't fail on sparse resumes.
- **Failure handling:** broad try/except → `None` + error string. ✅
- **Risk:** raw resume text is injected directly into the prompt — **prompt injection vector** (see SECURITY_AUDIT.md). No length cap on `resume_text` → a huge resume can blow the context window / `max_tokens`.

### 2. Matcher (`matcher_agent.py`)
- **Input:** `parsed_resume` + `job` dict.
- **Output:** `MatchAnalysis | None`.
- **Prompt:** Strong, evidence-based instructions; clear field semantics. `reasoning=True` (stronger model).
- **Validation:** `experience_relevance` constrained `ge=0, le=100`; `seniority_fit` is a free string described as "under|match|over" but **not an enum** → the LLM can return anything; downstream the scorer just passes it through, so no hard break, but it's untyped.
- **Failure handling:** short-circuits if `parsed_resume is None`. ✅

### 3. Scorer (`scorer_agent.py`) — best-designed node
- **Input:** `match_analysis` + `job`.
- **Output:** `ScoreResult` with a **deterministically recomputed** `overall` (LLM only rates the four dimensions; Python applies `WEIGHTS`). This is exactly right for auditability.
- **Validation:** `ScoreBreakdown` fields are `0..100` constrained.
- **Determinism:** the *weighting* is deterministic; the *dimension scores* are not (LLM, temp 0.1). The README slightly oversells "deterministic" — only the arithmetic is.
- **Failure handling:** short-circuits on missing match. ✅
- **Gate:** A `None` score marks the whole evaluation `failed` — score is the critical-path output. Reasonable.

### 4. Interviewer (`interviewer_agent.py`)
- **Input:** `match_analysis` + `job`.
- **Output:** `InterviewQuestionSet.questions` (list of `InterviewQuestion`).
- **Prompt:** asks for exactly 6 questions (2 technical / 2 behavioral / 2 gap). **The count and category mix are not enforced in schema** — the LLM may return 4, or all technical. No post-validation. The DB/UI will happily render whatever comes back.
- **Failure handling:** short-circuits on missing match; failure here does **not** fail the evaluation (only score gates). ✅ Good partial-recovery design.

### 5. Reporter (`reporter_agent.py`)
- **Input:** `match_analysis` + `score` + `job`.
- **Output:** `ScreeningReport` (headline, summary, recommendation enum, strengths, risks).
- **Prompt:** good rubric mapping score→recommendation with override guidance. `recommendation` is a real enum (`advance|hold|reject`) — properly constrained. ✅
- **Failure handling:** short-circuits if match or score missing. ✅

---

## LangGraph wiring (`orchestrator.py`) — GOOD

- Linear graph `START → parse → match → score → interview → report → END`, compiled **once** at import and reused. Efficient.
- The ARCHITECTURE.md diagram shows interview/report as a **parallel fan-out** after score, but the actual graph is **strictly linear** (interview → report sequentially). Not a bug, but **doc vs. implementation drift** — and a missed latency optimization (the two final agents are independent and could run in parallel).
- `run_screening` builds the initial state and invokes synchronously. Clean single entry point.

## State object consistency (`state.py`) — MOSTLY GOOD, one real gap

- `ScreeningState(TypedDict, total=False)` with typed optional fields. Matches what nodes read/write.
- **GAP (real):** `errors: list[str]` has **no LangGraph reducer** (e.g. `Annotated[list[str], operator.add]`). LangGraph's default channel behavior **overwrites** a key when a node returns it. So if two nodes fail, the second node's `{"errors": [...]}` **replaces** the first's — earlier errors are lost. In the common single-failure case this is invisible, which is why it survives the tests. Should be an additive/append reducer.
- Naming nit: state key is `score` (type `ScoreResult`) while the DB column is `score` (float) and `score_detail` (json) — easy to confuse but handled correctly in `pipeline_service`.

## Node transitions — DETERMINISTIC ORDER, NO CONDITIONALS

- All edges are unconditional. After `parse` fails, `match`/`score`/`interview`/`report` **still execute** but each short-circuits internally (returns `None` without an LLM call). So no wasted API spend, but the graph could use conditional edges to skip straight to END for clarity. Acceptable as-is.

## Deterministic execution — PARTIAL

- Weights & ordering: deterministic. ✅
- LLM dimension/text outputs: **not** deterministic (temperature `0.1`, not `0`; provider non-determinism). Re-running the same resume can yield different scores. For an auditable hiring tool this matters — consider `temperature=0` and logging the model version per run.

## Retry strategy — NONE (critical gap)

- There is **no retry** on any LLM call. A single transient 429/503/timeout from the provider fails that node → cascades to a `failed` evaluation. No exponential backoff, no `with_retry()`, no LangGraph retry policy on nodes.
- There is **no timeout** on LLM calls — a hung provider call hangs the background task (and ties up a threadpool worker) indefinitely.

## Observability — NONE

- No LangSmith tracing wired (README mentions it as a "next step"). No logging of prompts, token usage, latency, or model used. For an agent pipeline this is a major operability gap — when an evaluation fails you get one terse string.

---

## Agent-system priorities
1. Add **retries with backoff + timeouts** to every LLM node (`.with_retry()` or node retry policy). — *highest impact on reliability*
2. Add an **append reducer** to `state["errors"]`.
3. Add **prompt-injection mitigation** (delimit/escape resume text, system-prompt hardening). (See SECURITY_AUDIT.md.)
4. Enforce interviewer output shape (count + category mix) via validation/retry.
5. Set `temperature=0` for true reproducibility; log model id + token usage per node.
6. Reconcile the ARCHITECTURE diagram (parallel) with the linear graph — and consider actually parallelizing interview/report.
