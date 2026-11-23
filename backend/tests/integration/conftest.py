"""Integration test fixtures and helpers for DealGuard API."""

from collections.abc import Generator
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_db, get_now
from app.config import Settings
from app.db.seed import seed_users
from app.main import create_app

FIXED_NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def as_user(user_id: UUID | str) -> dict[str, str]:
    """Return an HTTP headers dict containing the X-User-Id fake authentication header."""
    return {"X-User-Id": str(user_id)}


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a TestClient with database session and clock dependencies overridden."""
    seed_users(db_session)

    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    app = create_app(
        settings=Settings(_env_file=None, app_env="test"),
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

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_now] = override_get_now

    with TestClient(app) as test_client:
        yield test_client
