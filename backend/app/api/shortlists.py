"""Phase 6 — Smart Shortlists (F6).

Recruiters create named, query-driven shortlists ("Backend Engineers", "Data
Engineers"). The ranked candidates are generated on read via the combined
similarity + score + skills ranking, so a shortlist never goes stale.
"""
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.embeddings import get_embedding_provider
from app.core.exceptions import ResourceNotFoundError
from app.models.db_models import Shortlist, User
from app.schemas.api import ShortlistCreate, ShortlistOut
from app.services import search_service
from app.services.talent_pool import load_owner_documents

router = APIRouter(prefix="/shortlists", tags=["shortlists"])


@router.post("", response_model=ShortlistOut, status_code=201)
def create_shortlist(
    payload: ShortlistCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    sl = Shortlist(owner_id=user.id, name=payload.name, query=payload.query)
    db.add(sl)
    db.commit()
    db.refresh(sl)
    return sl


@router.get("", response_model=list[ShortlistOut])
def list_shortlists(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return (
        db.query(Shortlist)
        .filter(Shortlist.owner_id == user.id)
        .order_by(Shortlist.created_at.desc())
        .all()
    )


def _owned(db: Session, shortlist_id: uuid.UUID, user: User) -> Shortlist:
    sl = db.get(Shortlist, shortlist_id)
    if not sl or sl.owner_id != user.id:
        raise ResourceNotFoundError("Shortlist not found.")
    return sl


@router.get("/{shortlist_id}")
def get_shortlist(
    shortlist_id: uuid.UUID,
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return the shortlist + its freshly generated ranked candidates."""
    sl = _owned(db, shortlist_id, user)
    docs = load_owner_documents(db, user.id)
    ranking = search_service.smart_shortlist(
        get_embedding_provider(), docs, sl.query, limit=limit
    )
    return {
        "id": str(sl.id),
        "name": sl.name,
        "query": sl.query,
        "created_at": sl.created_at.isoformat() if sl.created_at else None,
        **ranking,
    }


@router.delete("/{shortlist_id}", status_code=204)
def delete_shortlist(
    shortlist_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    sl = _owned(db, shortlist_id, user)
    db.delete(sl)
    db.commit()
    return None
