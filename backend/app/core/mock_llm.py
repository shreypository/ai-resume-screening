"""Mock LLM provider — deterministic, offline structured outputs.

Activated by ``LLM_PROVIDER=mock``. The goal is to exercise the *entire*
application (parse -> match -> score -> interview -> report, persistence and
ranking) with zero external API calls and zero cost.

How it plugs in
----------------
Agents never touch a provider directly; they call
``structured_llm(schema, reasoning=...)`` and pipe it after a prompt:

    chain = _PROMPT | structured_llm(MatchAnalysis)
    result = chain.invoke({...})

So ``structured_llm`` only has to return something that:
  * composes with ``|`` after a ChatPromptTemplate, and
  * returns an instance of ``schema`` from ``.invoke()``.

A ``RunnableLambda`` satisfies both. The lambda receives the *rendered* prompt
(a ``ChatPromptValue``), not the original dict, so the mock recovers the inputs
it needs by parsing the labelled lines the agent prompts already emit
(``Required skills: ...``, ``Matched: ...``, ``SCORE: 75/100``, etc.). This keeps
the agents and orchestrator completely unchanged.

Determinism
-----------
Every output is a pure function of its input — no randomness, no clocks. The
same resume + job always yields the same parse, scores and report, which is what
the success criteria ("must be repeatable") require and what makes the pipeline
testable.
"""
from __future__ import annotations

import re
from typing import Type, TypeVar

from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from app.schemas.agent_io import (
    EducationItem,
    ExperienceItem,
    InterviewQuestion,
    InterviewQuestionSet,
    MatchAnalysis,
    ParsedResume,
    QuestionCategory,
    Recommendation,
    ScoreBreakdown,
    ScoreResult,
    ScreeningReport,
)

T = TypeVar("T", bound=BaseModel)


# --------------------------------------------------------------------------- #
# Prompt-text recovery helpers
# --------------------------------------------------------------------------- #
def _to_text(prompt_value) -> str:
    """Flatten whatever the chain handed us into a single searchable string.

    In the pipeline this is always a ``ChatPromptValue`` (prompt | llm), but we
    also tolerate raw strings / message lists / dicts so the mock is robust if
    called directly in a test.
    """
    if prompt_value is None:
        return ""
    if isinstance(prompt_value, str):
        return prompt_value
    if hasattr(prompt_value, "to_messages"):
        return "\n".join(str(getattr(m, "content", m)) for m in prompt_value.to_messages())
    if isinstance(prompt_value, dict):
        return "\n".join(f"{k}: {v}" for k, v in prompt_value.items())
    if isinstance(prompt_value, (list, tuple)):
        return "\n".join(str(getattr(m, "content", m)) for m in prompt_value)
    return str(prompt_value)


def _field(text: str, label: str) -> str:
    """Return the value following the first line that starts with ``label``.

    ``label`` includes its trailing colon (e.g. ``"Skills:"``) so that
    ``"Required skills:"`` and ``"Missing skills:"`` never collide with a plain
    ``"Skills:"`` lookup.
    """
    needle = label.lower()
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith(needle):
            return s[len(label):].strip()
    return ""


def _csv(value: str) -> list[str]:
    """Split a comma- or semicolon-separated value into clean, de-duped items."""
    parts = re.split(r"[;,]", value)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        item = p.strip()
        key = item.lower()
        if item and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _int(text: str, pattern: str, default: int = 0) -> int:
    m = re.search(pattern, text, re.I)
    return int(m.group(1)) if m else default


