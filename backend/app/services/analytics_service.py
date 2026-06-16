"""Feature 5 — Recruiter Analytics + Feature 6 — Job Insights.

Both are deterministic aggregations over a job's candidate views (see
``candidate_view.build_view``). Analytics answers "how is this pipeline doing?"
(counts, score stats, advance/hold/reject rates, top & most-missing skills).
Insights answers "what does this candidate pool tell me about my job posting?"
(common skills, skill shortages, score distribution).

No LLM is involved, so everything works identically under ``LLM_PROVIDER=mock``.
"""
from __future__ import annotations

from collections import Counter

_REC_BUCKETS = ("advance", "hold", "reject")


def _round(x: float, n: int = 1) -> float:
    return round(x, n)


def _counter_top(items, n=None):
    """Case-insensitive frequency count preserving first-seen display casing."""
    display: dict[str, str] = {}
    counts: Counter[str] = Counter()
    for it in items:
        key = it.strip().lower()
        if not key:
            continue
        display.setdefault(key, it.strip())
        counts[key] += 1
    ordered = counts.most_common(n)
    return [{"skill": display[k], "count": c} for k, c in ordered]


def compute_analytics(views: list[dict]) -> dict:
    """Recruiter dashboard metrics for one job."""
    total = len(views)
    scored = [v for v in views if v.get("score") is not None]
    scores = [v["score"] for v in scored]

    rec_counts = Counter()
    for v in scored:
        rec = (v.get("recommendation") or "").lower()
        if rec in _REC_BUCKETS:
            rec_counts[rec] += 1

    n_scored = len(scored)
    rates = {
        b: (_round(100 * rec_counts[b] / n_scored) if n_scored else 0.0)
        for b in _REC_BUCKETS
    }

    matched_all = [s for v in scored for s in v.get("matched_skills", [])]
    missing_all = [s for v in scored for s in v.get("missing_skills", [])]

    status_counts = Counter(v.get("status", "unknown") for v in views)

    return {
        "total_candidates": total,
        "scored_candidates": n_scored,
        "average_score": _round(sum(scores) / n_scored) if n_scored else 0.0,
        "highest_score": max(scores) if scores else None,
        "lowest_score": min(scores) if scores else None,
        "advance_rate": rates["advance"],
        "hold_rate": rates["hold"],
        "reject_rate": rates["reject"],
        "recommendation_counts": {b: rec_counts[b] for b in _REC_BUCKETS},
        "status_counts": dict(status_counts),
        "top_skills": _counter_top(matched_all, 10),
        "most_missing_skills": _counter_top(missing_all, 10),
    }


# Score distribution buckets for the insights view.
_BANDS = [
    ("strong (70-100)", 70, 100),
    ("moderate (50-69)", 50, 69),
    ("weak (0-49)", 0, 49),
]


def compute_insights(views: list[dict], required_skills: list[str] | None = None) -> dict:
    """Job-level insights to help recruiters refine the posting."""
    required_skills = required_skills or []
    scored = [v for v in views if v.get("score") is not None]
    n = len(scored)

    matched_all = [s for v in scored for s in v.get("matched_skills", [])]
    missing_all = [s for v in scored for s in v.get("missing_skills", [])]

    common_skills = _counter_top(matched_all, 10)
    common_missing = _counter_top(missing_all, 10)

    # Skill shortage: required skills that few candidates actually have.
    shortages = []
    if required_skills and n:
        have_counts = Counter()
        for v in scored:
            have = {s.lower() for s in v.get("matched_skills", [])}
            for req in required_skills:
                if req.lower() in have:
                    have_counts[req.lower()] += 1
        for req in required_skills:
            have = have_counts[req.lower()]
            pct = _round(100 * have / n)
            if pct < 50:  # fewer than half the pool covers it -> a shortage
                shortages.append({
                    "skill": req,
                    "candidates_with": have,
                    "coverage_pct": pct,
                })
        shortages.sort(key=lambda s: s["coverage_pct"])

    # Score distribution bands.
    distribution = []
    for label, lo, hi in _BANDS:
        c = sum(1 for v in scored if lo <= (v["score"] or 0) <= hi)
        distribution.append({"band": label, "count": c})

    return {
        "scored_candidates": n,
        "common_candidate_skills": common_skills,
        "common_missing_skills": common_missing,
        "skill_shortages": shortages,
        "score_distribution": distribution,
    }
