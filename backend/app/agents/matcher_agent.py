"""Agent 2 — Matcher. Parsed profile + job -> match analysis."""
from langchain_core.prompts import ChatPromptTemplate

from app.agents.state import ScreeningState
from app.core.llm import structured_llm
from app.schemas.agent_io import MatchAnalysis

_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You are a technical recruiter comparing a candidate against a job. "
     "Identify which required skills the candidate clearly has (matched_skills), "
     "which are absent (missing_skills), and adjacent skills that could transfer "
     "(transferable_skills). Judge experience_relevance 0-100 based on how close "
     "their past work is to this role's domain and responsibilities. "
     "seniority_fit is 'under', 'match', or 'over' relative to required years and level. "
     "Be specific and evidence-based in strengths/concerns."),
    ("human",
     "JOB\nTitle: {title}\nSeniority: {seniority}\nMin years: {min_years}\n"
     "Required skills: {required_skills}\nDescription:\n{description}\n\n"
     "CANDIDATE\nTotal years: {total_years}\nSkills: {skills}\n"
     "Experience: {experience}\nSummary: {summary}"),
])


def match_candidate(state: ScreeningState) -> dict:
    parsed = state.get("parsed_resume")
    job = state["job"]
    if parsed is None:
        return {"match_analysis": None, "errors": ["matcher: no parsed resume"]}
    try:
        chain = _PROMPT | structured_llm(MatchAnalysis, reasoning=True)
        result: MatchAnalysis = chain.invoke({
            "title": job.get("title", ""),
            "seniority": job.get("seniority", ""),
            "min_years": job.get("min_years", 0),
            "required_skills": ", ".join(job.get("required_skills", [])),
            "description": job.get("description", ""),
            "total_years": parsed.total_years_experience,
            "skills": ", ".join(parsed.skills),
            "experience": "; ".join(
                f"{e.title} @ {e.company} ({e.start}-{e.end})" for e in parsed.experience
            ),
            "summary": parsed.summary,
        })
        return {"match_analysis": result}
    except Exception as e:  # noqa: BLE001
        return {"match_analysis": None, "errors": [f"matcher: {e}"]}
