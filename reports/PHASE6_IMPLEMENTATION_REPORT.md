# Phase 6 — Semantic Search, Embeddings & RAG Recruiter Copilot: Implementation Report

**Date:** 2026-06-15
**Scope:** Backend (`backend/`) + Frontend (`frontend/`).
**Status:** ✅ Complete. **Backend 201/201 tests pass** (was 137, **+64**) · **Frontend 28/28 tests pass** (was 18, **+10**) · **production build compiles**. Everything works under `LLM_PROVIDER=mock` + `EMBEDDING_PROVIDER=mock` with **zero external API calls** and **no vector vendor** (no Pinecone/Chroma/Weaviate/Elasticsearch/Redis).

This phase turns the platform into a **Recruiter Knowledge Platform**: semantic candidate search, talent-pool RAG chat, similar-candidate discovery, and smart shortlists — built on a provider-agnostic embedding + vector-store architecture that is pgvector-ready.

---

## 1. Architecture

```
                       ┌──────────────────────────────────────────┐
   routes (thin) ─────►│  talent_pool.load_owner_documents(db,user) │  ownership-scoped
                       └───────────────┬──────────────────────────┘
                                       ▼  candidate documents (text + metadata)
        ┌──────────────────────────────────────────────────────────────────┐
        │  retrieval_service  (Feature 7 — the one retrieval code path)      │
        │   build_document → embed_cached → build_index → search → explain   │
        └───────┬───────────────────────┬───────────────────────┬───────────┘
                ▼                        ▼                        ▼
   EmbeddingProvider (F1)        VectorStore (F2)         explain_match (F8)
   mock | openai | (local)   InMemory | PgVector(skel)
                ▲                        ▲
                └──── get_embedding_provider()  (EMBEDDING_PROVIDER)

   search_service builds on retrieval:  semantic_search (F3) · similar_candidates (F5)
                                        smart_shortlist (F6) · global_chat (F4)
```

**Design principle — architecture-first, not vendor-first.** Two narrow abstractions (`EmbeddingProvider`, `VectorStore`) isolate every vendor decision. The retrieval and business layers depend only on those interfaces, so swapping mock → OpenAI embeddings, or InMemory → pgvector → Pinecone, is a factory/config change with **no business-logic edits**.

---

## 2. Embedding strategy

`app/core/embeddings.py` — `EmbeddingProvider` ABC with `MockEmbeddingProvider`, `OpenAIEmbeddingProvider`, and a documented slot for a future local model. Selected via `EMBEDDING_PROVIDER` through the cached `get_embedding_provider()` factory.

