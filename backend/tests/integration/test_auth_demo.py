"""Integration tests for /auth/config, /auth/demo-login, and JWT default mode."""

import logging
import uuid
from collections.abc import Generator
from typing import Literal

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.ai.testing import FakeEmbeddingClient
from app.api.deps import get_db, get_embedding_client
from app.config import Settings, validate_security
from app.db.models import User
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.main import create_app

TEST_JWT_SECRET = "test-jwt-secret-key-with-plenty-of-entropy-123456"


def _build_demo_client(
    db_session: Session,
    *,
    demo_login_enabled: bool = True,
    app_env: Literal["dev", "test", "demo", "prod"] = "test",
    cookie_secure: bool = False,
) -> TestClient:
    """Create a TestClient backed by db_session with configurable demo login settings."""
    seed_users(db_session)
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    settings = Settings(
        _env_file=None,
        app_env=app_env,
        jwt_secret=SecretStr(TEST_JWT_SECRET),
        demo_login_enabled=demo_login_enabled,
        cookie_secure=cookie_secure,
        clarity_gate_required=False,
    )
    app = create_app(settings=settings, session_factory=session_factory)

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    fake_embedder = FakeEmbeddingClient()

    def override_get_embedding_client() -> FakeEmbeddingClient:
        return fake_embedder

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_embedding_client] = override_get_embedding_client
    return TestClient(app)


def test_auth_config_lists_demo_users_when_enabled(db_session: Session) -> None:
    """GET /auth/config returns the 3 seeded demo users when demo login is enabled."""
    with _build_demo_client(db_session) as demo_client:
        res = demo_client.get("/auth/config")
    assert res.status_code == 200
    assert res.json() == {
        "auth_mode": "jwt",
        "demo_login": True,
        "demo_users": [
            {
                "id": str(CLIENT_ID),
                "display_name": "Asha Client",
                "role_label": "Client",
            },
            {
                "id": str(FREELANCER_ID),
                "display_name": "Kenji Freelancer",
                "role_label": "Freelancer",
            },
            {
                "id": str(ADMIN_ID),
                "display_name": "Admin",
                "role_label": "Admin",
            },
        ],
    }


def test_auth_config_empty_when_disabled(db_session: Session) -> None:
    """GET /auth/config returns demo_login=false and an empty demo_users list when disabled."""
    with _build_demo_client(db_session, demo_login_enabled=False) as demo_client:
        res = demo_client.get("/auth/config")
    assert res.status_code == 200
    assert res.json() == {
        "auth_mode": "jwt",
        "demo_login": False,
        "demo_users": [],
    }


def test_auth_config_and_demo_login_allowed_in_fake_mode(client: TestClient) -> None:
    """Both /auth/config and /auth/demo-login work when auth_mode='fake'."""
    config_res = client.get("/auth/config")
    assert config_res.status_code == 200
    config_body = config_res.json()
    assert config_body["auth_mode"] == "fake"
    assert config_body["demo_login"] is True
    assert len(config_body["demo_users"]) == 3

    login_res = client.post("/auth/demo-login", json={"user_id": str(FREELANCER_ID)})
    assert login_res.status_code == 200
    login_body = login_res.json()
    assert login_body["token_type"] == "bearer"
    assert login_body["access_token"]
    assert login_body["user"]["id"] == str(FREELANCER_ID)
    assert "fg_session=" in login_res.headers.get("set-cookie", "").lower()


