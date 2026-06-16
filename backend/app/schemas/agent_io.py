"""Pydantic contracts for agent inputs/outputs.

Each agent returns one of these models via LangChain's `with_structured_output`,
so the LLM is forced to produce valid, typed JSON. These doubles as the API's
detail payloads (stored as jsonb).
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


# ---- 1. Parser ----
class ExperienceItem(BaseModel):
    company: str = ""
    title: str = ""
    start: str = Field("", description="e.g. 'Jan 2021' or '2021'")
    end: str = Field("", description="'Present' if current")
    summary: str = ""


class EducationItem(BaseModel):
    institution: str = ""
    degree: str = ""
    field: str = ""
    year: str = ""


class ParsedResume(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    skills: list[str] = Field(default_factory=list)
    experience: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    total_years_experience: float = 0.0
    summary: str = Field("", description="2-3 sentence professional summary")


# ---- 2. Matcher ----
class MatchAnalysis(BaseModel):
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    transferable_skills: list[str] = Field(default_factory=list)
    experience_relevance: int = Field(
        0, ge=0, le=100, description="How relevant the work history is to this role"
    )
    seniority_fit: str = Field(
        "unknown", description="under | match | over"
    )
    strengths: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    notes: str = ""


# ---- 3. Scorer ----
class ScoreBreakdown(BaseModel):
    skills: int = Field(0, ge=0, le=100)
    experience: int = Field(0, ge=0, le=100)
    seniority: int = Field(0, ge=0, le=100)
    education: int = Field(0, ge=0, le=100)


class ScoreResult(BaseModel):
    overall: int = Field(0, ge=0, le=100, description="weighted overall score")
    breakdown: ScoreBreakdown
    rationale: str = Field("", description="why this score, 2-3 sentences")


# ---- 4. Interviewer ----
class QuestionCategory(str, Enum):
    technical = "technical"
    behavioral = "behavioral"
    gap = "gap"  # probes a missing/weak area


class InterviewQuestion(BaseModel):
    category: QuestionCategory
    question: str
    rationale: str = Field("", description="what this question is trying to learn")
    what_good_looks_like: str = ""


class InterviewQuestionSet(BaseModel):
    questions: list[InterviewQuestion] = Field(default_factory=list)


# ---- 5. Reporter ----
class Recommendation(str, Enum):
    advance = "advance"
    hold = "hold"
    reject = "reject"


class ScreeningReport(BaseModel):
    headline: str = Field("", description="one-line verdict")
    summary: str = Field("", description="recruiter-facing paragraph")
    recommendation: Recommendation = Recommendation.hold
    top_strengths: list[str] = Field(default_factory=list)
    top_risks: list[str] = Field(default_factory=list)
