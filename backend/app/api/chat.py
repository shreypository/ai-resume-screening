"""Phase 5 — AI Resume Chat (Feature 2).

GET  /evaluations/{id}/chat  -> persisted chat history (oldest first)
POST /evaluations/{id}/chat  -> answer a question, persisting both turns

Answer generation is delegated to ``chat_service`` (mock or real provider); this
route owns ownership checks and persistence only.
"""
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.exceptions import LLMError, ResourceNotFoundError
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.metrics import CHAT_REQUESTS, METRICS
from app.models.db_models import ChatMessage, Evaluation, User
from app.schemas.api import ChatMessageOut, ChatRequest, ChatTurnOut
from app.services import audit_service
from app.services.chat_service import build_chat_context, generate_chat_answer

router = APIRouter(tags=["intelligence"])
logger = get_logger("app.api.chat")


def _owned_evaluation(db: Session, evaluation_id: uuid.UUID, user: User) -> Evaluation:
    ev = db.get(Evaluation, evaluation_id)
    if not ev or ev.job.owner_id != user.id:
        raise ResourceNotFoundError("Evaluation not found.")
    return ev


def _history(db: Session, evaluation_id: uuid.UUID) -> list[ChatMessage]:
    return (
        db.query(ChatMessage)
        .filter(ChatMessage.evaluation_id == evaluation_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )


@router.get("/evaluations/{evaluation_id}/chat", response_model=list[ChatMessageOut])
def get_history(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owned_evaluation(db, evaluation_id, user)
    return [ChatMessageOut.model_validate(m) for m in _history(db, evaluation_id)]


@router.post("/evaluations/{evaluation_id}/chat", response_model=ChatTurnOut)
def ask(
    evaluation_id: uuid.UUID,
    payload: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ev = _owned_evaluation(db, evaluation_id, user)

    history = [{"role": m.role, "content": m.content} for m in _history(db, evaluation_id)]
    context = build_chat_context(ev, ev.job)

    try:
        answer_text = generate_chat_answer(context, payload.question, history)
    except Exception:
        # Real-provider failure: surface a clean 502, don't persist a broken turn.
        logger.exception("chat answer generation failed for evaluation %s", evaluation_id)
        raise LLMError("The assistant is temporarily unavailable. Please try again.")

    user_msg = ChatMessage(evaluation_id=ev.id, role="user", content=payload.question)
    answer_msg = ChatMessage(evaluation_id=ev.id, role="assistant", content=answer_text)
    db.add(user_msg)
    db.add(answer_msg)
    db.commit()
    db.refresh(user_msg)
    db.refresh(answer_msg)

    METRICS.inc(CHAT_REQUESTS)
    audit_service.record(
        db, action=audit_service.RECRUITER_CHAT, user=user, resource="evaluation",
        resource_id=ev.id, metadata={"question": payload.question[:200]},
        request=request,
    )

    return ChatTurnOut(
        question=ChatMessageOut.model_validate(user_msg),
        answer=ChatMessageOut.model_validate(answer_msg),
    )
