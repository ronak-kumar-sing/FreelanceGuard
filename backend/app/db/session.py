"""Database engine and session factory management."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def make_engine(url: str) -> Engine:
    """Create a SQLAlchemy engine with connection pool pre-ping enabled."""
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a sessionmaker factory with expire_on_commit disabled."""
    return sessionmaker(bind=engine, expire_on_commit=False)
