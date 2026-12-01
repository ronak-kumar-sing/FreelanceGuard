"""Unit tests for security settings validation."""

import logging

import pytest
from pydantic import SecretStr

from app.config import Settings, validate_security


def test_prod_with_fake_auth_raises() -> None:
    """prod environment rejects auth_mode='fake'."""
    settings = Settings(
        _env_file=None,
        app_env="prod",
        auth_mode="fake",
        cookie_secure=True,
        demo_login_enabled=False,
        jwt_secret=SecretStr("a" * 48),
    )
    with pytest.raises(RuntimeError):
        validate_security(settings)


def test_prod_without_jwt_secret_raises() -> None:
    """prod environment with jwt auth requires JWT_SECRET."""
    settings = Settings(
        _env_file=None,
        app_env="prod",
        auth_mode="jwt",
        cookie_secure=True,
        demo_login_enabled=False,
        jwt_secret=None,
    )
    with pytest.raises(RuntimeError, match="Set JWT_SECRET in .env"):
        validate_security(settings)


def test_prod_without_cookie_secure_raises() -> None:
    """prod environment requires cookie_secure=True."""
    settings = Settings(
        _env_file=None,
        app_env="prod",
        auth_mode="jwt",
        cookie_secure=False,
        demo_login_enabled=False,
        jwt_secret=SecretStr("a" * 48),
    )
    with pytest.raises(RuntimeError):
        validate_security(settings)


def test_prod_with_valid_security_settings_passes() -> None:
    """prod environment succeeds when jwt mode, secret, and cookie_secure are set."""
    settings = Settings(
        _env_file=None,
        app_env="prod",
        auth_mode="jwt",
        cookie_secure=True,
        demo_login_enabled=False,
        jwt_secret=SecretStr("prod-secret-" + "x" * 40),
    )
    result = validate_security(settings)
    assert result.jwt_secret is not None
    assert result.jwt_secret.get_secret_value() == settings.jwt_secret.get_secret_value()


def test_dev_without_secret_generates_temporary_secret_and_warns_without_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """dev jwt mode without JWT_SECRET generates an in-memory secret and warns once."""
    settings = Settings(
        _env_file=None,
        app_env="dev",
        auth_mode="jwt",
        jwt_secret=None,
    )
    with caplog.at_level(logging.WARNING, logger="app.config"):
        result = validate_security(settings)

    assert result.jwt_secret is not None
    secret_val = result.jwt_secret.get_secret_value()
    assert len(secret_val) >= 48

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "No JWT_SECRET set: using a temporary secret; logins reset on restart" in (
        warnings[0].getMessage()
    )
    assert secret_val not in warnings[0].getMessage()
