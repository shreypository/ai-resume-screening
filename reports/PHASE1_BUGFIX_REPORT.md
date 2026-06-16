# Phase 1 — Bugfix Report: LangGraph node/state key collision

**Date:** 2026-06-15
**Engineer:** Senior Backend Engineer
**Symptom:** `ValueError: 'score' is already being used as a state key` raised during graph construction in `backend/app/agents/orchestrator.py`, failing the test suite at import time.

---

## Root cause

LangGraph requires every **node identifier** to be distinct from every **state channel (key)** in the graph's state schema. A node may not share a name with a state key.

The state schema `ScreeningState` (`app/agents/state.py`) defines these keys:

```
raw_resume_text, job, parsed_resume, match_analysis, score,
interview_questions, report, errors
```

The orchestrator registered nodes named `parse, match, score, interview, report`. Two of those **exactly matched state keys**:

| Node name | Collides with state key? |
|---|---|
| `parse` | no (`parsed_resume`) |
| `match` | no (`match_analysis`) |
| **`score`** | **yes → `score`** |
| `interview` | no (`interview_questions`) |
| **`report`** | **yes → `report`** |

`StateGraph.add_node("score", …)` raised first (hence the `'score'` message); `"report"` would have raised next. The validation triggers whenever the graph is constructed — it is a structural defect in the node naming, exposed when the graph is built. (The error is unrelated to the `log_agent(...)` wrappers themselves: the wrappers preserve the function via `functools.wraps` and do not change node identifiers; the collision is purely node-name vs. state-key.)

The agents intentionally **write** to the `score` and `report` state channels (e.g. `score_candidate` returns `{"score": …}`), which is correct and must stay — so the fix is to rename the **nodes**, not the keys.

---

## Fix

Renamed the two colliding node identifiers and their edges in `_build_graph()`:

- node `"score"` → **`"scoring"`**
- node `"report"` → **`"reporting"`**

The matching `log_agent("scoring")` / `log_agent("reporting")` labels were updated so logging continues to work (logger names are now `app.agents.scoring` / `app.agents.reporting`). The non-colliding nodes (`parse`, `match`, `interview`) were left unchanged.

Crucially, the renamed nodes still run the same functions, which still return `{"score": …}` / `{"report": …}` — so they write to the **same state channels** as before. Downstream consumers (`pipeline_service`, `test_pipeline`) read `final["score"]` / `final["report"]` and are unaffected.

### Graph flow — unchanged
```
START → parse → match → scoring → interview → reporting → END
```
(identical topology; only two node labels changed)

### Verification of requirements
1. **Conflicting node names identified:** `score`, `report` (only these two).
2. **Renamed where necessary:** `score`→`scoring`, `report`→`reporting`; others untouched.
3. **Transitions unchanged:** same linear order and edges.
4. **Logging wrappers intact:** every node still wrapped with `log_agent(...)`; labels updated to match.
5. **Compilation succeeds:** confirmed (see below).
6. **All tests run & pass:** confirmed; no additional failures found.

---

## Files changed

| File | Change |
|---|---|
| `backend/app/agents/orchestrator.py` | Renamed nodes `score`→`scoring`, `report`→`reporting` (and their edges + `log_agent` labels); added a comment explaining the node/state-key constraint. |

No other files required changes. The state schema, agent functions, service layer, and frontend were untouched (the colliding names were node identifiers only).

---

## Tests executed

Environment: `D:\AI_RESUME_SCREENING\backend\.venv` (Python 3.11.15), `ANTHROPIC_API_KEY` set to a dummy value, no Postgres/network required.

1. **Graph compilation check**
   ```
   python -c "from app.agents.orchestrator import _build_graph; g=_build_graph(); print('compiled OK'); print(sorted(...))"
   → compiled OK
   → nodes: ['interview', 'match', 'parse', 'reporting', 'scoring']
   ```

2. **Full suite**
   ```
   cd backend && python -m pytest -q
   ```

### Test files run
- `tests/test_pipeline.py` (3) — existing agent-graph + scorer tests (these exercise `_build_graph()` and the renamed nodes).
- `tests/test_health.py` (2)
- `tests/test_job_validation.py` (7)
- `tests/test_upload_validation.py` (4)
- `tests/test_exception_handlers.py` (4)
- `tests/test_config_validation.py` (5)
- `tests/test_logging.py` (4)

---

## Final test results

```
............................. [100%]
29 passed in 0.34s
```

**29 passed, 0 failed.** Graph compilation succeeds, the full pipeline test (`test_full_graph_runs_with_fakes`) passes with the renamed nodes, and all Phase 1 hardening tests remain green. No additional failures were discovered.
