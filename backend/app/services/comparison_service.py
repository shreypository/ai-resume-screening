"""Feature 1 (Candidate Comparison) + Feature 4 (Explain Ranking).

Pure, deterministic analysis over a list of candidate views (see
``candidate_view.build_view``). No LLM call is required — comparing structured
evaluations is exactly the kind of auditable, reproducible reasoning recruiters
need, and it works identically under ``LLM_PROVIDER=mock``.

``compare_candidates`` produces an overall ranking plus per-candidate
superlatives ("best backend skills", "best leadership experience", ...) and a
single hiring recommendation. ``explain_ranking`` justifies why one candidate
ranks above another, with concrete score deltas.
"""
from __future__ import annotations

# Dimension -> human label, used for superlative callouts.
_DIMENSIONS = {
    "skills": "strongest skills match",
    "experience": "most relevant experience",
    "seniority": "best seniority fit",
    "education": "strongest education",
}

# Keyword buckets for qualitative superlatives, scanned over skills/strengths.
_THEMES = {
    "leadership": ("lead", "leader", "manage", "mentor", "principal", "head", "director"),
    "backend": ("backend", "api", "python", "java", "go", "microservice", "database", "sql"),
    "frontend": ("frontend", "react", "vue", "angular", "css", "ui", "ux"),
    "data": ("data", "ml", "machine learning", "spark", "kafka", "analytics", "pipeline"),
    "devops": ("docker", "kubernetes", "terraform", "aws", "azure", "gcp", "ci/cd"),
}


def _theme_score(view: dict, keywords: tuple[str, ...]) -> int:
    """How strongly a candidate exhibits a theme (skills + strengths overlap)."""
    haystack = " ".join(
        [*view.get("matched_skills", []), *view.get("skills", []),
         *view.get("strengths", [])]
    ).lower()
    return sum(1 for kw in keywords if kw in haystack)


def _sort_key(v: dict):
    # Score desc, then experience relevance desc, then name asc for stability.
    return (-(v.get("score") or 0), -(v.get("experience_relevance") or 0), v.get("name", ""))


def compare_candidates(views: list[dict]) -> dict:
    """Compare candidates and return ranking + comparisons + a recommendation."""
    completed = [v for v in views if v.get("score") is not None]
    ranked = sorted(completed, key=_sort_key)

    ranking = [
        {
            "rank": i + 1,
            "evaluation_id": v["evaluation_id"],
            "candidate_id": v.get("candidate_id"),
            "name": v["name"],
            "score": v["score"],
            "recommendation": v.get("recommendation"),
        }
        for i, v in enumerate(ranked)
    ]

    # Per-dimension superlatives ("Candidate A — strongest skills match").
    dimension_leaders = {}
    for dim, label in _DIMENSIONS.items():
        best = max(
            ranked, key=lambda v: v["breakdown"].get(dim, 0), default=None
        )
        if best and best["breakdown"].get(dim, 0) > 0:
            dimension_leaders[dim] = {
                "label": label, "name": best["name"],
                "evaluation_id": best["evaluation_id"],
                "value": best["breakdown"][dim],
            }

    # Thematic superlatives ("best leadership experience", "best backend skills").
    highlights = []
    for theme, keywords in _THEMES.items():
        scored = [(v, _theme_score(v, keywords)) for v in ranked]
        best, n = max(scored, key=lambda t: t[1], default=(None, 0))
        if best and n > 0:
            highlights.append({
                "theme": theme,
                "name": best["name"],
                "evaluation_id": best["evaluation_id"],
                "note": f"Best {theme} ({n} signal{'s' if n > 1 else ''})",
            })

    # Strength / weakness / missing-skill comparison, per candidate.
    comparison = [
        {
            "evaluation_id": v["evaluation_id"],
            "name": v["name"],
            "score": v["score"],
            "top_strengths": v.get("strengths", [])[:3],
            "top_concerns": v.get("concerns", [])[:3],
            "missing_skills": v.get("missing_skills", []),
            "matched_count": len(v.get("matched_skills", [])),
        }
        for v in ranked
    ]

    # Skills missing from EVERY candidate — a likely gap in the talent pool.
    common_missing = []
    if ranked:
        sets = [{s.lower() for s in v.get("missing_skills", [])} for v in ranked]
        shared = set.intersection(*sets) if sets else set()
        # preserve original casing from the first candidate that lists it
        seen = set()
        for v in ranked:
            for s in v.get("missing_skills", []):
                if s.lower() in shared and s.lower() not in seen:
                    seen.add(s.lower())
                    common_missing.append(s)

    winner = ranked[0] if ranked else None
    recommendation = None
    if winner:
        runner_up = ranked[1] if len(ranked) > 1 else None
        margin = (winner["score"] - runner_up["score"]) if runner_up else None
        reasons = []
        if winner.get("matched_skills"):
            reasons.append(f"covers {len(winner['matched_skills'])} required skill(s)")
        if winner.get("seniority_fit") == "match":
            reasons.append("seniority matches the role")
        if winner.get("experience_relevance", 0) >= 60:
            reasons.append("strong experience relevance")
        recommendation = {
            "evaluation_id": winner["evaluation_id"],
            "candidate_id": winner.get("candidate_id"),
            "name": winner["name"],
            "score": winner["score"],
            "margin_over_runner_up": margin,
            "reasons": reasons or ["highest overall score"],
        }

    return {
        "count": len(ranked),
        "skipped": [v["evaluation_id"] for v in views if v.get("score") is None],
        "ranking": ranking,
        "dimension_leaders": dimension_leaders,
        "highlights": highlights,
        "comparison": comparison,
        "common_missing_skills": common_missing,
        "recommendation": recommendation,
    }


