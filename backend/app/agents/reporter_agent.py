"""Agent 5 — Reporter. Synthesizes everything into a recruiter summary."""
from langchain_core.prompts import ChatPromptTemplate

from app.agents.state import ScreeningState
from app.core.llm import structured_llm
from app.schemas.agent_io import ScreeningReport

_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You write the recruiter-facing screening summary. Be decisive but fair. "
     "recommendation is 'advance', 'hold', or 'reject' based on score and fit. "
     "Use score >=70 leaning advance, 50-69 hold, <50 reject — but let serious "
     "missing core skills or seniority mismatch override. Keep the summary to one "
     "tight paragraph a busy recruiter can read in 15 seconds."),
    ("human",
     "JOB: {title} ({seniority})\n\nSCORE: {overall}/100 — {rationale}\n"
     "Breakdown: skills {s_skills}, experience {s_exp}, seniority {s_sen}, education {s_edu}\n\n"
     "Strengths: {strengths}\nConcerns: {concerns}\n"
     "Missing skills: {missing}"),
])


def write_report(state: ScreeningState) -> dict:
    ma = state.get("match_analysis")
    score = state.get("score")
    job = state["job"]
    if ma is None or score is None:
        return {"report": None, "errors": ["reporter: missing inputs"]}
    try:
        chain = _PROMPT | structured_llm(ScreeningReport, reasoning=True)
        result: ScreeningReport = chain.invoke({
            "title": job.get("title", ""),
            "seniority": job.get("seniority", ""),
            "overall": score.overall,
            "rationale": score.rationale,
            "s_skills": score.breakdown.skills,
            "s_exp": score.breakdown.experience,
            "s_sen": score.breakdown.seniority,
            "s_edu": score.breakdown.education,
            "strengths": "; ".join(ma.strengths),
            "concerns": "; ".join(ma.concerns),
            "missing": ", ".join(ma.missing_skills),
        })
        return {"report": result}
    except Exception as e:  # noqa: BLE001
        return {"report": None, "errors": [f"reporter: {e}"]}
