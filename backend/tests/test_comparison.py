"""comparison_service — candidate comparison (F1) and explain ranking (F4)."""
from app.services.comparison_service import compare_candidates, explain_ranking
from tests._intel_factories import view


def test_ranking_orders_by_score_desc():
    a = view(name="A", score=90)
    b = view(name="B", score=70)
    c = view(name="C", score=80)
    out = compare_candidates([a, b, c])
    names = [r["name"] for r in out["ranking"]]
    assert names == ["A", "C", "B"]
    assert out["ranking"][0]["rank"] == 1


def test_recommendation_picks_top_candidate():
    a = view(name="A", score=90, matched_skills=["Python", "AWS"], seniority_fit="match")
    b = view(name="B", score=60)
    out = compare_candidates([a, b])
    assert out["recommendation"]["name"] == "A"
    assert out["recommendation"]["margin_over_runner_up"] == 30
    assert out["recommendation"]["reasons"]


def test_skipped_candidates_without_score_excluded_from_ranking():
    a = view(name="A", score=80)
    b = view(name="B", score=None, status="processing")
    out = compare_candidates([a, b])
    assert out["count"] == 1
    assert b["evaluation_id"] in out["skipped"]
    assert [r["name"] for r in out["ranking"]] == ["A"]


def test_dimension_leaders_identify_best_per_dimension():
    a = view(name="A", breakdown={"skills": 95, "experience": 50, "seniority": 50, "education": 50})
    b = view(name="B", breakdown={"skills": 50, "experience": 95, "seniority": 50, "education": 50})
    out = compare_candidates([a, b])
    assert out["dimension_leaders"]["skills"]["name"] == "A"
    assert out["dimension_leaders"]["experience"]["name"] == "B"


def test_thematic_highlights_detect_leadership_and_backend():
    a = view(name="A", strengths=["Led a team of 8", "mentored juniors"],
             matched_skills=["communication"], skills=["leadership"])
    b = view(name="B", matched_skills=["Python", "API", "database"],
             skills=["Python", "backend"], strengths=["Strong backend"])
    out = compare_candidates([a, b])
    themes = {h["theme"]: h["name"] for h in out["highlights"]}
    assert themes.get("leadership") == "A"
    assert themes.get("backend") == "B"


def test_common_missing_skills_intersection():
    a = view(name="A", missing_skills=["Kafka", "Spark"])
    b = view(name="B", missing_skills=["Kafka", "Go"])
    out = compare_candidates([a, b])
    assert [s.lower() for s in out["common_missing_skills"]] == ["kafka"]


def test_compare_empty_completed_list():
    out = compare_candidates([view(score=None, status="pending")])
    assert out["count"] == 0
    assert out["recommendation"] is None
    assert out["ranking"] == []


# --- explain ranking ---
def test_explain_ranking_reports_overall_delta():
    a = view(name="A", score=85,
             breakdown={"skills": 90, "experience": 80, "seniority": 90, "education": 70})
    b = view(name="B", score=65,
             breakdown={"skills": 60, "experience": 70, "seniority": 60, "education": 70})
    out = explain_ranking(a, b)
    assert out["higher"]["name"] == "A"
    assert out["overall_delta"] == 20
    dims = {d["dimension"]: d["delta"] for d in out["score_deltas"]}
    assert dims["skills"] == 30
    assert "education" not in dims  # equal -> omitted


def test_explain_ranking_auto_swaps_when_args_reversed():
    low = view(name="Low", score=50)
    high = view(name="High", score=90)
    out = explain_ranking(low, high)  # passed out of order
    assert out["higher"]["name"] == "High"
    assert out["overall_delta"] == 40


def test_explain_ranking_lists_extra_matched_skills():
    a = view(name="A", score=80, matched_skills=["Python", "AWS", "Kafka"])
    b = view(name="B", score=70, matched_skills=["Python"])
    out = explain_ranking(a, b)
    assert "AWS" in out["extra_matched_skills"]
    assert "Kafka" in out["extra_matched_skills"]
    assert any("additional matched skills" in r for r in out["reasons"])
