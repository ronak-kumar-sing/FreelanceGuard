"""Postgres checkpointer for LangGraph deal assistant."""

import logging

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

logger = logging.getLogger(__name__)


def _normalize_database_url(database_url: str) -> str:
    """Convert SQLAlchemy postgresql+psycopg URL to standard libpq postgresql URL."""
    if database_url.startswith("postgresql+psycopg://"):
        return database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    if database_url.startswith("postgresql+psycopg2://"):
        return database_url.replace("postgresql+psycopg2://", "postgresql://", 1)
    return database_url


def make_postgres_checkpointer(database_url: str) -> PostgresSaver:
    """Create a PostgresSaver with ConnectionPool without calling setup()."""
    conninfo = _normalize_database_url(database_url)
    pool = ConnectionPool(
        conninfo,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
        max_size=4,
    )
    return PostgresSaver(pool)


def main() -> None:
    """CLI entrypoint for setup: creates checkpoint tables idempotently."""
    from app.config import get_settings

    settings = get_settings()
    saver = make_postgres_checkpointer(settings.database_url)
    saver.setup()
    logger.info("checkpointer tables ready")


if __name__ == "__main__":
    main()
