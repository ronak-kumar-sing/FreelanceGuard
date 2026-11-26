"""Freelancer profile storage and trust metrics service."""

import logging
from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.db.models import Deal, FreelancerProfileRow, MilestoneRow, SubmissionRow
from app.domain.deal import MilestoneStatus
from app.domain.profile import ProfileIn, TrustFacts, profile_text

logger = logging.getLogger(__name__)


def upsert_profile(
    session: Session,
    embedder: EmbeddingClient,
    *,
    user_id: UUID,
    data: ProfileIn,
    now: datetime,
) -> FreelancerProfileRow:
    """Create or update a freelancer profile with vector embeddings.

    Embedding errors do not fail profile creation; the profile is stored with
    embedding=None and searchable=False. Only the user_id is logged on error.
    """
    if not isinstance(data, ProfileIn):
        data = ProfileIn.model_validate(data)

    embedding: list[float] | None = None
    embedding_model: str | None = None

    try:
        text = profile_text(data)
        vectors = embedder.embed([text])
        if vectors and len(vectors) == 1 and len(vectors[0]) == 1024:
            embedding = vectors[0]
            embedding_model = getattr(embedder, "model", None) or "unknown"
        else:
            logger.warning("Embedding dimension mismatch for user_id=%s", user_id)
    except Exception:
        logger.warning("Embedding failed for user_id=%s", user_id)

    profile = session.get(FreelancerProfileRow, user_id)
    if profile is None:
        profile = FreelancerProfileRow(
            user_id=user_id,
            headline=data.headline,
            skills=data.skills,
            languages=data.languages,
            currency=data.currency,
            rate_min=data.rate_min,
            rate_max=data.rate_max,
            available_from=data.available_from,
            hours_per_week=data.hours_per_week,
            bio=data.bio,
            open_to_rescue=data.open_to_rescue,
            embedding=embedding,
            embedding_model=embedding_model,
            updated_at=now,
        )
        session.add(profile)
    else:
        profile.headline = data.headline
        profile.skills = data.skills
        profile.languages = data.languages
        profile.currency = data.currency
        profile.rate_min = data.rate_min
        profile.rate_max = data.rate_max
        profile.available_from = data.available_from
        profile.hours_per_week = data.hours_per_week
        profile.bio = data.bio
        profile.open_to_rescue = data.open_to_rescue
        profile.embedding = embedding
        profile.embedding_model = embedding_model
        profile.updated_at = now

    session.flush()
    return profile


def get_profile(session: Session, *, user_id: UUID) -> FreelancerProfileRow | None:
    """Retrieve a freelancer profile by user ID or return None."""
    return session.get(FreelancerProfileRow, user_id)


def trust_facts(session: Session, *, user_id: UUID) -> TrustFacts:
    """Calculate trust metrics for a freelancer from their completed milestone history."""
    # Count distinct deals with at least one ghosted milestone where the user is freelancer
    abandoned_stmt = (
        sa.select(sa.func.count(sa.distinct(MilestoneRow.deal_id)))
        .join(Deal, MilestoneRow.deal_id == Deal.id)
        .where(
            Deal.freelancer_id == user_id,
            MilestoneRow.ghosted_at.is_not(None),
            MilestoneRow.status != MilestoneStatus.PAID,
        )
    )
    deals_abandoned = session.execute(abandoned_stmt).scalar() or 0

    # Milestones paid where user is freelancer
    paid_stmt = (
        sa.select(MilestoneRow)
        .join(Deal, MilestoneRow.deal_id == Deal.id)
        .where(
            Deal.freelancer_id == user_id,
            MilestoneRow.status == MilestoneStatus.PAID,
        )
        .order_by(MilestoneRow.position)
    )
    paid_milestones = list(session.execute(paid_stmt).scalars().all())
    completed_milestones = len(paid_milestones)

    on_time_percent: int | None = None
    if paid_milestones:
        paid_milestone_ids = [m.id for m in paid_milestones]
        sub_stmt = (
            sa.select(SubmissionRow)
            .where(SubmissionRow.milestone_id.in_(paid_milestone_ids))
            .order_by(
                SubmissionRow.milestone_id,
                SubmissionRow.created_at.asc(),
                SubmissionRow.round.asc(),
            )
        )
        subs = list(session.execute(sub_stmt).scalars().all())

        # Group by milestone_id to find first submission
        first_sub_by_m: dict[UUID, SubmissionRow] = {}
        for sub in subs:
            if sub.milestone_id not in first_sub_by_m:
                first_sub_by_m[sub.milestone_id] = sub

        milestones_with_subs = [m for m in paid_milestones if m.id in first_sub_by_m]
        if milestones_with_subs:
            on_time_count = 0
            for m in milestones_with_subs:
                first_sub = first_sub_by_m[m.id]
                sub_dt = first_sub.created_at
                sub_date = sub_dt.astimezone(UTC).date() if sub_dt.tzinfo else sub_dt.date()
                if sub_date <= m.due_date:
                    on_time_count += 1
            on_time_percent = round((on_time_count / len(milestones_with_subs)) * 100)

    status = "new" if completed_milestones == 0 and deals_abandoned == 0 else "has_history"

    return TrustFacts(
        completed_milestones=completed_milestones,
        on_time_percent=on_time_percent,
        deals_abandoned=deals_abandoned,
        status=status,
    )