# --------------------------------------------------------------------------- #
# Skill vocabulary used by the parser heuristic
# --------------------------------------------------------------------------- #
# Each entry maps lowercase surface forms -> canonical name. Detection is
# word-boundary based so "java" does not match "javascript".
_SKILLS: dict[str, str] = {
    "python": "Python", "java": "Java", "javascript": "JavaScript",
    "typescript": "TypeScript", "react": "React", "reactjs": "React",
    "angular": "Angular", "vue": "Vue", "node": "Node.js", "node.js": "Node.js",
    "nodejs": "Node.js", "django": "Django", "flask": "Flask",
    "fastapi": "FastAPI", "spring": "Spring", "go": "Go", "golang": "Go",
    "rust": "Rust", "c++": "C++", "c#": "C#", "ruby": "Ruby", "php": "PHP",
    "sql": "SQL", "postgresql": "PostgreSQL", "postgres": "PostgreSQL",
    "mysql": "MySQL", "mongodb": "MongoDB", "redis": "Redis",
    "aws": "AWS", "azure": "Azure", "gcp": "GCP", "docker": "Docker",
    "kubernetes": "Kubernetes", "k8s": "Kubernetes", "terraform": "Terraform",
    "git": "Git", "ci/cd": "CI/CD", "graphql": "GraphQL", "rest": "REST",
    "kafka": "Kafka", "spark": "Spark", "hadoop": "Hadoop",
    "tensorflow": "TensorFlow", "pytorch": "PyTorch", "pandas": "Pandas",
    "numpy": "NumPy", "scikit-learn": "scikit-learn", "machine learning": "Machine Learning",
    "nlp": "NLP", "html": "HTML", "css": "CSS", "linux": "Linux",
}

_DEGREE_RE = re.compile(
    r"\b(ph\.?d|doctorate|m\.?s\.?|m\.?sc|master'?s?|mba|"
    r"b\.?s\.?|b\.?sc|b\.?tech|b\.?e\.?|bachelor'?s?|associate'?s?)\b",
    re.I,
)
_INSTITUTION_RE = re.compile(r"(university|college|institute|school)", re.I)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(\+?\d[\d\-\s().]{7,}\d)")
_YEAR_RANGE_RE = re.compile(
    r"(19|20)\d{2}\s*[-–to]+\s*((19|20)\d{2}|present|current|now)", re.I
)


# --------------------------------------------------------------------------- #
# 1. Parser
# --------------------------------------------------------------------------- #
def _mock_parse(text: str) -> ParsedResume:
    # Strip the <resume>...</resume> wrapper the parser prompt adds.
    m = re.search(r"<resume>\s*(.*?)\s*</resume>", text, re.S | re.I)
    body = m.group(1) if m else text
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]

    email_m = _EMAIL_RE.search(body)
    email = email_m.group(0) if email_m else ""

    phone = ""
    for ph in _PHONE_RE.findall(body):
        digits = re.sub(r"\D", "", ph)
        if 9 <= len(digits) <= 15:
            phone = ph.strip()
            break

    # Name: first plausible line (no @, few words, no digits, not a header).
    name = ""
    for ln in lines[:8]:
        low = ln.lower()
        if "@" in ln or any(d.isdigit() for d in ln):
            continue
        if any(h in low for h in ("resume", "curriculum", "vitae", "cv")):
            continue
        words = ln.split()
        if 1 <= len(words) <= 4 and len(ln) <= 50:
            name = ln
            break

    # Skills: word-boundary scan against the vocabulary, preserving first-seen order.
    low_body = body.lower()
    skills: list[str] = []
    seen: set[str] = set()
    for surface, canonical in _SKILLS.items():
        pat = r"(?<![A-Za-z0-9+#.])" + re.escape(surface) + r"(?![A-Za-z0-9+#])"
        if re.search(pat, low_body) and canonical not in seen:
            seen.add(canonical)
            skills.append(canonical)

    # Experience: any line carrying a year range is treated as one entry.
    experience: list[ExperienceItem] = []
    total_years = 0.0
    for ln in lines:
        ym = _YEAR_RANGE_RE.search(ln)
        if not ym:
            continue
        start = ym.group(0)
        # crude duration estimate for total_years
        yrs = re.findall(r"(19|20)\d{2}", ln)
        if yrs:
            nums = [int(re.search(r"(19|20)\d{2}", y).group(0)) for y in
                    re.findall(r"((?:19|20)\d{2})", ln)]
            if "present" in ln.lower() or "current" in ln.lower():
                nums.append(2026)
            if len(nums) >= 2:
                total_years += max(0, max(nums) - min(nums))
        # split "Title at Company" / "Company — Title" best effort
        head = _YEAR_RANGE_RE.sub("", ln).strip(" -–,|")
        title, company = head, ""
        for sep in (" at ", " @ ", " - ", " — ", ", ", " | "):
            if sep in head:
                a, b = head.split(sep, 1)
                title, company = a.strip(), b.strip()
                break
        experience.append(ExperienceItem(
            company=company, title=title, start=start, end="", summary=""))

    # Education: lines mentioning a degree or an institution keyword.
    education: list[EducationItem] = []
    for ln in lines:
        deg_m = _DEGREE_RE.search(ln)
        inst_m = _INSTITUTION_RE.search(ln)
        if not (deg_m or inst_m):
            continue
        year_m = re.search(r"(19|20)\d{2}", ln)
        education.append(EducationItem(
            institution=ln if inst_m else "",
            degree=deg_m.group(0) if deg_m else "",
            field="",
            year=year_m.group(0) if year_m else "",
        ))
        if len(education) >= 3:
            break

    if total_years == 0.0 and experience:
        total_years = float(len(experience) * 2)  # fallback estimate

    summary = (
        f"{name or 'Candidate'} with approximately {int(total_years)} year(s) of "
        f"experience across {len(experience)} role(s); "
        f"{len(skills)} detected skill(s)."
    )

    return ParsedResume(
        full_name=name,
        email=email,
        phone=phone,
        location="",
        skills=skills,
        experience=experience,
        education=education,
        total_years_experience=round(total_years, 1),
        summary=summary,
    )


