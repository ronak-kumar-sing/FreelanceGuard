"""Integration tests for freelancer profile service and trust facts calculation."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.orm import Session

from app.ai.embeddings import LLMUnavailable
from app.ai.testing import FakeEmbeddingClient
from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow, SubmissionRow, User
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.country import Country
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.money import Currency
from app.domain.profile import ProfileIn
from app.schemas.api import ProfileOut
from app.services.profiles import get_profile, trust_facts, upsert_profile

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


class FailingEmbeddingClient:
    """Embedding client that always raises LLMUnavailable to test failure handling."""

    model: str = "failing-embedder"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Always raise LLMUnavailable."""
        raise LLMUnavailable("Embedding service unavailable")


@pytest.fixture(autouse=True)
def seed(db_session: Session) -> None:
    """Ensure seed users exist in the test database."""
    seed_users(db_session)


def _make_profile_in(**overrides: object) -> ProfileIn:
    """Construct a valid ProfileIn instance for testing."""
    data = {
        "headline": "Full-Stack Engineer",
        "skills": ["python", "fastapi", "postgres"],
        "languages": ["en", "ja"],
        "currency": Currency.JPY,
        "rate_min": 50000,
        "rate_max": 80000,
        "available_from": date(2026, 12, 1),
        "hours_per_week": 40,
        "bio": "Specialized in backend APIs.",
        "open_to_rescue": False,
    }
    data.update(overrides)
    return ProfileIn(**data)


def test_upsert_creates_and_updates_profile(db_session: Session) -> None:
    """Upsert creates a new profile with embeddings and updates existing fields."""
    embedder = FakeEmbeddingClient()
    p_in = _make_profile_in(headline="Initial Headline", open_to_rescue=True)

    row = upsert_profile(db_session, embedder, user_id=FREELANCER_ID, data=p_in, now=NOW)
    assert row.headline == "Initial Headline"
    assert row.open_to_rescue is True
    assert row.embedding is not None
    assert len(row.embedding) == 1024
    assert row.embedding_model == embedder.model

    retrieved = get_profile(db_session, user_id=FREELANCER_ID)
    assert retrieved is not None
    assert retrieved.headline == "Initial Headline"

    # Update profile
    p_update = _make_profile_in(headline="Updated Headline", open_to_rescue=False)
    updated_row = upsert_profile(
        db_session, embedder, user_id=FREELANCER_ID, data=p_update, now=NOW
    )
    assert updated_row.headline == "Updated Headline"
    assert updated_row.open_to_rescue is False
    assert updated_row.embedding is not None


def test_embedder_failure_saves_with_searchable_false(db_session: Session) -> None:
    """Embedder failure does not block profile saving; saved with searchable=False."""
    failing_embedder = FailingEmbeddingClient()
    p_in = _make_profile_in(headline="Resilient Engineer")

    row = upsert_profile(db_session, failing_embedder, user_id=FREELANCER_ID, data=p_in, now=NOW)
    assert row.user_id == FREELANCER_ID
    assert row.headline == "Resilient Engineer"
    assert row.embedding is None
    assert row.embedding_model is None

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    out = ProfileOut.from_row(row, tf)
    assert out.searchable is False


def test_open_to_rescue_defaults_to_false(db_session: Session) -> None:
    """open_to_rescue defaults to False in ProfileIn and persistence."""
    embedder = FakeEmbeddingClient()
    p_in = ProfileIn(
        headline="Default Rescue Profile",
        skills=["python"],
        languages=["en"],
        currency=Currency.INR,
        rate_min=100000,
        rate_max=200000,
        available_from=date(2026, 12, 1),
        hours_per_week=20,
    )
    assert p_in.open_to_rescue is False

    row = upsert_profile(db_session, embedder, user_id=FREELANCER_ID, data=p_in, now=NOW)
    assert row.open_to_rescue is False


def test_trust_facts_new_for_user_with_no_deals(db_session: Session) -> None:
    """A user with no deal history displays status 'new' and on_time_percent None."""
    new_user = User(
        id=uuid.uuid4(),
        email="newuser@example.test",
        display_name="New User",
        email_verified=True,
    )
    db_session.add(new_user)
    db_session.flush()

    tf = trust_facts(db_session, user_id=new_user.id)
    assert tf.status == "new"
    assert tf.completed_milestones == 0
    assert tf.deals_abandoned == 0
    assert tf.on_time_percent is None


