"""Agent 3 — Scorer. Match analysis -> weighted 0-100 score.

The LLM scores each dimension; the *weighting* is deterministic Python so the
overall number is auditable and consistent run-to-run. Weights live in config.
"""
from langchain_core.prompts import ChatPromptTemplate

from app.agents.state import ScreeningState
from app.core.llm import structured_llm
from app.schemas.agent_io import ScoreBreakdown, ScoreResult

# transparent rubric weights (sum = 1.0)
WEIGHTS = {"skills": 0.40, "experience": 0.30, "seniority": 0.20, "education": 0.10}

_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "Score this candidate against the job on four dimensions, each 0-100:\n"
     "- skills: coverage of required skills (weight missing core skills heavily)\n"
     "- experience: relevance and depth of work history\n"
     "- seniority: fit to the required level (penalize both under and over)\n"
     "- education: relevance of credentials (low weight; don't over-penalize)\n"
     "Return only the breakdown and a short rationale. Do NOT compute the overall — "
     "that is weighted separately."),
    ("human",
     "JOB required skills: {required_skills}\nSeniority: {seniority}\n\n"
     "MATCH ANALYSIS\nMatched: {matched}\nMissing: {missing}\n"
     "Transferable: {transferable}\nExperience relevance: {exp_rel}\n"
     "Seniority fit: {sen_fit}\nStrengths: {strengths}\nConcerns: {concerns}"),
])


def score_candidate(state: ScreeningState) -> dict:
    ma = state.get("match_analysis")
    job = state["job"]
    if ma is None:
        return {"score": None, "errors": ["scorer: no match analysis"]}
    try:
        chain = _PROMPT | structured_llm(ScoreResult, reasoning=True)
        raw: ScoreResult = chain.invoke({
            "required_skills": ", ".join(job.get("required_skills", [])),
            "seniority": job.get("seniority", ""),
            "matched": ", ".join(ma.matched_skills),
            "missing": ", ".join(ma.missing_skills),
            "transferable": ", ".join(ma.transferable_skills),
            "exp_rel": ma.experience_relevance,
            "sen_fit": ma.seniority_fit,
            "strengths": "; ".join(ma.strengths),
            "concerns": "; ".join(ma.concerns),
        })
        b: ScoreBreakdown = raw.breakdown
        overall = round(
            b.skills * WEIGHTS["skills"]
            + b.experience * WEIGHTS["experience"]
            + b.seniority * WEIGHTS["seniority"]
            + b.education * WEIGHTS["education"]
        )
        return {"score": ScoreResult(overall=overall, breakdown=b, rationale=raw.rationale)}
    except Exception as e:  # noqa: BLE001
        return {"score": None, "errors": [f"scorer: {e}"]}
