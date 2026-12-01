"""Unit tests for cloud database URL normalization and settings."""

import pytest
from pydantic import SecretStr

from app.ai.embeddings import GeminiEmbeddingClient
from app.ai.factory import make_embedding_client
from app.ai.llm_client import LLMUnavailable
from app.config import Settings, get_settings


def test_postgres_url_becomes_postgresql_psycopg_preserving_query() -> None:
    """postgres:// scheme is converted to postgresql+psycopg:// preserving query params."""
    raw_url = "postgres://user:pass@ep-cool-fog-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
    settings = Settings(_env_file=None, database_url=raw_url)
    expected = (
        "postgresql+psycopg://user:pass@ep-cool-fog-123.us-east-2.aws.neon.tech/neondb"
        "?sslmode=require"
    )
    assert settings.database_url == expected


def test_postgresql_url_becomes_postgresql_psycopg_preserving_query() -> None:
    """postgresql:// scheme is converted to postgresql+psycopg:// preserving query params."""
    raw_url = (
        "postgresql://user:pass@host:5432/freelanceguard?sslmode=require&channel_binding=require"
    )
    settings = Settings(_env_file=None, database_url=raw_url)
    expected = "postgresql+psycopg://user:pass@host:5432/freelanceguard?sslmode=require&channel_binding=require"
    assert settings.database_url == expected


def test_postgresql_psycopg_url_unchanged() -> None:
    """postgresql+psycopg:// URLs remain unchanged including query string."""
    url_local = "postgresql+psycopg:///freelanceguard"
    settings_local = Settings(_env_file=None, database_url=url_local)
    assert settings_local.database_url == url_local

    url_query = "postgresql+psycopg://user:pass@host/db?sslmode=require"
    settings_query = Settings(_env_file=None, database_url=url_query)
    assert settings_query.database_url == url_query


def test_app_env_demo_accepted() -> None:
    """APP_ENV=demo is an accepted environment setting."""
    settings = Settings(_env_file=None, app_env="demo")
    assert settings.app_env == "demo"


def test_make_embedding_client_gemini_without_key_raises() -> None:
    """make_embedding_client with provider=gemini and no key raises LLMUnavailable."""
    settings = Settings(_env_file=None, embedding_provider="gemini", gemini_api_key=None)
    with pytest.raises(LLMUnavailable, match="Set GEMINI_API_KEY in .env to use Gemini embeddings"):
        make_embedding_client(settings)


def test_make_embedding_client_gemini_with_key() -> None:
    """make_embedding_client with provider=gemini and valid key creates GeminiEmbeddingClient."""
    settings = Settings(
        _env_file=None,
        embedding_provider="gemini",
        gemini_api_key=SecretStr("test-key"),
        gemini_embedding_model="gemini-embedding-001",
    )
    client = make_embedding_client(settings)
    assert isinstance(client, GeminiEmbeddingClient)
    assert client.model == "gemini-embedding-001"
    client.close()


def test_get_settings_reads_database_url_env_and_normalizes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_settings reads DATABASE_URL from env and normalizes postgres:// scheme."""
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db?sslmode=require")
    get_settings.cache_clear()
    try:
        url = get_settings().database_url
        assert url.startswith("postgresql+psycopg://")
        assert url.endswith("?sslmode=require")
    finally:
        get_settings.cache_clear()