**Mock = deterministic feature hashing (the hashing trick), not random noise.** Each text is tokenized; every token is hashed with **md5** (never Python's salted `hash()`, so vectors are stable across processes/runs) into a fixed-dimension vector using *signed* bag-of-words accumulation, then L2-normalized. Consequently **cosine similarity reflects real shared vocabulary** — "FastAPI developer with Docker" genuinely ranks a FastAPI+Docker resume above a graphic designer's. This is what makes offline semantic search, similar-candidates and shortlists return *meaningful, reproducible* results with zero cost. (Verified: `test_shared_vocabulary_increases_similarity`, `test_disjoint_vocabulary_low_similarity`.)

We embed a **composite profile text**: name + skills (weighted ×2, the strongest retrieval signal) + matched skills + report summary/headline + a resume excerpt. The same provider can embed resume text, parsed summary and profile summary; the index uses the composite.

---

## 3. Vector store design

`app/core/vector_store.py` — `VectorStore` ABC (`upsert`, `query(vector, k, filters)`, `delete`, `__len__`) + `VectorRecord` / `Match` + `cosine_similarity`. The interface is the lowest common denominator of pgvector/Pinecone/Weaviate/Chroma so a vendor store drops in unchanged.

| Store | Role |
|---|---|
| `InMemoryVectorStore` | Pure-Python cosine search with equality + membership metadata filters and stable tie-break (score desc, id asc). Used in mock mode/tests. No persistence, no external service. |
| `PgVectorStore` | Production skeleton (session + table + dim). Import-light — pgvector/SQL wiring lives behind methods so the app runs without the extension. Documents the persistent `<=>` cosine path and is ready to enable. |

**Indexing model (mock):** per request, the route loads the recruiter's completed evaluations (ownership-scoped), builds documents, and `retrieval_service.build_index` embeds + upserts them into a fresh `InMemoryVectorStore`, which is then queried. An embedding **cache** (`embed_cached`, keyed by provider+dim+sha1(text)) avoids recomputing identical vectors across requests. This keeps ownership correct and state request-scoped; the persistent pgvector path replaces the per-request build with a durable index (noted in Limitations).

---

## 4. Retrieval flow & explainability

`retrieval_service` (Feature 7) is the single retrieval path used by all four features: `build_document` → `embed_cached` → `build_index` → `search(query, k, filters)` → `build_context` (for chat) and `explain_match` (Feature 8).

**Explainable search (F8):** every result carries an explanation combining concrete keyword hits (query terms found in the candidate's skills/summary → "FastAPI found", "Docker found") with the **similarity score**, and falls back to a "semantically similar profile" note when the match is driven by overall similarity rather than exact terms.

---

## 5. API endpoints

| Method | Path | Body / Query | Feature |
|---|---|---|---|
| GET | `/candidates/search` | `q`, `limit` (1–50), `offset` | F3 semantic search + F8 explanations (paginated) |
| GET | `/evaluations/{id}/similar` | `limit` (1–25) | F5 similar candidates |
| POST | `/search/chat` | `{question}` | F4 global talent-pool chat (RAG) |
| POST | `/shortlists` | `{name, query}` | F6 create shortlist |
| GET | `/shortlists` | — | list shortlists |
| GET | `/shortlists/{id}` | `limit` | F6 generated ranking (similarity + score + skills) |
| DELETE | `/shortlists/{id}` | — | delete shortlist |

All require a Bearer JWT; all enforce ownership (404, never 403, on missing/not-owned). Search supports pagination; the shared `talent_pool.load_owner_documents` scopes results to the caller's jobs and de-dupes by candidate. Smart shortlists are stored as name + query (table `shortlists`, migration `0004`) and ranked **on read** so they never go stale.

---

## 6. UI screens (no UI framework, existing dark design language)

- **Semantic Search** (`/search`): query bar + example chips; ranked result cards showing score, similarity (◎), matched-skill chips and a "Matched because:" explanation; click → evaluation.
- **Pool Assistant** (`/chat`): retrieval-augmented chat across all candidates, with suggested questions and clickable "Retrieved" candidate chips.
- **Smart Shortlists** (`/shortlists`): create named/query shortlists; selecting one shows the generated combined ranking with a component bar.
- **Similar** tab added to the evaluation detail (drawer + page): nearest candidates with shared-skill chips and similarity.
- New sidebar **Talent Pool** nav section links the three pool-wide views. Reusable `CandidateResultCard` shared by search + shortlists (no duplicated API/render logic).

---

## 7. Test results

```
backend:  python -m pytest -q   →  201 passed   (target 180+)
frontend: npm test              →   28 passed   (target 25+; 5 files)
frontend: npm run build         →   built (57 modules)
```

**New backend tests (64):** embeddings (12), vector store (12), retrieval (10), semantic search/similar/shortlist/global-chat (21), HTTP contract + talent-pool loader (9). **New frontend tests (10):** 7 client methods + 3 SemanticSearch view tests. No regressions across earlier phases (migration/config tests updated for revision `0004`).

End-to-end smoke (offline) confirmed the success-criteria flow: upload → **semantic search** (FastAPI+Docker → Backend Bob, with keyword explanation) → **similar** (shared Python) → **global chat** ("Which candidates know Kafka?" → Data Dan) → **smart shortlist** ("data engineer spark kafka" → Data Dan top by combined score).

---

## 8. Limitations

- **Per-request in-memory index.** In mock mode each search rebuilds the owner's index from Postgres and embeds on the fly (cached). Correct and deterministic, but O(n) per request — fine for moderate pools. The `PgVectorStore` path is the durable answer (persist vectors, push `limit/offset`/cosine into SQL); it's a documented skeleton, not yet wired (needs the `vector` extension + an embeddings column/table).
- **Lexical-semantic mock embeddings.** Feature hashing captures shared vocabulary, not deep meaning — true synonyms ("ML" vs "machine learning") only match if both terms appear. Real semantic generalization needs the OpenAI (or a local sentence-transformer) provider, which the abstraction already supports.
- **Embeddings are not persisted.** No `candidate_embeddings` table yet; vectors are recomputed per request and cached in-process. The cache is unbounded-until-`_CACHE_MAX` and process-local (not shared across workers).
- **Search unit = candidate (deduped across jobs).** A person evaluated for several roles appears once, using whichever evaluation loaded first; per-job nuance isn't surfaced in pool-wide views.
- **Global chat retrieval depth** is fixed (top-k=8) and the mock answer is templated/intent-routed (grounded in retrieved candidates, not generatively reasoned); real providers use the full retrieved context.
- **`PgVectorStore`, OpenAI embedding provider, and the local-model slot are architecture, not yet exercised** — covered by interface tests and the skeleton's `NotImplementedError`, but not integration-tested against live services (out of scope per the architecture-first directive).
