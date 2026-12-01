"""Integration tests for email verification, demo outbox, and verified-user enforcement."""

import re
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.testing import FakeEmbeddingClient
from app.api.deps import get_db, get_embedding_client
from app.config import Settings
from app.db.models import EmailOutboxRow, User
from app.db.seed import ADMIN_ID, seed_users
from app.main import create_app
from app.services.auth import create_access_token
from app.services.email_verification import create_verify_token
from tests.integration.conftest import as_user

TEST_JWT_SECRET = "test-jwt-secret-key-with-plenty-of-entropy-123456"


def _build_jwt_client(
    db_session: Session,
    *,
    app_env: Literal["dev", "test", "demo", "prod"] = "test",
    cookie_secure: bool = False,
    demo_login_enabled: bool = True,
) -> tuple[TestClient, Settings]:
    """Create a TestClient configured in jwt auth mode backed by db_session."""
    seed_users(db_session)
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    settings = Settings(
        _env_file=None,
        app_env=app_env,
        auth_mode="jwt",
        jwt_secret=SecretStr(TEST_JWT_SECRET),
        cookie_secure=cookie_secure,
        demo_login_enabled=demo_login_enabled,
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
    """Sign up a user and assert HTTP 201."""
    res = test_client.post(
        "/auth/signup",
        json={"email": email, "display_name": display_name, "password": password},
    )
    assert res.status_code == 201
    return res.json()


def _login_token(
    test_client: TestClient,
    *,
    email: str,
    password: str = "correct-horse-battery-99",
) -> str:
    """Log in and return a Bearer access token."""
    res = test_client.post("/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return str(res.json()["access_token"])


def _extract_verify_token(body: str) -> str:
    """Extract the verification JWT token from an outbox email body."""
    match = re.search(r"/verify-email\?token=([^\s]+)", body)
    assert match is not None
    return match.group(1)


def _deal_payload(freelancer_id: UUID | str) -> dict[str, object]:
    """Return a valid CreateDealIn JSON payload."""
    return {
        "title": "Email verification test deal",
        "country": "JP",
        "currency": "JPY",
        "freelancer_id": str(freelancer_id),
        "milestones": [
            {
                "title": "Milestone 1",
                "done_when": ["Deliverable ready"],
                "price": 10000,
                "due_date": "2026-12-20",
            }
        ],
    }


def test_signup_queues_outbox_email_with_verify_link(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """Signup writes one verification email row containing the verify link to email_outbox."""
    created = _signup_user(jwt_client)
    assert created["email_verified"] is False
    user_id = UUID(str(created["id"]))

    rows = (
        db_session.execute(select(EmailOutboxRow).where(EmailOutboxRow.user_id == user_id))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.to_email == "alice@example.test"
    assert row.kind == "verify_email"
    assert row.subject == "Verify your FreelanceGuard email"
    expected_prefix = (
        "Open this link to verify your email: http://localhost:8081/verify-email?token="
    )
    assert expected_prefix in row.body
    assert "It expires in 24 hours." in row.body


def test_verify_email_with_outbox_token_succeeds_without_login(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """POST /auth/verify-email verifies the user using the outbox link token without login."""
    created = _signup_user(jwt_client)
    user_id = UUID(str(created["id"]))

    row = db_session.execute(
        select(EmailOutboxRow).where(EmailOutboxRow.user_id == user_id)
    ).scalar_one()
    token = _extract_verify_token(row.body)

    res = jwt_client.post("/auth/verify-email", json={"token": token})
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == created["id"]
    assert body["email_verified"] is True

    user = db_session.get(User, user_id)
    assert user is not None
    db_session.refresh(user)
    assert user.email_verified is True


def test_invalid_verification_tokens_return_400_with_same_message(
    jwt_client: TestClient,
    jwt_settings: Settings,
    db_session: Session,
) -> None:
    """Expired, wrong-typ, missing-user, and tampered tokens all return 400 with the same text."""
    created = _signup_user(jwt_client)
    user_id = UUID(str(created["id"]))
    row = db_session.execute(
        select(EmailOutboxRow).where(EmailOutboxRow.user_id == user_id)
    ).scalar_one()
    valid_token = _extract_verify_token(row.body)

    expired_token = create_verify_token(
        user_id=user_id,
        settings=jwt_settings,
        now=datetime.now(UTC) - timedelta(hours=25),
    )
    wrong_typ_token = create_access_token(
        user_id=user_id,
        settings=jwt_settings,
        now=datetime.now(UTC),
    )
    missing_user_token = create_verify_token(
        user_id=uuid.uuid4(),
        settings=jwt_settings,
        now=datetime.now(UTC),
    )
    tampered_token = valid_token[:-1] + ("A" if valid_token[-1] != "A" else "B")

    for bad_token in (expired_token, wrong_typ_token, missing_user_token, tampered_token):
        res = jwt_client.post("/auth/verify-email", json={"token": bad_token})
        assert res.status_code == 400
        assert res.json() == {"detail": "This link is not valid any more"}


def test_resend_verification_queues_when_unverified_and_skips_when_verified(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """Resend queues a new email for unverified users and does nothing once verified."""
    created = _signup_user(jwt_client)
    user_id = UUID(str(created["id"]))
    token = _login_token(jwt_client, email="alice@example.test")
    headers = {"Authorization": f"Bearer {token}"}

    resend_1 = jwt_client.post("/auth/resend-verification", headers=headers)
    assert resend_1.status_code == 204

    rows = (
        db_session.execute(
            select(EmailOutboxRow)
            .where(EmailOutboxRow.user_id == user_id)
            .order_by(EmailOutboxRow.created_at.desc())
        )
        .scalars()
        .all()
    )
    assert len(rows) == 2

    verify_token = _extract_verify_token(rows[0].body)
    verify_res = jwt_client.post("/auth/verify-email", json={"token": verify_token})
    assert verify_res.status_code == 200
    assert verify_res.json()["email_verified"] is True

    resend_2 = jwt_client.post("/auth/resend-verification", headers=headers)
    assert resend_2.status_code == 204

    rows_after = (
        db_session.execute(select(EmailOutboxRow).where(EmailOutboxRow.user_id == user_id))
        .scalars()
        .all()
    )
    assert len(rows_after) == 2


def test_outbox_is_scoped_to_current_user_newest_first_and_404_in_prod(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """GET /auth/outbox returns only the caller's emails newest first, and 404 in prod."""
    _signup_user(jwt_client, email="alice@example.test", display_name="Alice")
    _signup_user(jwt_client, email="bob@example.test", display_name="Bob")

    alice_token = _login_token(jwt_client, email="alice@example.test")
    bob_token = _login_token(jwt_client, email="bob@example.test")

    res_resend = jwt_client.post(
        "/auth/resend-verification",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert res_resend.status_code == 204

    alice_outbox = jwt_client.get(
        "/auth/outbox",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert alice_outbox.status_code == 200
    alice_items = alice_outbox.json()
    assert len(alice_items) == 2
    assert set(alice_items[0].keys()) == {"id", "subject", "body", "created_at"}
    assert alice_items[0]["created_at"] >= alice_items[1]["created_at"]

    bob_outbox = jwt_client.get(
        "/auth/outbox",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert bob_outbox.status_code == 200
    bob_items = bob_outbox.json()
    assert len(bob_items) == 1
    assert bob_items[0]["id"] not in {item["id"] for item in alice_items}

    prod_client, _ = _build_jwt_client(
        db_session,
        app_env="prod",
        cookie_secure=True,
        demo_login_enabled=False,
    )
    with prod_client:
        prod_res = prod_client.get(
            "/auth/outbox",
            headers={"Authorization": f"Bearer {alice_token}"},
        )
        assert prod_res.status_code == 404


def test_jwt_mode_requires_verified_email_for_create_and_accept_only(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """In jwt mode, unverified users get 403 on create deal and accept, and OK once verified."""
    alice = _signup_user(jwt_client, email="alice@example.test", display_name="Alice")
    bob = _signup_user(jwt_client, email="bob@example.test", display_name="Bob")
    alice_id = UUID(str(alice["id"]))
    bob_id = UUID(str(bob["id"]))

    alice_token = _login_token(jwt_client, email="alice@example.test")
    bob_token = _login_token(jwt_client, email="bob@example.test")
    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    bob_headers = {"Authorization": f"Bearer {bob_token}"}

    # Unverified user cannot create a deal
    create_unverified = jwt_client.post(
        "/deals",
        json=_deal_payload(bob_id),
        headers=alice_headers,
    )
    assert create_unverified.status_code == 403
    assert create_unverified.json() == {"detail": "Verify your email first"}

    # Verify Alice, then create deal succeeds
    alice_outbox = db_session.execute(
        select(EmailOutboxRow).where(EmailOutboxRow.user_id == alice_id)
    ).scalar_one()
    verify_alice = jwt_client.post(
        "/auth/verify-email",
        json={"token": _extract_verify_token(alice_outbox.body)},
    )
    assert verify_alice.status_code == 200

    create_verified = jwt_client.post(
        "/deals",
        json=_deal_payload(bob_id),
        headers=alice_headers,
    )
    assert create_verified.status_code == 201
    deal_data = create_verified.json()
    deal_id = deal_data["id"]
    content_hash = deal_data["latest_version"]["content_hash"]

    # Unverified Bob can view the deal, but cannot accept the contract version
    get_deal_res = jwt_client.get(f"/deals/{deal_id}", headers=bob_headers)
    assert get_deal_res.status_code == 200

    accept_unverified = jwt_client.post(
        f"/deals/{deal_id}/versions/1/accept",
        json={"content_hash": content_hash},
        headers=bob_headers,
    )
    assert accept_unverified.status_code == 403
    assert accept_unverified.json() == {"detail": "Verify your email first"}

    # Verify Bob, then accept succeeds
    bob_outbox = db_session.execute(
        select(EmailOutboxRow).where(EmailOutboxRow.user_id == bob_id)
    ).scalar_one()
    verify_bob = jwt_client.post(
        "/auth/verify-email",
        json={"token": _extract_verify_token(bob_outbox.body)},
    )
    assert verify_bob.status_code == 200

    accept_verified = jwt_client.post(
        f"/deals/{deal_id}/versions/1/accept",
        json={"content_hash": content_hash},
        headers=bob_headers,
    )
    assert accept_verified.status_code == 200
    assert accept_verified.json()["status"] == "locked"


def test_fake_mode_skips_verified_email_check(client: TestClient) -> None:
    """In fake auth mode, unverified users can create deals and accept contracts."""
    u1 = _signup_user(client, email="u1@example.test", display_name="User One")
    u2 = _signup_user(client, email="u2@example.test", display_name="User Two")
    assert u1["email_verified"] is False
    assert u2["email_verified"] is False

    create_res = client.post(
        "/deals",
        json=_deal_payload(str(u2["id"])),
        headers=as_user(str(u1["id"])),
    )
    assert create_res.status_code == 201
    deal_data = create_res.json()

    accept_res = client.post(
        f"/deals/{deal_data['id']}/versions/1/accept",
        json={"content_hash": deal_data["latest_version"]["content_hash"]},
        headers=as_user(str(u2["id"])),
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["status"] == "locked"


def test_auth_me_includes_is_admin_and_seed_users_marks_existing_verified(
    jwt_client: TestClient,
    db_session: Session,
) -> None:
    """GET /auth/me includes is_admin and seed_users marks existing demo users verified."""
    created = _signup_user(jwt_client, email="regular@example.test", display_name="Regular User")
    assert created["is_admin"] is False

    regular_token = _login_token(jwt_client, email="regular@example.test")
    me_regular = jwt_client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {regular_token}"},
    )
    assert me_regular.status_code == 200
    assert me_regular.json()["is_admin"] is False

    admin_login = jwt_client.post("/auth/demo-login", json={"user_id": str(ADMIN_ID)})
    assert admin_login.status_code == 200
    admin_data = admin_login.json()
    assert admin_data["user"]["is_admin"] is True
    assert admin_data["user"]["email_verified"] is True

    me_admin = jwt_client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {admin_data['access_token']}"},
    )
    assert me_admin.status_code == 200
    assert me_admin.json()["is_admin"] is True
    assert me_admin.json()["email_verified"] is True

    admin_row = db_session.get(User, ADMIN_ID)
    assert admin_row is not None
    admin_row.email_verified = False
    db_session.flush()

    seed_users(db_session)
    db_session.refresh(admin_row)
    assert admin_row.email_verified is True
