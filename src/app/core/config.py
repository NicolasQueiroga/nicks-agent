"""Application configuration using pydantic-settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Environment
    env: Literal["development", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # API Security
    api_key: str = Field(default="dev-api-key-change-me")

    # CORS (comma-separated origins for dashboard, e.g., "http://localhost:3000,https://admin.example.com")
    cors_origins: list[str] = Field(default=["http://localhost:3000"])

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/nicks_api"
    )

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0")

    # LLM - Local (Primary)
    local_llm_base_url: str | None = Field(default=None)
    local_llm_model: str = Field(default="llama3.2")
    local_llm_timeout: int = Field(default=60)
    local_llm_thinking: bool = Field(default=True)  # Enable reasoning mode (Qwen3 <think> blocks)
    local_llm_model_family: str | None = Field(
        default=None
    )  # e.g. "qwen3" — scopes chat_template_kwargs

    # LLM - OpenAI (Fallback)
    openai_api_key: str | None = Field(default=None)
    openai_model: str = Field(default="gpt-4o-mini")

    # Rate Limiting
    rate_limit_requests: int = Field(default=60)
    rate_limit_window_seconds: int = Field(default=60)

    # Cache
    llm_cache_ttl: int = Field(default=600)  # 10 minutes

    # Short-term memory
    short_term_memory_size: int = Field(default=15)  # last N messages per thread

    # Redis streams
    redis_stream_maxlen: int = Field(default=5000)  # approximate max entries per stream
    redis_stream_ttl_seconds: int = Field(default=3600)  # 1 hour after completion
    redis_stream_safety_ttl_seconds: int = Field(default=86400)  # 24h for abandoned streams

    # Run cleanup
    stale_queued_timeout_seconds: int = Field(default=120)  # 2 min for queued runs
    stale_running_timeout_seconds: int = Field(default=900)  # 15 min for running runs
    stale_run_check_interval_seconds: int = Field(default=60)  # check every minute

    # Retry policy
    run_max_retries: int = Field(default=3)  # max retry attempts
    run_retry_base_delay_seconds: float = Field(default=1.0)  # base delay for backoff
    run_retry_max_delay_seconds: float = Field(default=30.0)  # max delay cap
    run_retry_exponential_base: float = Field(default=2.0)  # exponential backoff base

    # Celery settings
    celery_task_time_limit: int = Field(default=600)  # 10 min hard limit
    celery_task_soft_time_limit: int = Field(default=540)  # 9 min soft limit
    celery_worker_concurrency: int = Field(default=4)  # workers per process
    use_celery: bool = Field(default=False)  # Use Celery for generation (vs asyncio)

    # Data retention
    event_retention_days: int = Field(default=365)  # Keep events for 1 year
    run_soft_delete_grace_days: int = Field(default=30)  # Hard delete 30 days after soft delete

    # Embedding (Phase 6 — semantic memory)
    embedding_base_url: str | None = Field(default=None)  # e.g. http://localhost:8200/v1
    embedding_model: str = Field(default="nomic-embed-text")  # Model name sent to the server
    embedding_dimension: int = Field(default=768)  # Must match model output dimension
    embedding_batch_size: int = Field(default=32)  # Batch size for bulk embedding
    embedding_cache_ttl: int = Field(default=86400)  # Redis cache TTL for embeddings (24h)

    # Core memory (Phase 6 — always-in-context facts)
    core_memory_cache_ttl: int = Field(default=3600)  # Redis cache TTL (1 hour)
    core_memory_max_entries: int = Field(default=50)  # Max entries per user
    core_memory_max_value_length: int = Field(default=5000)  # Max chars per value

    # Semantic recall (Phase 6.3 — pgvector retrieval)
    memory_recall_enabled: bool = Field(default=True)  # Kill switch for retrieval
    memory_recall_k: int = Field(default=5)  # Top-k memories to retrieve per query
    memory_recall_threshold: float = Field(default=0.5)  # Max cosine distance (lower = stricter)

    # Hybrid search (Phase 7.2)
    memory_fts_language: str = Field(default="portuguese")  # Postgres FTS dictionary
    memory_recall_hybrid_enabled: bool = Field(default=True)  # Enable FTS + RRF merge
    memory_recall_candidate_multiplier: int = Field(
        default=3
    )  # Over-fetch multiplier for post-processing
    memory_recall_temporal_decay_enabled: bool = Field(
        default=True
    )  # Enable time-based score decay
    memory_recall_temporal_half_life_days: int = Field(default=90)  # Days until score halves
    memory_recall_mmr_enabled: bool = Field(default=True)  # Enable MMR diversity re-ranking
    memory_recall_mmr_lambda: float = Field(
        default=0.7
    )  # 1.0 = pure relevance, 0.0 = pure diversity

    # Context budget (Phase 7.2 — prevent overflow)
    context_max_tokens: int = Field(default=0)  # 0 = unlimited (no trimming)
    skill_catalog_max_chars: int = Field(default=50000)  # char budget for skill catalog in prompt

    # Agent loop (Phase 7 preview — memory tools)
    agent_max_iterations: int = Field(default=10)  # Max tool-call iterations per run

    # Subagent tasks (Phase 7.4 — multi-agent)
    subagent_max_iterations: int = Field(default=5)  # Max ReAct iterations per subagent
    subagent_max_concurrent: int = Field(default=3)  # Max active tasks per parent run
    subagent_task_time_limit: int = Field(default=120)  # Hard Celery time limit (seconds)
    subagent_task_soft_time_limit: int = Field(default=100)  # Soft Celery time limit (seconds)
    subagent_openai_model: str = Field(default="gpt-4.1-nano")  # Fast model for subagent tasks

    # Circuit breaker (Phase 7.0.1 — graceful degradation)
    circuit_breaker_failure_threshold: int = Field(default=3)  # Consecutive failures → OPEN
    circuit_breaker_cooldown_seconds: float = Field(default=30.0)  # OPEN → HALF-OPEN cooldown

    # SSE heartbeat (Phase 7.0.1)
    sse_heartbeat_interval_seconds: int = Field(default=15)  # Keepalive comment interval

    # Backpressure (Phase 7.0.1)
    backpressure_enabled: bool = Field(default=True)  # Enable queue-depth check
    backpressure_max_active_runs: int = Field(default=50)  # Max queued+running before 503

    # Connection pools
    db_pool_size: int = Field(default=5)
    db_max_overflow: int = Field(default=10)
    redis_max_connections: int = Field(default=20)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_development(self) -> bool:
        """Check if running in development mode."""
        return self.env == "development"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_production(self) -> bool:
        """Check if running in production mode."""
        return self.env == "production"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def has_local_llm(self) -> bool:
        """Check if local LLM is configured."""
        return self.local_llm_base_url is not None and len(self.local_llm_base_url) > 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def has_openai(self) -> bool:
        """Check if OpenAI fallback is configured."""
        return self.openai_api_key is not None and len(self.openai_api_key) > 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def has_embedding_server(self) -> bool:
        """Check if a dedicated embedding server is configured."""
        return self.embedding_base_url is not None and len(self.embedding_base_url) > 0


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()
