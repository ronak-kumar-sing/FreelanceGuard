"""Integration tests for rescue profile pool seeding and idempotency."""

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.testing import FakeEmbeddingClient
from app.config import Settings
from app.db.models import FreelancerProfileRow, User
from app.services.rescue_seed import seed_rescue_profiles


def test_seed_rescue_profiles_is_idempotent(db_session: Session) -> None:
    """Seeding twice produces exactly 50 profiles and users, not duplicates."""
    embedder = FakeEmbeddingClient()
    test_settings = Settings(_env_file=None, app_env="test")

    # First seeding run
    count1 = seed_rescue_profiles(db_session, embedder, test_settings)
    assert count1 == 50

    profile_count_first = db_session.execute(
        sa.select(sa.func.count()).select_from(FreelancerProfileRow)
    ).scalar_one()
    assert profile_count_first == 50

    # Second seeding run should be idempotent
    count2 = seed_rescue_profiles(db_session, embedder, test_settings)
    assert count2 == 50

    profile_count_second = db_session.execute(
        sa.select(sa.func.count()).select_from(FreelancerProfileRow)
    ).scalar_one()
    assert profile_count_second == 50

    # Verify 50 fake users exist
    user_count = db_session.execute(
        sa.select(sa.func.count()).select_from(User).where(User.email.like("fake.fp%@example.test"))
    ).scalar_one()
    assert user_count == 50


def test_seed_refuses_to_run_in_production(db_session: Session) -> None:
    """Rescue seeding refuses to run if app_env is production."""
    embedder = FakeEmbeddingClient()
    prod_settings = Settings(_env_file=None, app_env="prod")

    with pytest.raises(RuntimeError, match="Refusing to seed"):
        seed_rescue_profiles(db_session, embedder, prod_settings)
