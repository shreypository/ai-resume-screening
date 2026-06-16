"""analytics_service — recruiter analytics (F5) + job insights (F6)."""
from app.services.analytics_service import compute_analytics, compute_insights
from tests._intel_factories import view


def _pool():
    return [
        view(name="A", score=90, recommendation="advance",
             matched_skills=["Python", "AWS"], missing_skills=["Kafka"]),
        view(name="B", score=60, recommendation="hold",
             matched_skills=["Python"], missing_skills=["Kafka", "AWS"]),
        view(name="C", score=40, recommendation="reject",
             matched_skills=[], missing_skills=["Python", "AWS", "Kafka"]),
    ]


def test_analytics_basic_stats():
    out = compute_analytics(_pool())
    assert out["total_candidates"] == 3
    assert out["scored_candidates"] == 3
    assert out["highest_score"] == 90
    assert out["lowest_score"] == 40
    assert out["average_score"] == round((90 + 60 + 40) / 3, 1)


def test_analytics_recommendation_rates():
    out = compute_analytics(_pool())
    assert out["advance_rate"] == round(100 / 3, 1)
    assert out["hold_rate"] == round(100 / 3, 1)
    assert out["reject_rate"] == round(100 / 3, 1)
    assert out["recommendation_counts"] == {"advance": 1, "hold": 1, "reject": 1}


def test_analytics_top_and_missing_skills_counted():
    out = compute_analytics(_pool())
    top = {d["skill"].lower(): d["count"] for d in out["top_skills"]}
    miss = {d["skill"].lower(): d["count"] for d in out["most_missing_skills"]}
    assert top["python"] == 2
    assert miss["kafka"] == 3


def test_analytics_empty_pool_is_safe():
    out = compute_analytics([])
    assert out["total_candidates"] == 0
    assert out["average_score"] == 0.0
    assert out["highest_score"] is None
    assert out["advance_rate"] == 0.0


def test_analytics_ignores_unscored_in_stats():
    pool = _pool() + [view(name="D", score=None, status="processing")]
    out = compute_analytics(pool)
    assert out["total_candidates"] == 4
    assert out["scored_candidates"] == 3
    assert out["status_counts"]["processing"] == 1


# --- insights ---
def test_insights_common_skills_and_missing():
    out = compute_insights(_pool(), required_skills=["Python", "AWS", "Kafka"])
    common = {d["skill"].lower(): d["count"] for d in out["common_candidate_skills"]}
    assert common["python"] == 2


def test_insights_detects_skill_shortages():
    out = compute_insights(_pool(), required_skills=["Python", "AWS", "Kafka"])
    shortages = {s["skill"].lower(): s["coverage_pct"] for s in out["skill_shortages"]}
    # Kafka: 0/3 candidates matched -> 0% (a shortage); Python: 2/3 ~ 66% -> not listed
    assert "kafka" in shortages
    assert shortages["kafka"] == 0.0
    assert "python" not in shortages


def test_insights_score_distribution_bands():
    out = compute_insights(_pool())
    bands = {d["band"]: d["count"] for d in out["score_distribution"]}
    assert bands["strong (70-100)"] == 1   # A=90
    assert bands["moderate (50-69)"] == 1  # B=60
    assert bands["weak (0-49)"] == 1       # C=40


def test_insights_no_required_skills_no_shortages():
    out = compute_insights(_pool(), required_skills=[])
    assert out["skill_shortages"] == []