# --------------------------------------------------------------------------- #
# 2. Matcher
# --------------------------------------------------------------------------- #
def _mock_match(text: str) -> MatchAnalysis:
    required = _csv(_field(text, "Required skills:"))
    candidate = _csv(_field(text, "Skills:"))
    min_years = _int(text, r"Min years:\s*(\d+)", 0)
    total_years = int(round(float(re.search(r"Total years:\s*([\d.]+)", text).group(1))
                            if re.search(r"Total years:\s*([\d.]+)", text) else 0))

    cand_low = {c.lower() for c in candidate}
    matched, missing = [], []
    for req in required:
        if any(req.lower() in c or c in req.lower() for c in cand_low):
            matched.append(req)
        else:
            missing.append(req)
    transferable = [c for c in candidate if c.lower() not in
                    {r.lower() for r in required}][:5]

    coverage = len(matched) / len(required) if required else 0.5
    experience_relevance = int(round(40 + coverage * 50 + min(total_years, 10)))
    experience_relevance = max(0, min(100, experience_relevance))

    if total_years < min_years:
        seniority_fit = "under"
    elif total_years <= min_years + 5:
        seniority_fit = "match"
    else:
        seniority_fit = "over"

    strengths = [f"Demonstrated {s}" for s in matched[:4]] or \
        ["Relevant background for the role"]
    concerns = [f"No clear evidence of {s}" for s in missing[:4]]
    if seniority_fit == "under":
        concerns.append(f"Below the {min_years}+ years typically expected")

    notes = (
        f"Covers {len(matched)}/{len(required) or 0} required skills; "
        f"seniority fit: {seniority_fit}."
    )
    return MatchAnalysis(
        matched_skills=matched,
        missing_skills=missing,
        transferable_skills=transferable,
        experience_relevance=experience_relevance,
        seniority_fit=seniority_fit,
        strengths=strengths,
        concerns=concerns,
        notes=notes,
    )


# --------------------------------------------------------------------------- #
# 3. Scorer (per-dimension 0-100; the agent applies deterministic weights)
# --------------------------------------------------------------------------- #
_SENIORITY_SCORE = {"match": 90, "under": 55, "over": 65, "unknown": 60}


