"""Integration test fixtures and helpers for FreelanceGuard API."""

from collections.abc import Generator
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.ai.agent.runner import build_graph
from app.ai.testing import FakeEmbeddingClient, FakeLLMClient, UnavailableLLMClient
from app.api.deps import (
    get_agent_app,
    get_db,
    get_embedding_client,
    get_llm_client,
    get_now,
    get_private_llm_client,
)
from app.config import Settings
from app.db.models import EventRow
from app.db.seed import seed_users
from app.main import create_app

FIXED_NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def as_user(user_id: UUID | str) -> dict[str, str]:
    """Return an HTTP headers dict containing the X-User-Id fake authentication header."""
    return {"X-User-Id": str(user_id)}


def set_event_times(session: Session, deal_id: UUID, when: datetime) -> None:
    """Put all events of a deal at one test time.

    The database stamps events with the real clock. Tests with fixed dates must set them,
    or their result changes with the day they run.
    """
    session.execute(update(EventRow).where(EventRow.deal_id == deal_id).values(created_at=when))
    session.flush()


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a TestClient with database session and clock dependencies overridden."""
    seed_users(db_session)

    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    app = create_app(
        settings=Settings(
            _env_file=None,
            app_env="test",
            auth_mode="fake",
            clarity_gate_required=False,
        ),
        session_factory=session_factory,
    )

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    def override_get_now() -> datetime:
        return FIXED_NOW

    fake_embedder = FakeEmbeddingClient()

    def override_get_embedding_client() -> FakeEmbeddingClient:
        return fake_embedder

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_now] = override_get_now
    app.dependency_overrides[get_embedding_client] = override_get_embedding_client

    agent_app = build_graph().compile(checkpointer=InMemorySaver())

    def override_get_agent_app():
        return agent_app

    def override_get_private_llm_client() -> UnavailableLLMClient:
        return UnavailableLLMClient()

    app.dependency_overrides[get_agent_app] = override_get_agent_app
    app.dependency_overrides[get_private_llm_client] = override_get_private_llm_client

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    """Provide a FakeLLMClient that tests can populate with responses."""
    return FakeLLMClient([])


@pytest.fixture
def gated_client(
    db_session: Session,
    fake_llm: FakeLLMClient,
) -> Generator[TestClient, None, None]:
    """Provide a TestClient with clarity_gate_required=True and fake_llm injected."""
    seed_users(db_session)
    db_session.commit()

    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    app = create_app(
        settings=Settings(
            _env_file=None,
            app_env="test",
            auth_mode="fake",
            clarity_gate_required=True,
        ),
        session_factory=session_factory,
        llm_client=fake_llm,
    )

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    def override_get_now() -> datetime:
        return FIXED_NOW

    def override_get_llm_client() -> FakeLLMClient:
        return fake_llm

    def override_get_private_llm_client() -> UnavailableLLMClient:
        return UnavailableLLMClient()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_now] = override_get_now
    app.dependency_overrides[get_llm_client] = override_get_llm_client
    app.dependency_overrides[get_private_llm_client] = override_get_private_llm_client

    with TestClient(app) as test_client:
        yield test_client
