"""FastAPI entry point."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    admin, analytics, auth, candidates, chat, comparison, evaluations, jobs, meta,
    search, shortlists, skill_gap,
)
from app.core.config import get_settings
from app.core.database import check_db_connection
from app.core.exceptions import register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, get_logger, setup_logging
from app.core.metrics import METRICS, QUEUE_DEPTH
from app.core.middleware import (
    RateLimitMiddleware, RequestSizeLimitMiddleware, SecurityHeadersMiddleware,
)
from app.core.queue import get_task_queue
from app.services.pipeline_service import run_evaluation_task

settings = get_settings()

# Configure logging, then fail fast on invalid configuration — before the app
# starts accepting traffic.
setup_logging(settings.log_level, sql_echo=settings.sql_echo)
settings.assert_valid()

logger = get_logger("app")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Start/stop the background job worker around the app's lifetime (Phase 7).

    The queue handler is the same ``run_evaluation`` used pre-Phase-7; only the
    invocation path changed (request -> queue -> worker). The worker thread is a
    no-op when ``queue_worker_enabled`` is False (tests stay synchronous).
    """
    queue = get_task_queue()
    queue.register("run_evaluation", run_evaluation_task)
    METRICS.register_gauge(QUEUE_DEPTH, queue.pending)
    queue.start()
    logger.info("queue worker ready (provider=%s, enabled=%s)",
                queue.name, settings.queue_worker_enabled)
    try:
        yield
    finally:
        queue.stop()
        logger.info("queue worker stopped")


app = FastAPI(
    title="AI Resume Screening & Interview Assistant",
    version="1.0.0",
    description="Agentic recruitment platform — parse, match, score, interview, report.",
    lifespan=lifespan,
)

# Middleware. Added last = outermost; execution order (outer -> inner):
#   RequestLogging -> CORS -> SecurityHeaders -> RateLimit -> RequestSizeLimit -> app
# so SecurityHeaders decorate even rate-limit/size rejections, and every response
# (including errors) is logged.
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    # Explicit origins only. Bearer tokens (Authorization header) are used instead
    # of cookies, so credentials are not needed — keep them off to avoid the
    # dangerous "credentials + wildcard" footgun.
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(RequestLoggingMiddleware)

register_exception_handlers(app)

app.include_router(auth.router)
app.include_router(jobs.router)
app.include_router(candidates.router)
app.include_router(evaluations.router)
# Phase 5 — recruiter intelligence
app.include_router(comparison.router)
app.include_router(analytics.router)
app.include_router(skill_gap.router)
app.include_router(chat.router)
# Phase 6 — semantic search / RAG
app.include_router(search.router)
app.include_router(shortlists.router)
# Phase 7 — operational endpoints (readiness, metrics, SSE)
app.include_router(meta.router)
# Phase 7B — admin-only operational surface
app.include_router(admin.router)

logger.info("application initialized (provider=%s)", settings.llm_provider)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "healthy"}


@app.get("/health/db", tags=["meta"])
def health_db():
    """Liveness of the database: connectivity + a trivial query."""
    try:
        check_db_connection()
        return {"status": "healthy"}
    except Exception:
        logger.exception("database health check failed")
        return JSONResponse(status_code=503, content={"status": "unhealthy"})
