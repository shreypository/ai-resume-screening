"""API request/response models."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class JobCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    required_skills: list[str] = Field(default_factory=list, max_length=50)
    min_years: int = Field(0, ge=0, le=80)
    seniority: str = "mid"  # junior | mid | senior | lead

    @field_validator("title", "description")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str
    required_skills: list[str]
    min_years: int
    seniority: str
    created_at: datetime


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    category: str
    question: str
    rationale: str
    what_good_looks_like: str


class EvaluationSummary(BaseModel):
    """Row in the ranked dashboard list."""
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    candidate_id: uuid.UUID
    candidate_name: str
    status: str
    score: Optional[float]
    headline: Optional[str]
    recommendation: Optional[str]


class EvaluationDetail(BaseModel):
    """Full drill-down for one candidate."""
    id: uuid.UUID
    candidate_name: str
    candidate_email: str
    status: str
    score: Optional[float]
    parsed_resume: Optional[dict]
    match_analysis: Optional[dict]
    score_detail: Optional[dict]
    report: Optional[dict]
    questions: list[QuestionOut]
    error: Optional[str]


class UploadAccepted(BaseModel):
    evaluation_id: uuid.UUID
    candidate_id: uuid.UUID
    status: str


# --------------------------------------------------------------------------- #
# Phase 5 — recruiter intelligence
# --------------------------------------------------------------------------- #
class ComparisonRequest(BaseModel):
    """Compare 2+ evaluations belonging to the same job."""
    evaluation_ids: list[uuid.UUID] = Field(min_length=2, max_length=20)


class ExplainRankingRequest(BaseModel):
    """Explain why one evaluation ranks above another."""
    evaluation_id_a: uuid.UUID
    evaluation_id_b: uuid.UUID

    @field_validator("evaluation_id_b")
    @classmethod
    def _distinct(cls, v, info):
        if v == info.data.get("evaluation_id_a"):
            raise ValueError("the two evaluations must be different")
        return v


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: str
    content: str
    created_at: datetime


class ChatTurnOut(BaseModel):
    """The pair produced by one POST: the stored question + the answer."""
    question: ChatMessageOut
    answer: ChatMessageOut


# --------------------------------------------------------------------------- #
# Phase 6 — semantic search / RAG
# --------------------------------------------------------------------------- #
class GlobalChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ShortlistCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    query: str = Field(min_length=2, max_length=2000)

    @field_validator("name", "query")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ShortlistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    query: str
    created_at: datetime
