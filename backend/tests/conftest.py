"""Pytest fixtures for database testing."""

import os
from collections.abc import Generator

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.session import make_engine


@pytest.fixture(scope="session")
def db_engine() -> Generator[Engine, None, None]:
    """Create a session-scoped database engine for testing."""
    url = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg:///freelanceguard_test")
    engine = make_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Yield a transactional database session rolled back after each test."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
