"""Configuration settings for FreelanceGuard."""

import logging
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Never commit .env. See .env.example.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment or .env file."""

    app_env: Literal["dev", "test", "demo", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: str = "postgresql+psycopg:///freelanceguard"

    llm_provider: Literal["ollama", "gemini"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    embedding_provider: Literal["ollama", "gemini"] = "ollama"
    embedding_model: str = "qwen3-embedding:0.6b"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_judge_model: str = "gemini-3.8-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    llm_timeout_seconds: int = 120
    llm_max_input_chars: int = 60_000
    clarity_gate_required: bool = True
    mcp_enabled: bool = False
    public_base_url: str = "http://127.0.0.1:8000"
    app_url: str = "http://localhost:8081"
    cors_origins: list[str] = ["http://localhost:8081", "http://127.0.0.1:8081"]

    auth_mode: Literal["jwt", "fake"] = "jwt"
    jwt_secret: SecretStr | None = None
    access_token_minutes: int = 720
    cookie_secure: bool = False
    demo_login_enabled: bool = True

    rate_limit_auth_per_minute: int = 10
    rate_limit_ai_per_minute: int = 6
    ai_daily_limit_per_user: int = 50
    trust_proxy_headers: bool = False

    @field_validator("jwt_secret", mode="before")
    @classmethod
    def _empty_jwt_secret_to_none(cls, v: object) -> object:
        """Treat an empty JWT_SECRET value as None."""
        if isinstance(v, str) and not v.strip():
            return None
        if isinstance(v, SecretStr) and not v.get_secret_value().strip():
            return None
        return v

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, v: str) -> str:
        """Convert postgres:// or postgresql:// schemes to postgresql+psycopg://."""
        if v.startswith("postgres://"):
            return "postgresql+psycopg://" + v.removeprefix("postgres://")
        if v.startswith("postgresql://"):
            return "postgresql+psycopg://" + v.removeprefix("postgresql://")
        return v

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


def validate_security(settings: Settings) -> Settings:
    """Validate security settings and supply an in-memory dev JWT secret if missing."""
    if settings.app_env == "prod" and settings.auth_mode == "fake":
        raise RuntimeError("AUTH_MODE=fake is not allowed in prod")
    if settings.app_env == "prod" and not settings.cookie_secure:
        raise RuntimeError("COOKIE_SECURE=true is required in prod")
    secret_missing = (
        settings.jwt_secret is None or not settings.jwt_secret.get_secret_value().strip()
    )
    if settings.auth_mode == "jwt" and secret_missing:
        if settings.app_env == "prod":
            raise RuntimeError("Set JWT_SECRET in .env")
        logger.warning("No JWT_SECRET set: using a temporary secret; logins reset on restart")
        return settings.model_copy(update={"jwt_secret": SecretStr(secrets.token_urlsafe(48))})
    if settings.app_env == "prod" and settings.demo_login_enabled:
        raise RuntimeError("Demo login must be off in production")
    return settings
