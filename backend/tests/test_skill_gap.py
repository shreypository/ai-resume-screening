"""skill_gap_service — gap analysis + learning recommendations (F3)."""
from app.services.skill_gap_service import analyze_skill_gap, learning_path_for
from tests._intel_factories import view


def test_learning_path_known_skill_has_steps_and_difficulty():
    lp = learning_path_for("Kafka")
    assert lp["skill"] == "Kafka"
    assert lp["difficulty"] == "hard"
    assert len(lp["steps"]) == 4
    assert "fundamentals" in lp["steps"][0].lower()


def test_learning_path_unknown_skill_falls_back_generic():
    lp = learning_path_for("COBOL")
    assert lp["difficulty"] == "medium"
    assert len(lp["steps"]) == 4
    assert "COBOL" in lp["steps"][0]


def test_learning_path_is_case_insensitive():
    assert learning_path_for("KAFKA")["difficulty"] == "hard"
    assert learning_path_for("docker")["difficulty"] == "easy"


def test_analyze_skill_gap_builds_recommendations_for_each_missing():
    v = view(missing_skills=["Kafka", "Spark"], matched_skills=["Python"],
             transferable_skills=["Docker"])
    out = analyze_skill_gap(v)
    assert out["missing_skills"] == ["Kafka", "Spark"]
    assert len(out["learning_recommendations"]) == 2
    assert out["transferable_skills"] == ["Docker"]
    assert out["ready_now"] is False


def test_recommendations_sorted_easy_first():
    v = view(missing_skills=["Kafka", "Docker", "AWS"])  # hard, easy, medium
    out = analyze_skill_gap(v)
    difficulties = [lp["difficulty"] for lp in out["learning_recommendations"]]
    assert difficulties == ["easy", "medium", "hard"]


def test_overall_gap_difficulty_is_hardest_missing():
    v = view(missing_skills=["Docker", "Kafka"])  # easy + hard -> hard
    assert analyze_skill_gap(v)["overall_gap_difficulty"] == "hard"


def test_no_missing_skills_means_ready_now():
    v = view(missing_skills=[])
    out = analyze_skill_gap(v)
    assert out["ready_now"] is True
    assert out["overall_gap_difficulty"] == "none"
    assert out["learning_recommendations"] == []
