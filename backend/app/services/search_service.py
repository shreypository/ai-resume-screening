"""Phase 6 feature services built on the retrieval layer.

  * Feature 3 — ``semantic_search`` (ranked candidates + similarity + explanation)
  * Feature 4 — ``global_chat`` (retrieve talent-pool context, then answer)
  * Feature 5 — ``similar_candidates`` (nearest neighbours of one candidate)
  * Feature 6 — ``smart_shortlist`` (combined ranking: similarity + score + skills)

All take a candidate ``provider`` + a list of documents (from
``retrieval_service.build_document``) so they are pure and unit-testable, and all
work offline under EMBEDDING_PROVIDER=mock / LLM_PROVIDER=mock.
"""
from __future__ import annotations

from app.core.config import get_settings
from app.core.embeddings import EmbeddingProvider
from app.services import retrieval_service as rs

# default smart-shortlist blend (sums to 1.0)
SHORTLIST_WEIGHTS = {"similarity": 0.5, "score": 0.3, "skills": 0.2}


def _paginate(items: list, limit: int, offset: int) -> list:
    return items[offset: offset + limit] if limit is not None else items[offset:]


def semantic_search(provider: EmbeddingProvider, documents: list[dict], query: str,
                    limit: int = 10, offset: int = 0) -> dict:
    """Feature 3 + 8 — ranked semantic search with per-result explanations."""
    store = rs.build_index(provider, documents)
    # Rank everything, then paginate (cheap for in-memory; pgvector would push
    # limit/offset into SQL).
    matches = rs.search(provider, store, query, k=len(documents) or 1)
    page = _paginate(matches, limit, offset)
    results = [{
        **m.metadata,
        "similarity": round(m.score, 4),
        "explanation": rs.explain_match(query, m.metadata, m.score),
    } for m in page]
    return {"query": query, "total": len(matches), "limit": limit, "offset": offset,
            "results": results}


def similar_candidates(provider: EmbeddingProvider, documents: list[dict],
                       target_id: str, limit: int = 5) -> dict:
    """Feature 5 — candidates most similar to ``target_id`` (excludes itself)."""
    store = rs.build_index(provider, documents)
    target = store.get(target_id)
    if target is None:
        return {"target_id": target_id, "results": [], "found": False}

    matches = store.query(target.vector, k=len(documents))
    target_skills = {s.lower() for s in (target.metadata.get("skills") or [])}
    results = []
    for m in matches:
        if m.id == target_id:
            continue
        shared = [s for s in (m.metadata.get("skills") or [])
                  if s.lower() in target_skills]
        results.append({
            **m.metadata,
            "similarity": round(m.score, 4),
            "shared_skills": shared,
        })
        if len(results) >= limit:
            break
    return {"target_id": target_id, "found": True, "results": results}


def smart_shortlist(provider: EmbeddingProvider, documents: list[dict], query: str,
                    limit: int = 10, weights: dict | None = None) -> dict:
    """Feature 6 — combined ranking over similarity + score + skill overlap."""
    weights = weights or SHORTLIST_WEIGHTS
    store = rs.build_index(provider, documents)
    matches = rs.search(provider, store, query, k=len(documents) or 1)

    q_tokens = rs._tokens(query)
    ranked = []
    for m in matches:
        md = m.metadata
        sim = max(0.0, m.score)
        score_norm = (md.get("score") or 0) / 100.0
        cand_skill_tokens = rs._tokens(" ".join(md.get("skills", []) or []))
        overlap = (len(q_tokens & cand_skill_tokens) / len(q_tokens)) if q_tokens else 0.0
        combined = (weights["similarity"] * sim
                    + weights["score"] * score_norm
                    + weights["skills"] * overlap)
        ranked.append({
            **md,
            "similarity": round(sim, 4),
            "components": {
                "similarity": round(sim, 4),
                "score_norm": round(score_norm, 4),
                "skill_overlap": round(overlap, 4),
            },
            "combined_score": round(combined, 4),
        })
    ranked.sort(key=lambda r: (-r["combined_score"], r.get("name") or ""))
    return {"query": query, "weights": weights, "count": len(ranked),
            "results": ranked[:limit]}


def global_chat(provider: EmbeddingProvider, documents: list[dict], question: str,
                k: int = 8) -> dict:
    """Feature 4 — retrieve relevant candidates, then answer over the talent pool."""
    store = rs.build_index(provider, documents)
    matches = rs.search(provider, store, question, k=k)
    retrieved = [{
        "evaluation_id": m.metadata.get("evaluation_id"),
        "name": m.metadata.get("name"),
        "skills": m.metadata.get("skills", []),
        "missing_skills": m.metadata.get("missing_skills", []),
        "score": m.metadata.get("score"),
        "recommendation": m.metadata.get("recommendation"),
        "similarity": round(m.score, 4),
    } for m in matches]

    answer = _generate_global_answer(question, retrieved)
    return {"question": question, "answer": answer, "retrieved": retrieved}


def _generate_global_answer(question: str, retrieved: list[dict]) -> str:
    """Route to the mock or real provider for the global-chat answer text."""
    settings = get_settings()
    if settings.llm_provider == "mock":
        from app.core.mock_llm import mock_global_chat_answer

        return mock_global_chat_answer(question, retrieved)

    from langchain_core.messages import HumanMessage, SystemMessage

    context = "\n".join(
        f"- {c['name']}: skills {', '.join(c.get('skills', [])[:12])}; "
        f"score {c.get('score')}; similarity {c.get('similarity')}"
        for c in retrieved
    ) or "No candidates available."
    messages = [
        SystemMessage(content=(
            "You are a recruiting assistant answering questions across a talent "
            "pool. Use ONLY the retrieved candidates below; cite candidates by name.")),
        HumanMessage(content=f"RETRIEVED CANDIDATES:\n{context}\n\nQUESTION: {question}"),
    ]
    from app.services.chat_service import chat_model_invoke

    return chat_model_invoke(messages)
