"""LangGraph orchestrator wiring the five agents into one screening pipeline.

Flow:  parse -> match -> score -> interview -> report -> END

The graph is compiled once at import and reused. `run_screening` is the single
entry point the service layer calls.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agents.interviewer_agent import generate_questions
from app.agents.matcher_agent import match_candidate
from app.agents.parser_agent import parse_resume
from app.agents.reporter_agent import write_report
from app.agents.scorer_agent import score_candidate
from app.agents.state import ScreeningState
from app.core.logging import get_logger, log_agent

logger = get_logger("app.agents.orchestrator")


def _build_graph():
    g = StateGraph(ScreeningState)
    # Node identifiers must NOT collide with state keys (LangGraph rejects a node
    # named the same as a channel). The state has keys `score` and `report`, so
    # those two nodes use distinct names (`scoring`, `reporting`). The flow is
    # unchanged. Each node is wrapped so every agent's execution is logged.
    g.add_node("parse", log_agent("parse")(parse_resume))
    g.add_node("match", log_agent("match")(match_candidate))
    g.add_node("scoring", log_agent("scoring")(score_candidate))
    g.add_node("interview", log_agent("interview")(generate_questions))
    g.add_node("reporting", log_agent("reporting")(write_report))

    g.add_edge(START, "parse")
    g.add_edge("parse", "match")
    g.add_edge("match", "scoring")
    g.add_edge("scoring", "interview")
    g.add_edge("interview", "reporting")
    g.add_edge("reporting", END)
    return g.compile()


# compiled once, reused across requests
SCREENING_GRAPH = _build_graph()


def run_screening(raw_resume_text: str, job: dict) -> ScreeningState:
    """Execute the full pipeline synchronously and return the final state."""
    initial: ScreeningState = {
        "raw_resume_text": raw_resume_text,
        "job": job,
        "errors": [],
    }
    logger.info("screening pipeline start (job='%s')", job.get("title", ""))
    final = SCREENING_GRAPH.invoke(initial)
    logger.info(
        "screening pipeline done (errors=%d)", len(final.get("errors") or [])
    )
    return final
