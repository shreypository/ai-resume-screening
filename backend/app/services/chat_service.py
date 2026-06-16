"""Feature 2 — AI Resume Chat.

A recruiter asks free-text questions about a candidate ("What leadership
experience does this candidate have?", "Summarize this resume in 30 seconds").
The answer is grounded in the candidate's resume, parsed profile, match analysis
and report.

Provider routing:
  * ``LLM_PROVIDER=mock`` -> deterministic, offline answers
    (``app.core.mock_llm.mock_chat_answer``). No network calls.
  * anthropic / openai -> a real model call via ``app.core.llm.chat_model``.

Persistence (storing each turn) is handled by the route; this module is pure
context-building + answer-generation so it stays unit-testable.
"""
from __future__ import annotations

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.candidate_view import build_view

logger = get_logger("app.services.chat")

_MAX_RESUME_CHARS = 6000  # cap context sent to a real model
_MAX_HISTORY = 10         # recent turns included as conversation context

_SYSTEM = (
    "You are an AI recruiting assistant. Answer the recruiter's question about "
    "this candidate using ONLY the provided context (resume, parsed profile, "
    "match analysis, score and report). Be concise and specific. If the context "
    "doesn't support an answer, say so rather than inventing details."
)


def build_chat_context(ev, job=None) -> dict:
    """Assemble the grounding context for one evaluation (+ its job)."""
    view = build_view(ev)
    resume_text = getattr(getattr(ev, "candidate", None), "raw_text", "") or ""
    context = {
        **view,
        "resume_text": resume_text[:_MAX_RESUME_CHARS],
        "job_title": getattr(job, "title", "") if job else "",
    }
    return context


def _render_context(context: dict) -> str:
    return (
        f"CANDIDATE: {context.get('name')}\n"
        f"JOB: {context.get('job_title', '')}\n"
        f"SCORE: {context.get('score')}/100  RECOMMENDATION: {context.get('recommendation')}\n"
        f"MATCHED SKILLS: {', '.join(context.get('matched_skills', []))}\n"
        f"MISSING SKILLS: {', '.join(context.get('missing_skills', []))}\n"
        f"STRENGTHS: {'; '.join(context.get('strengths', []))}\n"
        f"CONCERNS: {'; '.join(context.get('concerns', []))}\n"
        f"TOTAL YEARS: {context.get('total_years')}\n"
        f"REPORT SUMMARY: {context.get('summary', '')}\n\n"
        f"RESUME:\n{context.get('resume_text', '')}"
    )


def generate_chat_answer(context: dict, question: str, history: list[dict] | None = None) -> str:
    """Return an assistant answer, routing to mock or the configured provider."""
    settings = get_settings()
    if settings.llm_provider == "mock":
        from app.core.mock_llm import mock_chat_answer

        return mock_chat_answer(context, question)

    # Real provider: build a short transcript + grounded context, then call.
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    messages = [SystemMessage(content=_SYSTEM),
                HumanMessage(content="CONTEXT:\n" + _render_context(context))]
    for turn in (history or [])[-_MAX_HISTORY:]:
        role = turn.get("role")
        content = turn.get("content", "")
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    messages.append(HumanMessage(content=question))

    try:
        result = chat_model_invoke(messages)
        return result
    except Exception:  # noqa: BLE001
        logger.exception("chat model call failed")
        raise


def chat_model_invoke(messages) -> str:
    """Thin seam around the real chat model (kept separate for easy patching)."""
    from app.core.llm import chat_model

    resp = chat_model().invoke(messages)
    content = getattr(resp, "content", resp)
    return content if isinstance(content, str) else str(content)