def _mock_score(text: str) -> ScoreResult:
    matched = _csv(_field(text, "Matched:"))
    missing = _csv(_field(text, "Missing:"))
    exp_rel = _int(text, r"Experience relevance:\s*(\d+)", 60)
    fit = (_field(text, "Seniority fit:") or "unknown").lower()

    total_req = len(matched) + len(missing)
    skills = int(round(100 * len(matched) / total_req)) if total_req else 60
    experience = max(0, min(100, exp_rel))
    seniority = _SENIORITY_SCORE.get(fit, 60)
    education = 70  # deterministic baseline; resume detail is not in this prompt

    rationale = (
        f"Skills coverage {skills}/100 ({len(matched)} matched, {len(missing)} "
        f"missing), experience relevance {experience}/100, seniority fit '{fit}'."
    )
    # `overall` is recomputed by the scorer agent from the weights; left 0 here.
    return ScoreResult(
        overall=0,
        breakdown=ScoreBreakdown(
            skills=skills, experience=experience,
            seniority=seniority, education=education,
        ),
        rationale=rationale,
    )


# --------------------------------------------------------------------------- #
# 4. Interviewer (5-10 questions tailored to detected skills/gaps)
# --------------------------------------------------------------------------- #
def _mock_interview(text: str) -> InterviewQuestionSet:
    matched = _csv(_field(text, "Matched skills:"))
    missing = _csv(_field(text, "Missing skills:"))

    questions: list[InterviewQuestion] = []

    for skill in matched[:3]:
        questions.append(InterviewQuestion(
            category=QuestionCategory.technical,
            question=f"Walk me through a non-trivial problem you solved using {skill}.",
            rationale=f"Verify the claimed {skill} experience is hands-on, not surface level.",
            what_good_looks_like=f"Concrete project detail, trade-offs, and depth in {skill}.",
        ))

    behavioral = [
        ("Describe a time you disagreed with a teammate on a technical decision. "
         "How did you resolve it?",
         "Probe collaboration and communication under conflict.",
         "Owns their part, listens, reaches a reasoned outcome."),
        ("Tell me about a project that slipped. What did you change afterward?",
         "Assess ownership and learning from failure.",
         "Honest reflection plus a concrete process change."),
    ]
    for q, why, good in behavioral:
        questions.append(InterviewQuestion(
            category=QuestionCategory.behavioral, question=q,
            rationale=why, what_good_looks_like=good,
        ))

    for skill in (missing or ["a core required skill"])[:3]:
        questions.append(InterviewQuestion(
            category=QuestionCategory.gap,
            question=f"This role relies on {skill}. How would you ramp up, and where "
                     f"have you used something close to it?",
            rationale=f"Test ability to close the {skill} gap and any transferable basis.",
            what_good_looks_like=f"A credible learning path and adjacent {skill} experience.",
        ))

    # Clamp to the 5-10 window required by the spec.
    if len(questions) < 5:
        for skill in matched[:5 - len(questions)] or ["the core stack"]:
            questions.append(InterviewQuestion(
                category=QuestionCategory.technical,
                question=f"How do you keep your {skill} skills current?",
                rationale="Fill out the question set to the minimum of five.",
                what_good_looks_like="Specific, recent examples.",
            ))
    questions = questions[:10]

    return InterviewQuestionSet(questions=questions)


