"""Integration tests for the idempotent cloud database seed service."""

from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.testing import FakeEmbeddingClient
from app.config import Settings
from app.db.models import Deal as DealRow
from app.db.models import DocumentRow, FreelancerProfileRow, User
from app.services.cloud_seed import run_cloud_seed

FIXED_NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def test_cloud_seed_creates_and_is_idempotent(db_session: Session) -> None:
    """First run creates seed data and demo deal; second run creates nothing."""
    settings = Settings(_env_file=None, app_env="demo")
    embedder = FakeEmbeddingClient()

    # First run: creates entities
    report1 = run_cloud_seed(db_session, settings, embedder, now=FIXED_NOW)
    assert report1.users > 0
    assert report1.profiles > 0
    assert report1.documents > 0
    assert report1.demo_deal_created is True

    # Record row counts in database after first run
    user_count_1 = db_session.scalar(sa.select(sa.func.count(User.id)))
    profile_count_1 = db_session.scalar(sa.select(sa.func.count(FreelancerProfileRow.user_id)))
    doc_count_1 = db_session.scalar(sa.select(sa.func.count(DocumentRow.id)))
    deal_count_1 = db_session.scalar(sa.select(sa.func.count(DealRow.id)))

    # Second run: creates nothing new
    report2 = run_cloud_seed(db_session, settings, embedder, now=FIXED_NOW)
    assert report2.users == 0
    assert report2.profiles == 0
    assert report2.documents == 0
    assert report2.demo_deal_created is False

    # Row counts must remain strictly identical
    user_count_2 = db_session.scalar(sa.select(sa.func.count(User.id)))
    profile_count_2 = db_session.scalar(sa.select(sa.func.count(FreelancerProfileRow.user_id)))
    doc_count_2 = db_session.scalar(sa.select(sa.func.count(DocumentRow.id)))
    deal_count_2 = db_session.scalar(sa.select(sa.func.count(DealRow.id)))

    assert user_count_1 == user_count_2
    assert profile_count_1 == profile_count_2
    assert doc_count_1 == doc_count_2
    assert deal_count_1 == deal_count_2


def test_cloud_seed_refuses_in_production(db_session: Session) -> None:
    """Cloud seed raises RuntimeError if app_env is prod."""
    settings = Settings(_env_file=None, app_env="prod")
    embedder = FakeEmbeddingClient()

    with pytest.raises(RuntimeError, match="The cloud seed never runs in production"):
        run_cloud_seed(db_session, settings, embedder, now=FIXED_NOW)
