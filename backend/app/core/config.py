"""Application settings, loaded from environment / .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.exceptions import ConfigurationError

DEFAULT_JWT_SECRET = "dev-insecure-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # database
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/recruiter"

    # llm
    llm_provider: str = "anthropic"          # "anthropic" | "openai" | "mock"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    parser_model: str = "claude-sonnet-4-6"   # cheap/fast jobs
    reasoning_model: str = "claude-sonnet-4-6"  # match/score/report
    llm_temperature: float = 0.1

    # embeddings (semantic search / RAG) — "mock" | "openai"
    embedding_provider: str = "mock"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 256   # used by the mock feature-hashing provider

    # app
    cors_origins: list[str] = ["http://localhost:5173"]
    max_upload_mb: int = 10

    # storage (Phase 7, F1) — "local" | "s3" | "r2"
    storage_provider: str = "local"
    storage_local_dir: str = "./data/uploads"
    s3_bucket: str = ""
    s3_region: str = "us-east-1"
    s3_endpoint_url: str = ""          # set for R2 / S3-compatible stores
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    # task queue (Phase 7, F2) — "memory" | "redis"
    queue_provider: str = "memory"
    queue_worker_enabled: bool = True  # tests set False to stay offline
    queue_worker_count: int = 1
    redis_url: str = "redis://localhost:6379/0"

    # cache (Phase 7, F11) — "memory" | "redis"
    cache_provider: str = "memory"
    cache_enabled: bool = True
    cache_default_ttl: int = 300       # seconds

    # admin / observability (Phase 7, F4/F7)
    admin_emails: list[str] = []
    metrics_enabled: bool = True
    active_user_window_minutes: int = 15

    # auth
    jwt_secret_key: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # security
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 300          # general endpoints, per client IP
    auth_rate_limit_per_minute: int = 20      # /auth endpoints (brute-force guard)
    max_request_mb: int = 12                  # hard cap on any request body

    # observability
    log_level: str = "INFO"
    sql_echo: bool = False

    def assert_valid(self) -> None:
        """Fail fast if required configuration is missing.

        Required: DATABASE_URL and at least one LLM provider key. Raised as a
        ConfigurationError so the app refuses to start with a clear message.

        The ``mock`` provider is fully offline, so it needs no API key — only a
        DATABASE_URL is required to run the end-to-end pipeline.
        """
        is_mock = self.llm_provider == "mock"

        missing: list[str] = []
        if not self.database_url:
            missing.append("DATABASE_URL")
        if not is_mock and not (self.anthropic_api_key or self.openai_api_key):
            missing.append("ANTHROPIC_API_KEY or OPENAI_API_KEY")
        if missing:
            raise ConfigurationError(
                "Missing required configuration: " + ", ".join(missing)
            )

        if is_mock:
            import logging
            logging.getLogger("app").info(
                "LLM_PROVIDER=mock: using the offline deterministic provider; "
                "no external LLM API calls will be made."
            )

        # Non-fatal: selected provider has no key but the other does.
        if self.llm_provider == "anthropic" and not self.anthropic_api_key:
            import logging
            logging.getLogger("app").warning(
                "LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is empty; "
                "evaluations will fail unless the provider is switched."
            )
        if self.llm_provider == "openai" and not self.openai_api_key:
            import logging
            logging.getLogger("app").warning(
                "LLM_PROVIDER=openai but OPENAI_API_KEY is empty; "
                "evaluations will fail unless the provider is switched."
            )

        # Non-fatal: openai embeddings need a key; mock needs nothing.
        if self.embedding_provider == "openai" and not self.openai_api_key:
            import logging
            logging.getLogger("app").warning(
                "EMBEDDING_PROVIDER=openai but OPENAI_API_KEY is empty; "
                "semantic search will fail unless the provider is switched."
            )

        # Non-fatal: never ship the default JWT secret to production.
        if self.jwt_secret_key == DEFAULT_JWT_SECRET:
            import logging
            logging.getLogger("app").warning(
                "JWT_SECRET_KEY is using the insecure development default; "
                "set a strong secret before deploying."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
