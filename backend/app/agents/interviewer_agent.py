"""Agent 4 — Interviewer. Strengths + gaps -> tailored interview questions."""
from langchain_core.prompts import ChatPromptTemplate

from app.agents.state import ScreeningState
from app.core.llm import structured_llm
from app.schemas.agent_io import InterviewQuestionSet

_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "Generate 6 interview questions tailored to THIS candidate and job. Mix:\n"
     "- 2 technical (verify claimed strengths go beyond surface level)\n"
     "- 2 behavioral (role-relevant situations)\n"
     "- 2 gap-probing (test missing/weak skills or transferable claims)\n"
     "For each, give a short rationale and what a strong answer looks like. "
     "Questions must be specific to this candidate, never generic."),
    ("human",
     "JOB: {title} ({seniority})\nRequired skills: {required_skills}\n\n"
     "CANDIDATE strengths: {strengths}\nConcerns: {concerns}\n"
     "Matched skills: {matched}\nMissing skills: {missing}"),
])


def generate_questions(state: ScreeningState) -> dict:
    ma = state.get("match_analysis")
    job = state["job"]
    if ma is None:
        return {"interview_questions": None, "errors": ["interviewer: no match analysis"]}
    try:
        chain = _PROMPT | structured_llm(InterviewQuestionSet, reasoning=True)
        result: InterviewQuestionSet = chain.invoke({
            "title": job.get("title", ""),
            "seniority": job.get("seniority", ""),
            "required_skills": ", ".join(job.get("required_skills", [])),
            "strengths": "; ".join(ma.strengths),
            "concerns": "; ".join(ma.concerns),
            "matched": ", ".join(ma.matched_skills),
            "missing": ", ".join(ma.missing_skills),
        })
        return {"interview_questions": result.questions}
    except Exception as e:  # noqa: BLE001
        return {"interview_questions": None, "errors": [f"interviewer: {e}"]}