# --------------------------------------------------------------------------- #
# Feature 4 — Explain ranking (pairwise)
# --------------------------------------------------------------------------- #
_DELTA_LABELS = {
    "skills": "more required skills",
    "experience": "stronger experience relevance",
    "seniority": "better seniority match",
    "education": "stronger education",
}


def explain_ranking(higher: dict, lower: dict) -> dict:
    """Explain why ``higher`` ranks above ``lower`` with concrete score deltas.

    The caller passes the two views; if they were given out of order we swap them
    so the explanation always reads top-vs-bottom.
    """
    a, b = higher, lower
    if (a.get("score") or 0) < (b.get("score") or 0):
        a, b = b, a

    overall_delta = (a.get("score") or 0) - (b.get("score") or 0)

    deltas = []
    for dim, label in _DELTA_LABELS.items():
        d = a["breakdown"].get(dim, 0) - b["breakdown"].get(dim, 0)
        if d != 0:
            deltas.append({
                "dimension": dim,
                "label": label,
                "delta": d,
                "higher": a["breakdown"].get(dim, 0),
                "lower": b["breakdown"].get(dim, 0),
            })
    deltas.sort(key=lambda x: -abs(x["delta"]))

    # Skill coverage difference (set comparison, not just counts).
    b_sk = {s.lower() for s in b.get("matched_skills", [])}
    extra_for_a = [s for s in a.get("matched_skills", []) if s.lower() not in b_sk]

    reasons = []
    for d in deltas:
        if d["delta"] > 0:
            reasons.append(f"{d['label']} (+{d['delta']})")
    if extra_for_a:
        reasons.append("has additional matched skills: " + ", ".join(extra_for_a[:5]))
    if a.get("seniority_fit") == "match" and b.get("seniority_fit") != "match":
        reasons.append("seniority fits the role where the other does not")
    if not reasons:
        reasons.append("marginally higher overall score")

    return {
        "higher": {"evaluation_id": a["evaluation_id"], "name": a["name"], "score": a["score"]},
        "lower": {"evaluation_id": b["evaluation_id"], "name": b["name"], "score": b["score"]},
        "overall_delta": overall_delta,
        "score_deltas": deltas,
        "extra_matched_skills": extra_for_a,
        "reasons": reasons,
        "summary": (
            f"{a['name']} scored {overall_delta} point(s) higher than {b['name']} — "
            + "; ".join(reasons[:3]) + "."
        ),
    }