def test_demo_login_returns_working_token_for_bearer_and_cookie(
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """POST /auth/demo-login issues a working bearer token and cookie and logs safely."""
    with (
        caplog.at_level(logging.INFO, logger="app.api.auth"),
        _build_demo_client(db_session) as demo_client,
    ):
        res = demo_client.post("/auth/demo-login", json={"user_id": str(CLIENT_ID)})
        assert res.status_code == 200
        body = res.json()
        token = body["access_token"]
        assert body["token_type"] == "bearer"
        assert token
        assert body["user"]["id"] == str(CLIENT_ID)
        assert body["user"]["display_name"] == "Asha Client"

        set_cookie = res.headers.get("set-cookie", "")
        attrs = [part.strip().lower() for part in set_cookie.split(";")]
        assert any(attr.startswith("fg_session=") for attr in attrs)
        assert "httponly" in attrs
        assert "samesite=lax" in attrs
        assert "path=/" in attrs
        assert "max-age=43200" in attrs

        me_cookie = demo_client.get("/auth/me")
        assert me_cookie.status_code == 200
        assert me_cookie.json()["id"] == str(CLIENT_ID)

    assert "demo login" in caplog.text.lower()
    assert str(CLIENT_ID) in caplog.text
    assert token not in caplog.text

    with _build_demo_client(db_session) as fresh_client:
        unauth = fresh_client.get("/auth/me")
        assert unauth.status_code == 401

        me_bearer = fresh_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_bearer.status_code == 200
        assert me_bearer.json()["id"] == str(CLIENT_ID)


def test_demo_login_allows_seeded_fake_users_without_a_password(db_session: Session) -> None:
    """POST /auth/demo-login works for password-less fake users such as rescue candidates."""
    with _build_demo_client(db_session) as demo_client:
        candidate = User(
            id=uuid.uuid4(),
            email="candidate@example.test",
            display_name="Rescue Candidate",
            email_verified=True,
        )
        db_session.add(candidate)
        db_session.commit()

        login_res = demo_client.post("/auth/demo-login", json={"user_id": str(candidate.id)})
        assert login_res.status_code == 200
        assert login_res.json()["user"]["id"] == str(candidate.id)

        me_res = demo_client.get("/auth/me")
        assert me_res.status_code == 200
        assert me_res.json()["id"] == str(candidate.id)


def test_demo_login_refuses_an_account_with_a_password(db_session: Session) -> None:
    """Demo login must never open an account that somebody signed up with a password."""
    with _build_demo_client(db_session) as demo_client:
        signup_res = demo_client.post(
            "/auth/signup",
            json={
                "email": "real.person@example.test",
                "display_name": "Real Person",
                "password": "a-private-password-99",
            },
        )
        assert signup_res.status_code == 201

        res = demo_client.post("/auth/demo-login", json={"user_id": signup_res.json()["id"]})

    assert res.status_code == 404
    assert "access_token" not in res.json()


def test_demo_login_unknown_user_returns_404(db_session: Session) -> None:
    """POST /auth/demo-login returns 404 when the requested user does not exist."""
    with _build_demo_client(db_session) as demo_client:
        res = demo_client.post("/auth/demo-login", json={"user_id": str(uuid.uuid4())})
    assert res.status_code == 404
    assert res.json() == {"detail": "User not found"}


def test_demo_login_disabled_returns_404(db_session: Session) -> None:
    """POST /auth/demo-login returns generic 404 when demo login is disabled."""
    with _build_demo_client(db_session, demo_login_enabled=False) as demo_client:
        res = demo_client.post("/auth/demo-login", json={"user_id": str(CLIENT_ID)})
    assert res.status_code == 404
    assert res.json() == {"detail": "Not found"}

    with _build_demo_client(
        db_session,
        app_env="prod",
        demo_login_enabled=False,
        cookie_secure=True,
    ) as prod_client:
        cfg_res = prod_client.get("/auth/config")
        assert cfg_res.status_code == 200
        assert cfg_res.json() == {
            "auth_mode": "jwt",
            "demo_login": False,
            "demo_users": [],
        }
        login_res = prod_client.post("/auth/demo-login", json={"user_id": str(CLIENT_ID)})
        assert login_res.status_code == 404
        assert login_res.json() == {"detail": "Not found"}


def test_prod_rejects_demo_login_enabled() -> None:
    """validate_security refuses app_env='prod' when demo_login_enabled is True."""
    default_settings = Settings(_env_file=None)
    assert default_settings.auth_mode == "jwt"
    assert default_settings.demo_login_enabled is True

    prod_settings = Settings(
        _env_file=None,
        app_env="prod",
        auth_mode="jwt",
        cookie_secure=True,
        jwt_secret=SecretStr(TEST_JWT_SECRET),
        demo_login_enabled=True,
    )
    with pytest.raises(RuntimeError, match="Demo login must be off in production"):
        validate_security(prod_settings)


def test_x_user_id_alone_returns_401_on_deals_in_jwt_mode(db_session: Session) -> None:
    """In default jwt mode, sending X-User-Id alone to GET /deals returns 401."""
    with _build_demo_client(db_session) as demo_client:
        res = demo_client.get("/deals", headers={"X-User-Id": str(CLIENT_ID)})
    assert res.status_code == 401
