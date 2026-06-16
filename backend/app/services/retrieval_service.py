"""Feature 7 — Knowledge retrieval layer (+ Feature 8 explanations).

The single place that ties embeddings + vector store together. Everything else
(semantic search, global chat, similar candidates, smart shortlists) is built on
these primitives, so they all share one indexing/search/explanation code path.

Responsibilities:
  * build a candidate "document" (profile text + metadata) from an evaluation view,
  * embed + index documents into a VectorStore (with an embedding cache),
  * vector search with optional metadata filtering,
  * construct grounding context for the LLM,
  * explain *why* a candidate matched (keyword hits + similarity).

Everything is deterministic and offline under EMBEDDING_PROVIDER=mock.
"""
from __future__ import annotations

import hashlib
import re

from app.core.embeddings import EmbeddingProvider
from app.core.vector_store import InMemoryVectorStore, Match, VectorRecord

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.]*")
_RESUME_EXCERPT = 4000

# Process-wide embedding cache: (provider, dim, sha1(text)) -> vector.
# Mock embeddings are cheap, but caching keeps repeated index builds (every
# search request rebuilds the owner's index) from recomputing identical vectors.
_EMBED_CACHE: dict[tuple, list[float]] = {}
_CACHE_MAX = 5000


def _cache_key(provider: EmbeddingProvider, text: str) -> tuple:
    return (provider.name, provider.dimension,
            hashlib.sha1(text.encode("utf-8")).hexdigest())


def embed_cached(provider: EmbeddingProvider, text: str) -> list[float]:
    key = _cache_key(provider, text)
    hit = _EMBED_CACHE.get(key)
    if hit is not None:
        return hit
    vec = provider.embed_one(text)
    if len(_EMBED_CACHE) < _CACHE_MAX:
        _EMBED_CACHE[key] = vec
    return vec


def clear_embedding_cache() -> None:
    _EMBED_CACHE.clear()


def _tokens(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if len(t) >= 2}


def profile_text(view: dict, resume_text: str = "") -> str:
    """Composite text we embed for a candidate.

    Skills are listed twice so they carry extra weight in the bag-of-words
    embedding (they are the strongest retrieval signal), followed by the report
    summary and a resume excerpt.
    """
    skills = view.get("skills", []) or []
    matched = view.get("matched_skills", []) or []
    parts = [
        view.get("name", ""),
        " ".join(skills),
        " ".join(skills),            # weight skills
        " ".join(matched),
        view.get("summary", "") or "",
        view.get("headline", "") or "",
        (resume_text or "")[:_RESUME_EXCERPT],
    ]
    return "\n".join(p for p in parts if p)


def build_document(view: dict, resume_text: str = "") -> dict:
    """A retrievable candidate document: id, text, and search metadata."""
    return {
        "id": view["evaluation_id"],
        "text": profile_text(view, resume_text),
        "metadata": {
            "evaluation_id": view["evaluation_id"],
            "candidate_id": view.get("candidate_id"),
            "name": view.get("name"),
            "score": view.get("score"),
            "recommendation": view.get("recommendation"),
            "status": view.get("status"),
            "skills": view.get("skills", []),
            "matched_skills": view.get("matched_skills", []),
            "missing_skills": view.get("missing_skills", []),
            "summary": view.get("summary", ""),
            "headline": view.get("headline", ""),
        },
    }


def build_index(provider: EmbeddingProvider, documents: list[dict]) -> InMemoryVectorStore:
    """Embed and index candidate documents into a fresh in-memory store."""
    store = InMemoryVectorStore()
    for doc in documents:
        vec = embed_cached(provider, doc["text"])
        store.upsert(VectorRecord(id=doc["id"], vector=vec, metadata=doc["metadata"]))
    return store


def search(provider: EmbeddingProvider, store: InMemoryVectorStore, query: str,
           k: int = 10, filters: dict | None = None) -> list[Match]:
    """Embed the query and return the top-k matches."""
    qvec = embed_cached(provider, query)
    return store.query(qvec, k=k, filters=filters)


def explain_match(query: str, metadata: dict, score: float) -> dict:
    """Feature 8 — why this candidate matched.

    Combines concrete keyword hits (query terms present in the candidate's
    skills/summary) with the similarity score, and falls back to a semantic note
    when the match is driven by overall profile similarity rather than exact terms.
    """
    q_tokens = _tokens(query)
    skills = metadata.get("skills", []) or []
    matched_skills = metadata.get("matched_skills", []) or []
    haystack_tokens = _tokens(
        " ".join([*skills, *matched_skills,
                  metadata.get("summary", ""), metadata.get("headline", "")])
    )

    skill_lookup = {s.lower(): s for s in [*skills, *matched_skills]}
    reasons: list[str] = []
    hit_terms: list[str] = []
    for tok in q_tokens:
        if tok in skill_lookup:
            reasons.append(f"{skill_lookup[tok]} found")
            hit_terms.append(skill_lookup[tok])
        elif tok in haystack_tokens and len(tok) > 2:
            reasons.append(f"'{tok}' present in profile")
            hit_terms.append(tok)

    # de-dupe while preserving order
    seen = set()
    reasons = [r for r in reasons if not (r in seen or seen.add(r))]

    if not reasons:
        reasons.append("Semantically similar profile (no exact keyword overlap)")
    elif score >= 0.5:
        reasons.append("Similar overall profile experience")

    return {
        "reasons": reasons,
        "matched_terms": hit_terms,
        "similarity": round(score, 4),
    }


def build_context(matches: list[Match], max_candidates: int = 8) -> str:
    """Construct grounded context (for global chat) from retrieved candidates."""
    lines = []
    for i, m in enumerate(matches[:max_candidates], 1):
        md = m.metadata
        lines.append(
            f"{i}. {md.get('name')} (similarity {round(m.score, 3)}) — "
            f"score {md.get('score')}/100, rec {md.get('recommendation')}. "
            f"Skills: {', '.join(md.get('skills', [])[:12])}. "
            f"Missing: {', '.join(md.get('missing_skills', [])[:6])}."
        )
    return "\n".join(lines) if lines else "No candidates available."