# --------------------------------------------------------------------------- #
# 5. Reporter (templated strengths / risks / recommendation)
# --------------------------------------------------------------------------- #
def _mock_report(text: str) -> ScreeningReport:
    overall = _int(text, r"SCORE:\s*(\d+)\s*/\s*100", 0)
    strengths = _csv(_field(text, "Strengths:"))
    concerns = _csv(_field(text, "Concerns:"))
    missing = _csv(_field(text, "Missing skills:"))

    if overall >= 70 and not missing[:1]:
        rec, verdict = Recommendation.advance, "Strong fit"
    elif overall >= 70:
        rec, verdict = Recommendation.advance, "Good fit with minor gaps"
    elif overall >= 50:
        rec, verdict = Recommendation.hold, "Partial fit"
    else:
        rec, verdict = Recommendation.reject, "Weak fit"

    headline = f"{verdict} — {overall}/100"
    top_strengths = strengths[:3] or ["Relevant overall background"]
    top_risks = (concerns[:2] + [f"Missing: {m}" for m in missing[:2]])[:3]
    if not top_risks:
        top_risks = ["No major risks surfaced"]

    summary = (
        f"Scored {overall}/100. {verdict}. "
        f"Key strengths: {', '.join(top_strengths)}. "
        + (f"Watch-outs: {', '.join(top_risks)}. " if top_risks else "")
        + f"Recommendation: {rec.value}."
    )

    return ScreeningReport(
        headline=headline,
        summary=summary,
        recommendation=rec,
        top_strengths=top_strengths,
        top_risks=top_risks,
    )


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #
_DISPATCH = {
    ParsedResume: _mock_parse,
    MatchAnalysis: _mock_match,
    ScoreResult: _mock_score,
    InterviewQuestionSet: _mock_interview,
    ScreeningReport: _mock_report,
}


# --------------------------------------------------------------------------- #
# Free-text mock for the recruiter chat (LLM_PROVIDER=mock)
# --------------------------------------------------------------------------- #
# Intent -> keywords that route a recruiter's question to a templated answer.
_CHAT_INTENTS: list[tuple[str, tuple[str, ...]]] = [
    ("leadership", ("leadership", "lead", "manage", "mentor", "team")),
    ("backend", ("backend", "back-end", "api", "server", "database", "microservice")),
    ("frontend", ("frontend", "front-end", "ui", "react", "css")),
    ("projects", ("project", "built", "shipped", "portfolio")),
    ("concerns", ("concern", "risk", "weak", "worried", "red flag", "downside")),
    ("summary", ("summarize", "summary", "30 second", "overview", "tl;dr", "brief")),
    ("fit", ("succeed", "good fit", "right fit", "would they", "culture", "thrive")),
    ("skills", ("skill", "technolog", "stack", "proficient", "experienced in")),
    ("experience", ("experience", "years", "background", "history", "worked")),
]


def _bullets(items, empty="none noted") -> str:
    items = [i for i in items if i]
    return "; ".join(items) if items else empty


