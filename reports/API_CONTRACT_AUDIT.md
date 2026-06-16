# API CONTRACT AUDIT

**Scope:** Frontend (`frontend/src/api/client.js` + callers) vs Backend (`backend/app/api/*`, `schemas/api.py`)
**Date:** 2026-06-15
**Verdict:** The contract is **clean** — every frontend call maps to a real backend route with matching method, path, payload, and response fields. No breaking mismatches were found. The issues are soft: untyped JSON blobs, missing-field assumptions, and error-shape inconsistency.

---

## Endpoint-by-endpoint comparison

| Frontend call | Method/Path | Backend route | Match? |
|---|---|---|---|
| `listJobs()` | `GET /jobs` | `jobs.list_jobs` `GET /jobs` → `list[JobOut]` | ✅ |
| `createJob(body)` | `POST /jobs` (JSON) | `jobs.create_job` `POST /jobs` `JobCreate`→`JobOut` (201) | ✅ |
| `listEvaluations(jobId)` | `GET /jobs/{id}/evaluations` | `evaluations.list_ranked` → `list[EvaluationSummary]` | ✅ |
| `getEvaluation(id)` | `GET /evaluations/{id}` | `evaluations.get_detail` → `EvaluationDetail` | ✅ |
| `uploadResume(jobId, file)` | `POST /jobs/{id}/candidates` (multipart `file`) | `candidates.upload_resume` `UploadFile=File(...)` → `UploadAccepted` (202) | ✅ |

## Route mismatches — NONE

- Paths align exactly, including the nested `/jobs/{job_id}/candidates` and `/jobs/{job_id}/evaluations`.
- **No trailing-slash hazard:** backend routes use `post("")`/`get("")` with a prefix, producing `/jobs` (no trailing slash); the frontend calls `/jobs` (no trailing slash). They agree, so no 307 redirect (which would drop the POST body / CORS).

## Payload mismatches — NONE (one coercion handled client-side)

- `createJob`: frontend sends `{title, description, required_skills: string[], min_years: Number, seniority}`. `JobCreate` expects exactly these. The frontend correctly `Number(min_years)` and splits skills into an array before sending. ✅
- `uploadResume`: multipart field name is `"file"`, matching `file: UploadFile = File(...)`. ✅

## Response mismatches — NONE, but with fragile assumptions

- `EvaluationSummary` fields (`id, candidate_id, candidate_name, status, score, headline, recommendation`) are all consumed correctly by `JobView` (`r.score`, `r.headline`, `r.recommendation`, `r.status`, `r.candidate_name`). `score/headline/recommendation` are `Optional` and the UI guards with `!= null` / ternaries. ✅
- `EvaluationDetail` fields all consumed by the drawer; the frontend defensively guards `score_detail`, `match_analysis`, `report`, `questions` with `|| {}` / `|| []`. ✅ Good, because these are `null` until the pipeline completes.
- `JobView` assumes `job.required_skills` is always an array (`.map`) — backend `JobOut.required_skills` is `list[str]` (never null). ✅

## Soft issues / latent risks

1. **Untyped blobs at the boundary.** `parsed_resume`, `match_analysis`, `score_detail`, `report` are typed as bare `dict`/`Optional[dict]` in `schemas/api.py`. The real structure (from `agent_io.py`) is **not** part of the API contract, so:
   - The generated OpenAPI schema is useless for these fields (no shape, no examples).
   - The frontend hard-codes field names (`bd.skills`, `ma.matched_skills`, `report.recommendation`, `report.headline`, `report.summary`) that are only guaranteed by convention, not by the contract. If an agent schema field is renamed, the API stays "valid" and the UI silently breaks.
2. **Error-response shape inconsistency.** Success responses are typed Pydantic models, but errors are FastAPI's default `{"detail": "..."}` with raw strings (sometimes raw exception text). The frontend treats errors as `await res.text()` and shows them verbatim in `alert()`. There is no agreed error envelope.
3. **Status is a free string.** `status` is sent as `str` (e.g. `"completed"`), and the frontend string-compares (`r.status === "completed"`, CSS class `st-${status}`). No shared enum; a backend status rename would silently break row-click gating and styling.
4. **`recommendation` value coupling.** Frontend `recColor`/`rec-${recommendation}` rely on exact values `advance|hold|reject` from the reporter enum. Correct today; undocumented as a contract.
5. **No API client codegen.** The contract is maintained by hand on both sides — the safest mitigation (OpenAPI → typed client) is absent.

## CORS contract — OK for dev

- Backend allows `http://localhost:5173` with credentials. Frontend `fetch` sends no credentials (no cookies/auth), so credentials mode is moot today. Aligned for local dev.

---

## API-contract priorities
1. Replace bare `dict` response fields with **typed nested models** (reuse `agent_io` models) so the contract documents the real shape the UI depends on.
2. Define a **single error envelope** and stop returning raw exception text.
3. Share `status`/`recommendation`/`category` enums (or generate a typed client from OpenAPI) to prevent silent string-coupling breaks.
