"""Integration tests for FreelanceGuard health endpoint and settings."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app


def test_health_returns_ok() -> None:
    """Test health endpoint returns 200 OK and expected payload."""
    client = TestClient(create_app(Settings(_env_file=None, app_env="test")))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "env": "test", "version": "0.1.0"}


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test settings default to dev environment and INFO log level."""
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.app_env == "dev"
    assert settings.log_level == "INFO"


def test_settings_rejects_unknown_env() -> None:
    """Test settings reject unknown environment with ValidationError."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="staging")
