"""Phase 6 — semantic search (F3), similar candidates (F5), global chat (F4)."""
import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.cache import cache_key, get_cache_provider
from app.core.database import get_db
from app.core.embeddings import get_embedding_provider
from app.core.exceptions import ResourceNotFoundError
from app.core.metrics import CHAT_REQUESTS, METRICS, SEARCH_REQUESTS
from app.models.db_models import Evaluation, User
from app.schemas.api import GlobalChatRequest
from app.services import audit_service, search_service
from app.services.talent_pool import load_owner_documents

router = APIRouter(tags=["search"])


@router.get("/candidates/search")
def semantic_search(
    request: Request,
    q: str = Query(min_length=1, max_length=500, description="natural-language query"),
    limit: int = Query(10, ge=1, le=50),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Rank the recruiter's candidates by semantic similarity to ``q``."""
    docs = load_owner_documents(db, user.id)
    # Cache the ranked result; keyed by owner + query + page + pool size so it
    # auto-invalidates when the candidate pool grows (and via TTL otherwise).
    cache = get_cache_provider()
    key = cache_key(user.id, "semantic_search", q.strip(), limit, offset, len(docs))
    result = cache.get(key)
    if result is None:
        result = search_service.semantic_search(
            get_embedding_provider(), docs, q.strip(), limit=limit, offset=offset
        )
        cache.set(key, result)
    METRICS.inc(SEARCH_REQUESTS)
    audit_service.record(
        db, action=audit_service.SEMANTIC_SEARCH, user=user, resource="search",
        metadata={"query": q.strip()[:200], "results": result.get("total")},
        request=request,
    )
    return result


@router.get("/evaluations/{evaluation_id}/similar")
def similar(
    evaluation_id: uuid.UUID,
    limit: int = Query(5, ge=1, le=25),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Candidates most similar to this one, by embedding."""
    ev = db.get(Evaluation, evaluation_id)
    if not ev or ev.job.owner_id != user.id:
        raise ResourceNotFoundError("Evaluation not found.")
    docs = load_owner_documents(db, user.id)
    return search_service.similar_candidates(
        get_embedding_provider(), docs, str(evaluation_id), limit=limit
    )


@router.post("/search/chat")
def global_chat(
    payload: GlobalChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Ask a question across the whole talent pool (retrieval-augmented)."""
    docs = load_owner_documents(db, user.id)
    result = search_service.global_chat(get_embedding_provider(), docs, payload.question)
    METRICS.inc(CHAT_REQUESTS)
    audit_service.record(
        db, action=audit_service.RECRUITER_CHAT, user=user, resource="global_chat",
        metadata={"question": payload.question[:200]}, request=request,
    )
    return result
