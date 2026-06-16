"""Phase 7, Feature 5 — Health & readiness checks.

Each check is an isolated function returning a structured ``CheckResult`` and
never raises, so one failing dependency can't break the readiness probe. The
``meta`` router composes them:

  * ``/health`` — liveness: the process is up and serving. Always 200.
  * ``/ready``  — readiness: every dependency below is reachable. 503 if any
    fails (so an orchestrator stops routing traffic to a degraded pod).

Dependencies probed: database, vector system (embeddings), storage provider,
queue provider.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.database import check_db_connection
from app.core.logging import get_logger

logger = get_logger("app.core.health")


@dataclass
class CheckResult:
    name: str
    healthy: bool
    detail: str = ""

    def as_dict(self) -> dict:
        return {"name": self.name, "healthy": self.healthy, "detail": self.detail}


def check_database() -> CheckResult:
    try:
        check_db_connection()
        return CheckResult("database", True, "connected")
    except Exception as e:
        logger.warning("health: database check failed: %s", e)
        return CheckResult("database", False, "unreachable")


def check_vector_system() -> CheckResult:
    try:
        from app.core.embeddings import get_embedding_provider

        provider = get_embedding_provider()
        vec = provider.embed_one("healthcheck")
        ok = len(vec) == provider.dimension and provider.dimension > 0
        return CheckResult("vector_system", ok,
                           f"{provider.name} dim={provider.dimension}")
    except Exception as e:
        logger.warning("health: vector check failed: %s", e)
        return CheckResult("vector_system", False, "unavailable")


def check_storage() -> CheckResult:
    try:
        from app.core.storage import get_storage_provider

        provider = get_storage_provider()
        return CheckResult("storage", bool(provider.health()), provider.name)
    except Exception as e:
        logger.warning("health: storage check failed: %s", e)
        return CheckResult("storage", False, "unavailable")


def check_queue() -> CheckResult:
    try:
        from app.core.queue import get_task_queue

        q = get_task_queue()
        depth = q.pending()
        return CheckResult("queue", True, f"{q.name} depth={depth}")
    except Exception as e:
        logger.warning("health: queue check failed: %s", e)
        return CheckResult("queue", False, "unavailable")


def readiness() -> dict:
    """Run all dependency checks and summarize readiness."""
    checks = [check_database(), check_vector_system(), check_storage(), check_queue()]
    ready = all(c.healthy for c in checks)
    return {"ready": ready, "checks": [c.as_dict() for c in checks]}
