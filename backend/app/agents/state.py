"""Shared state that flows through the LangGraph pipeline."""
from __future__ import annotations

from typing import Optional, TypedDict

from app.schemas.agent_io import (
    InterviewQuestion,
    MatchAnalysis,
    ParsedResume,
    ScoreResult,
    ScreeningReport,
)


class ScreeningState(TypedDict, total=False):
    # ---- inputs ----
    raw_resume_text: str
    job: dict  # {title, description, required_skills, min_years, seniority}

    # ---- produced by nodes ----
    parsed_resume: Optional[ParsedResume]
    match_analysis: Optional[MatchAnalysis]
    score: Optional[ScoreResult]
    interview_questions: Optional[list[InterviewQuestion]]
    report: Optional[ScreeningReport]

    # ---- bookkeeping ----
    errors: list[str]
