"""Integration tests for auth rate limiting, AI per-minute limits, and daily AI budgets."""

import json
import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.ai.testing import FakeLLMClient
from app.api.deps import get_client_ip, get_db, get_now
from app.config import Settings
from app.db.models import AiBudgetUsageRow, User
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.main import create_app
from app.services.passwords import hash_password
from tests.integration.conftest import as_user

TEST_JWT_SECRET = "test-jwt-secret-key-with-plenty-of-entropy-123456"


def _make_client(
    db_session: Session,
    *,
    auth_mode: Literal["jwt", "fake"] = "fake",
    rate_limit_auth_per_minute: int = 10,
    rate_limit_ai_per_minute: int = 6,
    ai_daily_limit_per_user: int = 50,
    trust_proxy_headers: bool = False,
    llm_client: FakeLLMClient | None = None,
    now_box: list[datetime] | None = None,
    clock_box: list[float] | None = None,
) -> TestClient:
    """Create a TestClient with configurable rate-limit settings and fake clocks."""
    seed_users(db_session)
    db_session.commit()
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_mode=auth_mode,
        jwt_secret=SecretStr(TEST_JWT_SECRET),
        clarity_gate_required=False,
        rate_limit_auth_per_minute=rate_limit_auth_per_minute,
        rate_limit_ai_per_minute=rate_limit_ai_per_minute,
        ai_daily_limit_per_user=ai_daily_limit_per_user,
        trust_proxy_headers=trust_proxy_headers,
    )
    application = create_app(
        settings=settings,
        session_factory=session_factory,
        llm_client=llm_client,
    )

    clock = clock_box if clock_box is not None else [1000.0]
    current_now = now_box if now_box is not None else [datetime(2026, 12, 1, 9, 0, tzinfo=UTC)]
    application.state.monotonic = lambda: clock[0]

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    def override_get_now() -> datetime:
        return current_now[0]

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_now] = override_get_now
    return TestClient(application)


def _chat_draft_json() -> str:
    """Return a valid fake LLM JSON response for POST /ai/chat-to-deal."""
    return json.dumps(
        {
            "title": "Cafe Branding",
            "country": "IN",
            "currency": "INR",
            "milestones": [
                {
                    "title": "Logo Design",
                    "done_when": ["Vector SVG", "PNG 3 sizes"],
                    "price_major": 15000,
                    "due_date": "2026-12-05",
                    "evidence": ["Logo design for 15k"],
                }
            ],
            "missing_info": [],
        }
    )


def test_eleventh_login_returns_429_with_retry_after(db_session: Session) -> None:
    """The 11th login attempt within a minute returns 429 with Retry-After."""
    password = "correct-horse-battery-99"
    user = User(
        id=uuid.uuid4(),
        email="ratelimit@example.test",
        display_name="Rate Limit User",
        password_hash=hash_password(password),
        email_verified=True,
    )
    db_session.add(user)
    db_session.commit()

    clock = [100.0]
    with _make_client(db_session, auth_mode="jwt", clock_box=clock) as test_client:
        for i in range(10):
            clock[0] = 100.0 + i
            res = test_client.post(
                "/auth/login",
                json={"email": "ratelimit@example.test", "password": password},
            )
            assert res.status_code == 200

        clock[0] = 110.0
        blocked = test_client.post(
            "/auth/login",
            json={"email": "ratelimit@example.test", "password": password},
        )
        assert blocked.status_code == 429
        assert blocked.json() == {"detail": "Too many attempts. Wait a minute and try again."}
        assert blocked.headers["Retry-After"] == "50"

        clock[0] = 160.0
        recovered = test_client.post(
            "/auth/login",
            json={"email": "ratelimit@example.test", "password": password},
        )
        assert recovered.status_code == 200


def test_seventh_ai_call_in_minute_returns_429_in_fake_mode(db_session: Session) -> None:
    """In fake auth mode, the 7th AI call per user in a minute returns 429."""
    fake_llm = FakeLLMClient([_chat_draft_json() for _ in range(10)])
    clock = [500.0]

    with _make_client(
        db_session,
        auth_mode="fake",
        llm_client=fake_llm,
        clock_box=clock,
    ) as test_client:
        for _ in range(6):
            res = test_client.post(
                "/ai/chat-to-deal",
                json={"chat_text": "Asha: Can you design a logo for 15000 INR?"},
                headers=as_user(CLIENT_ID),
            )
            assert res.status_code == 200

        clock[0] = 505.0
        blocked = test_client.post(
            "/ai/chat-to-deal",
            json={"chat_text": "Asha: Can you design a logo for 15000 INR?"},
            headers=as_user(CLIENT_ID),
        )
        assert blocked.status_code == 429
        assert blocked.json() == {"detail": "Too many AI requests. Wait a minute."}
        assert blocked.headers["Retry-After"] == "55"

        # Another user is unaffected by CLIENT_ID's minute limit.
        other_user_res = test_client.post(
            "/ai/chat-to-deal",
            json={"chat_text": "Asha: Can you design a logo for 15000 INR?"},
            headers=as_user(FREELANCER_ID),
        )
        assert other_user_res.status_code == 200

        clock[0] = 560.0
        recovered = test_client.post(
            "/ai/chat-to-deal",
            json={"chat_text": "Asha: Can you design a logo for 15000 INR?"},
            headers=as_user(CLIENT_ID),
        )
        assert recovered.status_code == 200