def test_trust_facts_one_paid_milestone_submitted_before_due_date(
    db_session: Session,
) -> None:
    """Paid milestone with first submission on/before due date gives completed=1 and on-time=100."""
    deal = DealRow(
        id=uuid.uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title="Timely Website Project",
        country=Country.JP,
        currency=Currency.JPY,
        status=DealStatus.LOCKED,
    )
    db_session.add(deal)

    milestone = MilestoneRow(
        id=uuid.uuid4(),
        deal_id=deal.id,
        position=1,
        title="Delivery 1",
        done_when=["Complete deliverable"],
        price_amount=50000,
        due_date=date(2026, 12, 15),
        status=MilestoneStatus.PAID,
        has_submission=True,
    )
    db_session.add(milestone)
    db_session.flush()

    submission = SubmissionRow(
        id=uuid.uuid4(),
        deal_id=deal.id,
        milestone_id=milestone.id,
        submitted_by_id=FREELANCER_ID,
        round=1,
        created_at=datetime(2026, 12, 12, 14, 0, tzinfo=UTC),
    )
    db_session.add(submission)
    db_session.flush()

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    assert tf.completed_milestones == 1
    assert tf.on_time_percent == 100
    assert tf.deals_abandoned == 0
    assert tf.status == "has_history"


def test_trust_facts_ghosted_milestone_counts_as_abandoned(db_session: Session) -> None:
    """A milestone in status ghosted increments deals_abandoned."""
    deal = DealRow(
        id=uuid.uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title="Abandoned Contract",
        country=Country.IN,
        currency=Currency.INR,
        status=DealStatus.LOCKED,
    )
    db_session.add(deal)

    milestone = MilestoneRow(
        id=uuid.uuid4(),
        deal_id=deal.id,
        position=1,
        title="Ghosted Deliverable",
        done_when=["Pending deliverable"],
        price_amount=100000,
        due_date=date(2026, 12, 1),
        status=MilestoneStatus.GHOSTED,
        ghosted_at=NOW,
    )
    db_session.add(milestone)
    db_session.flush()

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    assert tf.deals_abandoned == 1
    assert tf.completed_milestones == 0
    assert tf.status == "has_history"


def test_trust_facts_dispute_resolved_by_payment_is_completed_not_abandoned(
    db_session: Session,
) -> None:
    """A disputed milestone decided for freelancer ends in paid and counts as completed."""
    deal = DealRow(
        id=uuid.uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title="Disputed Then Resolved",
        country=Country.JP,
        currency=Currency.JPY,
        status=DealStatus.LOCKED,
    )
    db_session.add(deal)

    milestone = MilestoneRow(
        id=uuid.uuid4(),
        deal_id=deal.id,
        position=1,
        title="Resolved Deliverable",
        done_when=["Work accepted"],
        price_amount=70000,
        due_date=date(2026, 12, 10),
        status=MilestoneStatus.PAID,
    )
    db_session.add(milestone)
    db_session.flush()

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    assert tf.completed_milestones == 1
    assert tf.deals_abandoned == 0
    assert tf.status == "has_history"


def test_transferred_milestone_still_counts_as_abandoned(db_session: Session) -> None:
    """A milestone that was ghosted and later transferred still counts as abandoned."""
    deal = DealRow(
        id=uuid.uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title="Transferred Contract",
        country=Country.JP,
        currency=Currency.JPY,
        status=DealStatus.LOCKED,
    )
    db_session.add(deal)

    milestone = MilestoneRow(
        id=uuid.uuid4(),
        deal_id=deal.id,
        position=1,
        title="Transferred Deliverable",
        done_when=["Pending deliverable"],
        price_amount=80000,
        due_date=date(2026, 12, 1),
        status=MilestoneStatus.TRANSFERRED,
        ghosted_at=NOW,
    )
    db_session.add(milestone)
    db_session.flush()

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    assert tf.deals_abandoned == 1
    assert tf.completed_milestones == 0
    assert tf.status == "has_history"


def test_ghosted_then_paid_after_dispute_not_counted(db_session: Session) -> None:
    """A ghosted milestone whose dispute was decided for freelancer ends paid and is not counted."""
    deal = DealRow(
        id=uuid.uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title="Ghosted Then Resolved In Favor",
        country=Country.JP,
        currency=Currency.JPY,
        status=DealStatus.LOCKED,
    )
    db_session.add(deal)

    milestone = MilestoneRow(
        id=uuid.uuid4(),
        deal_id=deal.id,
        position=1,
        title="Disputed Deliverable",
        done_when=["Work accepted after dispute"],
        price_amount=70000,
        due_date=date(2026, 12, 10),
        status=MilestoneStatus.PAID,
        ghosted_at=NOW,
    )
    db_session.add(milestone)
    db_session.flush()

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    assert tf.deals_abandoned == 0
    assert tf.completed_milestones == 1
    assert tf.status == "has_history"
