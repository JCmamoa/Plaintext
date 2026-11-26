"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the analytics platform."""

    app_name: str = "Gestor AI Analytics"
    environment: str = "development"
    log_level: str = "INFO"

    # Database (PostgreSQL read-only in production, SQLite fallback locally)
    database_url: str = ""
    sqlite_path: str = "gestor_analytics.db"
    db_query_timeout_ms: int = 5000
    db_max_rows: int = 500

    # Redis cache (in-memory TTL cache fallback when redis_url is empty/unavailable)
    redis_url: str = ""
    cache_ttl_seconds: int = 300

    # Rate limiting & session budget
    rate_limit_requests: int = 30
    rate_limit_window_seconds: int = 60
    session_budget_usd: float = 0.50
    max_query_length: int = 1000

    # AI Layer (Primary & Fallback LLMs)
    primary_llm_provider: str = "mock"  # "openai" | "anthropic" | "mock"
    primary_llm_model: str = "gpt-4o-mini"
    primary_llm_api_key: str = ""
    primary_llm_base_url: str = "https://api.openai.com/v1"

    fallback_llm_provider: str = "mock"
    fallback_llm_model: str = "gpt-4o-mini-fallback"
    fallback_llm_api_key: str = ""
    fallback_llm_base_url: str = "https://api.openai.com/v1"

    llm_timeout_seconds: float = 15.0
    llm_max_retries: int = 2

    @classmethod
    def from_env(cls) -> "Settings":
        """Build settings from process environment variables."""
        return cls(
            app_name=os.getenv("APP_NAME", "Gestor AI Analytics"),
            environment=os.getenv("ENVIRONMENT", "development"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            database_url=os.getenv("DATABASE_URL", ""),
            sqlite_path=os.getenv("SQLITE_PATH", "gestor_analytics.db"),
            db_query_timeout_ms=int(os.getenv("DB_QUERY_TIMEOUT_MS", "5000")),
            db_max_rows=int(os.getenv("DB_MAX_ROWS", "500")),
            redis_url=os.getenv("REDIS_URL", ""),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "300")),
            rate_limit_requests=int(os.getenv("RATE_LIMIT_REQUESTS", "30")),
            rate_limit_window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
            session_budget_usd=float(os.getenv("SESSION_BUDGET_USD", "0.50")),
            max_query_length=int(os.getenv("MAX_QUERY_LENGTH", "1000")),
            primary_llm_provider=os.getenv("PRIMARY_LLM_PROVIDER", "mock"),
            primary_llm_model=os.getenv("PRIMARY_LLM_MODEL", "gpt-4o-mini"),
            primary_llm_api_key=os.getenv("PRIMARY_LLM_API_KEY", ""),
            primary_llm_base_url=os.getenv(
                "PRIMARY_LLM_BASE_URL", "https://api.openai.com/v1"
            ),
            fallback_llm_provider=os.getenv("FALLBACK_LLM_PROVIDER", "mock"),
            fallback_llm_model=os.getenv(
                "FALLBACK_LLM_MODEL", "gpt-4o-mini-fallback"
            ),
            fallback_llm_api_key=os.getenv("FALLBACK_LLM_API_KEY", ""),
            fallback_llm_base_url=os.getenv(
                "FALLBACK_LLM_BASE_URL", "https://api.openai.com/v1"
            ),
            llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "15.0")),
            llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        )
