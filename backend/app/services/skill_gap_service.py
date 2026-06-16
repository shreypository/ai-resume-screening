"""Feature 3 — Skill Gap Analysis with learning recommendations.

Given a candidate view, report:
  * matched / missing / transferable skills (carried from the match analysis),
  * for each missing skill a concrete learning path with an estimated difficulty.

Learning paths come from a small curated knowledge base (``_KB``) keyed by a
normalized skill name. Unknown skills fall back to a generic four-step path so
the feature degrades gracefully rather than returning nothing. This is fully
deterministic and offline — it works unchanged under ``LLM_PROVIDER=mock``.
"""
from __future__ import annotations

# difficulty ∈ {easy, medium, hard}. steps is an ordered learning path.
_KB: dict[str, dict] = {
    "kafka": {"difficulty": "hard", "steps": [
        "Kafka fundamentals (topics, partitions, brokers)",
        "Event streaming concepts",
        "Distributed messaging & consumer groups",
        "Build a project: streaming ingestion pipeline",
    ]},
    "spark": {"difficulty": "hard", "steps": [
        "Spark core & RDD/DataFrame model",
        "Distributed transformations vs. actions",
        "Spark SQL & tuning shuffles",
        "Build a project: batch ETL over a large dataset",
    ]},
    "kubernetes": {"difficulty": "hard", "steps": [
        "Containers & Docker refresher",
        "Pods, Deployments, Services",
        "ConfigMaps, Secrets & Ingress",
        "Build a project: deploy an app with autoscaling",
    ]},
    "docker": {"difficulty": "easy", "steps": [
        "Images vs. containers",
        "Writing a Dockerfile",
        "Volumes & networking",
        "Build a project: containerize a web service",
    ]},
    "aws": {"difficulty": "medium", "steps": [
        "Core services (EC2, S3, IAM)",
        "Networking (VPC, security groups)",
        "Managed databases & queues (RDS, SQS)",
        "Build a project: deploy a 3-tier app",
    ]},
    "graphql": {"difficulty": "medium", "steps": [
        "Schema & type system",
        "Queries, mutations, resolvers",
        "Pagination & N+1 avoidance",
        "Build a project: GraphQL API over an existing DB",
    ]},
    "react": {"difficulty": "medium", "steps": [
        "Components, props & state",
        "Hooks (useState, useEffect)",
        "State management & data fetching",
        "Build a project: a small dashboard SPA",
    ]},
    "python": {"difficulty": "easy", "steps": [
        "Syntax, data structures & idioms",
        "Modules, packaging & virtualenvs",
        "Testing & typing",
        "Build a project: a small CLI or API",
    ]},
    "sql": {"difficulty": "easy", "steps": [
        "SELECT, JOINs & aggregation",
        "Indexes & query plans",
        "Transactions & isolation",
        "Build a project: model and query a real schema",
    ]},
    "terraform": {"difficulty": "medium", "steps": [
        "HCL & providers",
        "Resources, variables & outputs",
        "State & modules",
        "Build a project: provision cloud infra as code",
    ]},
    "machine learning": {"difficulty": "hard", "steps": [
        "Math & data preprocessing",
        "Supervised learning models",
        "Evaluation & overfitting",
        "Build a project: train & serve a model",
    ]},
}

_GENERIC_DIFFICULTY = "medium"


def _generic_path(skill: str) -> dict:
    return {"difficulty": _GENERIC_DIFFICULTY, "steps": [
        f"{skill} fundamentals",
        f"Core {skill} concepts & tooling",
        f"Applied {skill} patterns",
        f"Build a project using {skill}",
    ]}


def learning_path_for(skill: str) -> dict:
    """Return the learning path + difficulty for a single skill (KB or generic)."""
    entry = _KB.get(skill.strip().lower())
    if entry is None:
        entry = _generic_path(skill)
    return {
        "skill": skill,
        "difficulty": entry["difficulty"],
        "steps": list(entry["steps"]),
    }


# Rough ordering for an aggregate difficulty summary.
_DIFFICULTY_RANK = {"easy": 1, "medium": 2, "hard": 3}


def analyze_skill_gap(view: dict) -> dict:
    """Produce the full skill-gap analysis for one candidate view."""
    matched = view.get("matched_skills", [])
    missing = view.get("missing_skills", [])
    transferable = view.get("transferable_skills", [])

    learning = [learning_path_for(s) for s in missing]

    # Highlight the easiest wins first so a recruiter can gauge ramp-up effort.
    learning.sort(key=lambda lp: _DIFFICULTY_RANK.get(lp["difficulty"], 2))

    if not missing:
        overall = "none"
    else:
        hardest = max(_DIFFICULTY_RANK.get(lp["difficulty"], 2) for lp in learning)
        overall = {1: "easy", 2: "medium", 3: "hard"}[hardest]

    return {
        "evaluation_id": view.get("evaluation_id"),
        "name": view.get("name"),
        "matched_skills": matched,
        "missing_skills": missing,
        "transferable_skills": transferable,
        "learning_recommendations": learning,
        "overall_gap_difficulty": overall,
        "ready_now": len(missing) == 0,
    }
