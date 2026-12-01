"""Integration tests for authentication endpoints, JWT auth, cookies, and CSRF guard."""

import base64
import hashlib
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.testing import FakeEmbeddingClient
from app.api.deps import get_db, get_embedding_client
from app.config import Settings
from app.db.models import User
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.main import create_app
from app.services.auth import JWT_ISSUER, create_access_token
from app.services.passwords import needs_rehash, verify_password

TEST_JWT_SECRET = "test-jwt-secret-key-with-plenty-of-entropy-123456"


def _build_jwt_client(
    db_session: Session,
    *,
    cookie_secure: bool = False,
) -> tuple[TestClient, Settings]:
    """Create a TestClient configured in jwt auth mode backed by db_session."""
    seed_users(db_session)
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_mode="jwt",
        jwt_secret=SecretStr(TEST_JWT_SECRET),
        cookie_secure=cookie_secure,
        clarity_gate_required=False,
        rate_limit_auth_per_minute=100,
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
    return TestClient(app), settings


@pytest.fixture
def jwt_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a TestClient running in auth_mode='jwt'."""
    test_client, _ = _build_jwt_client(db_session)
    with test_client:
        yield test_client


@pytest.fixture
def jwt_settings() -> Settings:
    """Return Settings matching the jwt_client fixture."""
    return Settings(
        _env_file=None,
        app_env="test",
        auth_mode="jwt",
        jwt_secret=SecretStr(TEST_JWT_SECRET),
        cookie_secure=False,
        clarity_gate_required=False,
    )


def _signup_user(
    test_client: TestClient,
    *,
    email: str = "alice@example.test",
    display_name: str = "Alice Builder",
    password: str = "correct-horse-battery-99",
) -> dict[str, object]:
    """Helper to sign up a user and assert 201."""
    res = test_client.post(
        "/auth/signup",
        json={"email": email, "display_name": display_name, "password": password},
    )
    assert res.status_code == 201
    return res.json()


def test_signup_validation_and_duplicate(jwt_client: TestClient) -> None:
    """Signup enforces email, display_name, password, common password, and uniqueness rules."""
    # Invalid emails
    for bad_email in ["notanemail", "alice@localhost", "a@.b.com", "a" * 310 + "@example.test"]:
        res = jwt_client.post(
            "/auth/signup",
            json={
                "email": bad_email,
                "display_name": "Alice",
                "password": "valid-long-password-1",
            },
        )
        assert res.status_code == 422

    # Invalid display names
    for bad_name in ["A", "   X   ", "N" * 61]:
        res = jwt_client.post(
            "/auth/signup",
            json={
                "email": "valid@example.test",
                "display_name": bad_name,
                "password": "valid-long-password-1",
            },
        )
        assert res.status_code == 422

    # Invalid password lengths
    for bad_pw in ["short1234", "p" * 129]:
        res = jwt_client.post(
            "/auth/signup",
            json={
                "email": "valid@example.test",
                "display_name": "Valid User",
                "password": bad_pw,
            },
        )
        assert res.status_code == 422

    # Common passwords
    for common_pw in ["password123", "qwerty12345", "Password123"]:
        res = jwt_client.post(
            "/auth/signup",
            json={
                "email": "valid@example.test",
                "display_name": "Valid User",
                "password": common_pw,
            },
        )
        assert res.status_code == 422

    # Successful signup normalizes email and strips display_name
    created = _signup_user(
        jwt_client,
        email="  Alice@Example.TEST ",
        display_name="  Alice Builder  ",
    )
    assert created["email"] == "alice@example.test"
    assert created["display_name"] == "Alice Builder"
    assert created["email_verified"] is False
    assert "id" in created
    assert "password_hash" not in created

    # Duplicate email (even with different casing/spaces) returns 409
    dup = jwt_client.post(
        "/auth/signup",
        json={
            "email": "ALICE@example.test",
            "display_name": "Alice Two",
            "password": "another-valid-password-99",
        },
    )
    assert dup.status_code == 409


def test_login_sets_cookie_with_expected_flags(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """Login returns bearer token, user payload, and sets fg_session cookie with proper flags."""
    _signup_user(jwt_client)
    res = jwt_client.post(
        "/auth/login",
        json={"email": "alice@example.test", "password": "correct-horse-battery-99"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == "alice@example.test"

    set_cookie = res.headers.get("set-cookie", "")
    attrs = [part.strip().lower() for part in set_cookie.split(";")]
    assert any(attr.startswith("fg_session=") for attr in attrs)
    assert "httponly" in attrs
    assert "samesite=lax" in attrs
    assert "path=/" in attrs
    assert "max-age=43200" in attrs
    assert "secure" not in attrs

    # Verify Secure flag when cookie_secure=True
    secure_client, _ = _build_jwt_client(db_session, cookie_secure=True)
    with secure_client:
        secure_res = secure_client.post(
            "/auth/login",
            json={"email": "alice@example.test", "password": "correct-horse-battery-99"},
        )
        assert secure_res.status_code == 200
        secure_attrs = [
            part.strip().lower() for part in secure_res.headers.get("set-cookie", "").split(";")
        ]
        assert "secure" in secure_attrs


def test_me_with_bearer_and_cookie(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """GET /auth/me works with either a Bearer token or the fg_session cookie."""
    created = _signup_user(jwt_client)
    login_res = jwt_client.post(
        "/auth/login",
        json={"email": "alice@example.test", "password": "correct-horse-battery-99"},
    )
    token = login_res.json()["access_token"]

    # Cookie-authenticated request (TestClient kept fg_session from login)
    me_cookie = jwt_client.get("/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["id"] == created["id"]

    # Bearer-authenticated request on a fresh client without cookies
    fresh_client, _ = _build_jwt_client(db_session)
    with fresh_client:
        unauth = fresh_client.get("/auth/me")
        assert unauth.status_code == 401

        me_bearer = fresh_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_bearer.status_code == 200
        assert me_bearer.json()["id"] == created["id"]


def test_wrong_password_and_unknown_email_give_same_401(jwt_client: TestClient) -> None:
    """Login returns the exact same 401 message for wrong password and unknown email."""
    _signup_user(jwt_client)
    wrong_pw = jwt_client.post(
        "/auth/login",
        json={"email": "alice@example.test", "password": "definitely-wrong-password"},
    )
    unknown_email = jwt_client.post(
        "/auth/login",
        json={"email": "nobody@example.test", "password": "definitely-wrong-password"},
    )
    assert wrong_pw.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_pw.json() == {"detail": "Wrong email or password"}
    assert wrong_pw.json() == unknown_email.json()


def test_invalid_tokens_return_401(
    jwt_client: TestClient,
    jwt_settings: Settings,
) -> None:
    """Expired, wrong-secret, and wrong-typ tokens all return 401."""
    created = _signup_user(jwt_client)
    user_id = UUID(str(created["id"]))

    # Expired token
    expired_time = datetime.now(UTC) - timedelta(minutes=jwt_settings.access_token_minutes + 5)
    expired_token = create_access_token(
        user_id=user_id,
        settings=jwt_settings,
        now=expired_time,
    )
    r_exp = jwt_client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert r_exp.status_code == 401

    # Wrong secret
    wrong_secret_settings = jwt_settings.model_copy(
        update={"jwt_secret": SecretStr("another-completely-different-secret-key-123456")}
    )
    bad_sig_token = create_access_token(
        user_id=user_id,
        settings=wrong_secret_settings,
        now=datetime.now(UTC),
    )
    r_sig = jwt_client.get("/auth/me", headers={"Authorization": f"Bearer {bad_sig_token}"})
    assert r_sig.status_code == 401

    # Wrong typ ("refresh")
    now = datetime.now(UTC)
    refresh_token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
            "jti": "refresh-jti-1",
            "typ": "refresh",
            "iss": JWT_ISSUER,
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    r_typ = jwt_client.get("/auth/me", headers={"Authorization": f"Bearer {refresh_token}"})
    assert r_typ.status_code == 401


def test_x_user_id_is_ignored_in_jwt_mode(jwt_client: TestClient) -> None:
    """In jwt mode, X-User-Id alone is rejected and ignored even when present."""
    res_deals = jwt_client.get("/deals", headers={"X-User-Id": str(CLIENT_ID)})
    assert res_deals.status_code == 401

    res_me = jwt_client.get("/auth/me", headers={"X-User-Id": str(CLIENT_ID)})
    assert res_me.status_code == 401


def test_csrf_guard_for_cookie_vs_bearer_posts(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """Cookie POST requires X-FreelanceGuard-CSRF: 1; Bearer POST does not."""
    _signup_user(jwt_client)
    alice = db_session.execute(select(User).where(User.email == "alice@example.test")).scalar_one()
    alice.email_verified = True
    db_session.flush()
    login_res = jwt_client.post(
        "/auth/login",
        json={"email": "alice@example.test", "password": "correct-horse-battery-99"},
    )
    token = login_res.json()["access_token"]

    deal_body = {
        "title": "Auth CSRF test deal",
        "country": "JP",
        "currency": "JPY",
        "freelancer_id": str(FREELANCER_ID),
        "milestones": [
            {
                "title": "Milestone 1",
                "done_when": ["Deliverable ready"],
                "price": 10000,
                "due_date": "2026-12-20",
            }
        ],
    }

    # Cookie POST without CSRF header -> 403
    no_csrf = jwt_client.post("/deals", json=deal_body)
    assert no_csrf.status_code == 403
    assert no_csrf.json() == {"detail": "Missing CSRF header"}

    # Cookie POST with CSRF header -> 201
    with_csrf = jwt_client.post(
        "/deals",
        json=deal_body,
        headers={"X-FreelanceGuard-CSRF": "1"},
    )
    assert with_csrf.status_code == 201

    # Bearer POST without CSRF header -> 201
    bearer_client, _ = _build_jwt_client(db_session)
    with bearer_client:
        bearer_post = bearer_client.post(
            "/deals",
            json=deal_body,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert bearer_post.status_code == 201


def test_logout_clears_cookie(jwt_client: TestClient) -> None:
    """POST /auth/logout returns 204 and clears the fg_session cookie."""
    _signup_user(jwt_client)
    jwt_client.post(
        "/auth/login",
        json={"email": "alice@example.test", "password": "correct-horse-battery-99"},
    )
    assert jwt_client.get("/auth/me").status_code == 200

    logout_res = jwt_client.post("/auth/logout")
    assert logout_res.status_code == 204
    set_cookie = logout_res.headers.get("set-cookie", "").lower()
    assert "fg_session=" in set_cookie
    assert "max-age=0" in set_cookie

    assert jwt_client.get("/auth/me").status_code == 401


def test_rehash_on_login_when_params_differ(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """Logging in with an older-param scrypt hash updates password_hash to current params."""
    password = "rehash-test-password-123"
    created = _signup_user(jwt_client, email="rehash@example.test", password=password)
    user = db_session.get(User, UUID(str(created["id"])))
    assert user is not None

    salt = b"fedcba9876543210"
    weak_digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=4096,
        r=8,
        p=1,
        maxmem=64 * 1024 * 1024,
        dklen=32,
    )
    old_hash = (
        "scrypt$4096$8$1$"
        f"{base64.urlsafe_b64encode(salt).decode('ascii')}$"
        f"{base64.urlsafe_b64encode(weak_digest).decode('ascii')}"
    )
    assert needs_rehash(old_hash) is True
    user.password_hash = old_hash
    db_session.flush()

    login_res = jwt_client.post(
        "/auth/login",
        json={"email": "rehash@example.test", "password": password},
    )
    assert login_res.status_code == 200

    db_session.refresh(user)
    assert user.password_hash is not None
    assert user.password_hash != old_hash
    assert user.password_hash.startswith("scrypt$16384$8$5$")
    assert needs_rehash(user.password_hash) is False
    assert verify_password(password, user.password_hash) is True


def test_login_still_works_in_fake_mode(client: TestClient) -> None:
    """POST /auth/signup and POST /auth/login work even when auth_mode='fake'."""
    res_signup = client.post(
        "/auth/signup",
        json={
            "email": "fakeuser@example.test",
            "display_name": "Fake Mode User",
            "password": "fake-mode-password-123",
        },
    )
    assert res_signup.status_code == 201

    res_login = client.post(
        "/auth/login",
        json={"email": "fakeuser@example.test", "password": "fake-mode-password-123"},
    )
    assert res_login.status_code == 200
    assert res_login.json()["token_type"] == "bearer"
    assert "fg_session=" in res_login.headers.get("set-cookie", "").lower()