def test_daily_budget_blocks_third_ai_call_with_midnight_retry_after(
    db_session: Session,
) -> None:
    """With a daily budget of 2, the 3rd AI call returns 429 with seconds until UTC midnight."""
    fake_llm = FakeLLMClient([_chat_draft_json() for _ in range(5)])
    now_box = [datetime(2026, 12, 1, 23, 0, tzinfo=UTC)]

    with _make_client(
        db_session,
        auth_mode="fake",
        rate_limit_ai_per_minute=10,
        ai_daily_limit_per_user=2,
        llm_client=fake_llm,
        now_box=now_box,
    ) as test_client:
        for _ in range(2):
            res = test_client.post(
                "/ai/chat-to-deal",
                json={"chat_text": "Asha: Logo for 15000 INR"},
                headers=as_user(CLIENT_ID),
            )
            assert res.status_code == 200

        blocked = test_client.post(
            "/ai/chat-to-deal",
            json={"chat_text": "Asha: Logo for 15000 INR"},
            headers=as_user(CLIENT_ID),
        )
        assert blocked.status_code == 429
        assert blocked.json() == {
            "detail": "Daily AI limit reached (2 requests). Try again tomorrow."
        }
        assert blocked.headers["Retry-After"] == "3600"

        # Next UTC day grants a fresh daily budget.
        now_box[0] = datetime(2026, 12, 2, 0, 1, tzinfo=UTC)
        next_day = test_client.post(
            "/ai/chat-to-deal",
            json={"chat_text": "Asha: Logo for 15000 INR"},
            headers=as_user(CLIENT_ID),
        )
        assert next_day.status_code == 200


def test_daily_budget_row_counts_per_user(db_session: Session) -> None:
    """ai_budget_usage tracks daily AI request counts independently per user."""
    fake_llm = FakeLLMClient([_chat_draft_json() for _ in range(5)])
    now_box = [datetime(2026, 12, 1, 9, 0, tzinfo=UTC)]

    with _make_client(
        db_session,
        auth_mode="fake",
        rate_limit_ai_per_minute=10,
        ai_daily_limit_per_user=2,
        llm_client=fake_llm,
        now_box=now_box,
    ) as test_client:
        for _ in range(2):
            assert (
                test_client.post(
                    "/ai/chat-to-deal",
                    json={"chat_text": "Asha: Logo for 15000 INR"},
                    headers=as_user(CLIENT_ID),
                ).status_code
                == 200
            )
        assert (
            test_client.post(
                "/ai/chat-to-deal",
                json={"chat_text": "Asha: Logo for 15000 INR"},
                headers=as_user(CLIENT_ID),
            ).status_code
            == 429
        )
        assert (
            test_client.post(
                "/ai/chat-to-deal",
                json={"chat_text": "Asha: Logo for 15000 INR"},
                headers=as_user(FREELANCER_ID),
            ).status_code
            == 200
        )

    day = date(2026, 12, 1)
    client_usage = db_session.get(AiBudgetUsageRow, (CLIENT_ID, day))
    freelancer_usage = db_session.get(AiBudgetUsageRow, (FREELANCER_ID, day))
    assert client_usage is not None and client_usage.count == 2
    assert freelancer_usage is not None and freelancer_usage.count == 1


def test_x_forwarded_for_used_only_when_trust_proxy_headers_enabled(
    db_session: Session,
) -> None:
    """X-Forwarded-For selects client IP only when trust_proxy_headers is True."""
    # When trust_proxy_headers is False, X-Forwarded-For is ignored.
    with _make_client(
        db_session,
        rate_limit_auth_per_minute=2,
        trust_proxy_headers=False,
    ) as untrusted_client:
        for _ in range(2):
            res = untrusted_client.post(
                "/auth/demo-login",
                json={"user_id": str(CLIENT_ID)},
                headers={"X-Forwarded-For": "198.51.100.1"},
            )
            assert res.status_code == 200

        blocked = untrusted_client.post(
            "/auth/demo-login",
            json={"user_id": str(CLIENT_ID)},
            headers={"X-Forwarded-For": "198.51.100.2"},
        )
        assert blocked.status_code == 429

    # When trust_proxy_headers is True, the right-most X-Forwarded-For IP is used.
    with _make_client(
        db_session,
        rate_limit_auth_per_minute=2,
        trust_proxy_headers=True,
    ) as trusted_client:
        for spoofed_client_ip in ("10.0.0.1", "10.0.0.2"):
            res = trusted_client.post(
                "/auth/demo-login",
                json={"user_id": str(CLIENT_ID)},
                headers={"X-Forwarded-For": f"{spoofed_client_ip}, 198.51.100.1"},
            )
            assert res.status_code == 200

        blocked = trusted_client.post(
            "/auth/demo-login",
            json={"user_id": str(CLIENT_ID)},
            headers={"X-Forwarded-For": "10.0.0.9, 198.51.100.1"},
        )
        assert blocked.status_code == 429

        other_ip = trusted_client.post(
            "/auth/demo-login",
            json={"user_id": str(CLIENT_ID)},
            headers={"X-Forwarded-For": "198.51.100.1, 198.51.100.2"},
        )
        assert other_ip.status_code == 200


def test_get_client_ip_uses_rightmost_x_forwarded_for(db_session: Session) -> None:
    """With trust_proxy_headers=True, get_client_ip returns the right-most non-empty address."""
    with _make_client(db_session, trust_proxy_headers=True) as trusted_client:
        req = Request(
            {
                "type": "http",
                "app": trusted_client.app,
                "headers": [(b"x-forwarded-for", b"1.1.1.1, 2.2.2.2")],
                "client": ("127.0.0.1", 12345),
            }
        )
        assert get_client_ip(req) == "2.2.2.2"

        req_empty_parts = Request(
            {
                "type": "http",
                "app": trusted_client.app,
                "headers": [(b"x-forwarded-for", b" , , ")],
                "client": ("127.0.0.1", 12345),
            }
        )
        assert get_client_ip(req_empty_parts) == "127.0.0.1"