def mock_chat_answer(context: dict, question: str) -> str:
    """Deterministic recruiter-chat answer grounded in the evaluation context.

    Pure function of (context, question): the same inputs always produce the same
    answer, so chat works offline and is exactly reproducible in tests.
    """
    q = (question or "").lower()
    name = context.get("name") or "This candidate"
    matched = context.get("matched_skills") or []
    missing = context.get("missing_skills") or []
    strengths = context.get("strengths") or []
    concerns = context.get("concerns") or []
    score = context.get("score")
    rec = context.get("recommendation")
    years = context.get("total_years") or 0
    resume = (context.get("resume_text") or "").lower()

    intent = next((name_ for name_, kws in _CHAT_INTENTS if any(k in q for k in kws)),
                  "general")

    if intent == "leadership":
        signals = [w for w in ("lead", "led", "manager", "mentor", "principal", "head of")
                   if w in resume]
        lead_strengths = [s for s in strengths if any(
            k in s.lower() for k in ("lead", "mentor", "manage", "team"))]
        if signals or lead_strengths:
            return (f"{name} shows leadership signals: "
                    f"{_bullets(lead_strengths or [f'resume mentions: {s}' for s in signals])}. "
                    f"Probe scope (team size, ownership) in the interview.")
        return (f"No explicit leadership experience surfaced for {name}. "
                f"If leadership is required, treat this as a gap to explore.")

    if intent in ("backend", "frontend", "projects", "skills"):
        domain = {"backend": "backend engineering", "frontend": "frontend work",
                  "projects": "project work", "skills": "technical skills"}[intent]
        return (f"For {domain}, {name} demonstrates: {_bullets(matched, 'no directly matched skills')}. "
                f"Detected gaps: {_bullets(missing, 'none')}. "
                f"Strengths on file: {_bullets(strengths)}.")

    if intent == "concerns":
        return (f"Concerns for {name}: {_bullets(concerns, 'none flagged by the analysis')}. "
                f"Missing required skills: {_bullets(missing, 'none')}. "
                f"Weigh these against an overall score of {score}.")

    if intent == "summary":
        return (f"{name} — {context.get('headline') or 'screening summary'}. "
                f"{context.get('summary') or f'~{int(years)} years experience; '}"
                f"matched skills: {_bullets(matched)}. "
                f"Score {score}/100, recommendation: {rec or 'n/a'}.")

    if intent == "fit":
        verdict = ("a strong fit" if (score or 0) >= 70 else
                   "a partial fit" if (score or 0) >= 50 else "a weak fit")
        return (f"Based on the screening, {name} looks like {verdict} "
                f"(score {score}/100, recommendation {rec or 'n/a'}). "
                f"Strengths: {_bullets(strengths)}. Watch-outs: {_bullets(concerns or missing)}.")

    if intent == "experience":
        return (f"{name} has approximately {int(years)} year(s) of experience. "
                f"Relevance to this role rates {context.get('experience_relevance', 0)}/100, "
                f"with matched skills: {_bullets(matched)}.")

    # general fallback
    return (f"{name}: score {score}/100, recommendation {rec or 'n/a'}. "
            f"Matched skills: {_bullets(matched)}. Missing: {_bullets(missing, 'none')}. "
            f"Ask about leadership, projects, concerns, or overall fit for more detail.")


def mock_global_chat_answer(question: str, retrieved: list[dict]) -> str:
    """Deterministic global (talent-pool) chat answer grounded in retrieved candidates.

    ``retrieved`` is the ranked list of candidate metadata (name, skills, score,
    similarity, missing_skills, recommendation). Pure function of its inputs.
    """
    q = (question or "").lower()
    if not retrieved:
        return ("No candidates are available to answer that yet — upload and screen "
                "some resumes first.")

    # Which skills mentioned in the question actually appear in the pool?
    all_skills = {s.lower(): s for c in retrieved for s in (c.get("skills") or [])}
    asked = [disp for low, disp in all_skills.items() if low in q]

    top = retrieved[:5]
    listing = "; ".join(
        f"{c.get('name')} (sim {round(c.get('similarity', 0), 2)}, score {c.get('score')})"
        for c in top
    )

    if asked:
        have = [c.get("name") for c in retrieved
                if {s.lower() for s in (c.get("skills") or [])} & {a.lower() for a in asked}]
        names = ", ".join(have[:8]) if have else "none in the current pool"
        return (f"Candidates with {', '.join(asked)}: {names}. "
                f"Most relevant overall: {listing}.")

    if any(w in q for w in ("strongest", "best", "top", "most experienced")):
        leader = top[0]
        return (f"The strongest match is {leader.get('name')} "
                f"(similarity {round(leader.get('similarity', 0), 2)}, "
                f"score {leader.get('score')}/100). Runners-up: {listing}.")

    if "similar to" in q:
        return (f"By profile similarity, the closest candidates are: {listing}.")

    # generic / role-fit
    return (f"Top candidates for '{question.strip()}': {listing}.")


def mock_structured_llm(schema: Type[T], *, reasoning: bool = True) -> RunnableLambda:
    """Return a Runnable that emits a deterministic mock instance of ``schema``.

    Drop-in replacement for ``structured_llm`` when ``LLM_PROVIDER=mock``. The
    ``reasoning`` flag is accepted for signature parity but unused — mock outputs
    do not depend on which model would have run.
    """
    handler = _DISPATCH.get(schema)
    if handler is None:
        raise ValueError(f"mock provider has no generator for schema {schema!r}")
    return RunnableLambda(lambda prompt_value: handler(_to_text(prompt_value)))
