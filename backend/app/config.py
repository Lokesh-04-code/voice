"""Application configuration management using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URL schemes for SQLAlchemy + psycopg2."""
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg2://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg2://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    """Centralized configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="VoiceGuard AI")
    app_version: str = Field(default="0.1.0")
    environment: Literal["development", "staging", "production", "test"] = Field(
        default="development"
    )
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000, ge=1, le=65535)
    api_v1_prefix: str = Field(default="/api/v1")
    max_batch_size: int = Field(default=500, ge=1, le=5000)

    # Configured via DATABASE_URL in .env (Supabase PostgreSQL in non-test environments)
    database_url: str = Field(default="")
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=200)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_ssl_mode: str = Field(default="require")
    db_use_null_pool: bool = Field(default=False)
    db_echo: bool = Field(default=False)

    # Optional complementary LLM semantic evaluation layer (deterministic checks remain authoritative)
    llm_enabled: bool = Field(default=False)
    llm_provider: Literal[
        "disabled", "openai", "groq", "gemini", "anthropic", "openai_compatible"
    ] = Field(default="disabled")
    llm_model: str = Field(default="gpt-4o-mini")
    llm_api_key: str = Field(default="")
    llm_base_url: str = Field(default="")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=1024, ge=64, le=8192)
    llm_timeout_sec: float = Field(default=15.0, ge=0.5, le=120.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_cost_per_1k_input_tokens: float = Field(default=0.00015, ge=0.0)
    llm_cost_per_1k_output_tokens: float = Field(default=0.00060, ge=0.0)

    # Real-time monitoring & enforcement security settings
    monitoring_api_key: str = Field(default="")
    monitoring_auth_required: bool = Field(default=False)
    realtime_eval_timeout_sec: float = Field(default=10.0, ge=0.5, le=120.0)

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )
    cors_origin_regex: str | None = Field(
        default=r"^https?://(localhost|127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})(:\d+)?$"
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: object) -> str:
        if value is None:
            return ""
        return normalize_database_url(str(value))


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
