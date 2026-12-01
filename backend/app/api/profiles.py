"""Freelancer profile API endpoints for FreelanceGuard."""

import logging

from fastapi import APIRouter, HTTPException, status

from app.api.deps import AiAllowed, CurrentUserId, DbSession, Embedder, Now
from app.domain.profile import ProfileIn
from app.schemas.api import ProfileOut
from app.services.profiles import get_profile, trust_facts, upsert_profile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me/profile", tags=["profiles"])


@router.get("", response_model=ProfileOut)
def get_my_profile(
    session: DbSession,
    current_user: CurrentUserId,
) -> ProfileOut:
    """Retrieve the current user's freelancer profile and trust facts."""
    profile = get_profile(session, user_id=current_user)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found",
        )
    trust = trust_facts(session, user_id=current_user)
    return ProfileOut.from_row(profile, trust)


@router.put("", response_model=ProfileOut)
def update_my_profile(
    body: ProfileIn,
    session: DbSession,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    embedder: Embedder,
    now: Now,
) -> ProfileOut:
    """Create or update the current user's freelancer profile."""
    profile = upsert_profile(
        session,
        embedder,
        user_id=current_user,
        data=body,
        now=now,
    )
    trust = trust_facts(session, user_id=current_user)
    return ProfileOut.from_row(profile, trust)
