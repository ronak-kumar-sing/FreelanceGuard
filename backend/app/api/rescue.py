"""Rescue endpoints for FreelanceGuard deals."""

import logging
from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import LLM, AiAllowed, CurrentUserId, DbSession, Embedder, Now
from app.schemas.api import (
    RescueConfirmIn,
    RescueRequestOut,
    RoleSkillsIn,
    SharedHandoverOut,
)
from app.services.rescue import get_latest_rescue, set_role_skills, start_rescue
from app.services.rescue_confirm import confirm_rescue, get_shared_handover
from app.services.rescue_match import run_match

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["rescue"])


@router.post(
    "/{deal_id}/rescue",
    status_code=status.HTTP_201_CREATED,
    response_model=RescueRequestOut,
)
def create_rescue(
    deal_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> RescueRequestOut:
    """Start an AI rescue for unfinished work in a deal."""
    rescue = start_rescue(
        client=llm,
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        today=now.date(),
    )
    logger.info("Rescue %s created for deal %s", rescue.id, deal_id)
    return RescueRequestOut.from_row(rescue)


@router.get(
    "/{deal_id}/rescue",
    response_model=RescueRequestOut,
)
def get_rescue(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> RescueRequestOut:
    """Get the latest rescue request for a deal (members only)."""
    rescue = get_latest_rescue(
        session=session,
        deal_id=deal_id,
        user_id=current_user,
    )
    return RescueRequestOut.from_row(rescue)


@router.put(
    "/{deal_id}/rescue/{rescue_id}/skills",
    response_model=RescueRequestOut,
)
def update_rescue_skills(
    deal_id: UUID,
    rescue_id: UUID,
    body: RoleSkillsIn,
    session: DbSession,
    current_user: CurrentUserId,
) -> RescueRequestOut:
    """Update role skills for a draft rescue request (client only)."""
    rescue = set_role_skills(
        session=session,
        deal_id=deal_id,
        rescue_id=rescue_id,
        user_id=current_user,
        skills=body.skills,
    )
    logger.info("Rescue %s skills updated for deal %s", rescue.id, deal_id)
    return RescueRequestOut.from_row(rescue)


@router.post(
    "/{deal_id}/rescue/{rescue_id}/match",
    response_model=RescueRequestOut,
)
def match_rescue(
    deal_id: UUID,
    rescue_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
    embedder: Embedder,
) -> RescueRequestOut:
    """Find and rank candidate freelancers to rescue unfinished work in a deal."""
    rescue = run_match(
        client=llm,
        embedder=embedder,
        session=session,
        deal_id=deal_id,
        rescue_id=rescue_id,
        user_id=current_user,
        today=now.date(),
    )
    logger.info("Rescue %s matched for deal %s", rescue.id, deal_id)
    return RescueRequestOut.from_row(rescue)


@router.post(
    "/{deal_id}/rescue/{rescue_id}/confirm",
    response_model=RescueRequestOut,
)
def confirm_rescue_endpoint(
    deal_id: UUID,
    rescue_id: UUID,
    body: RescueConfirmIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> RescueRequestOut:
    """Confirm a matched rescue by selecting an accepted candidate invite."""
    rescue = confirm_rescue(
        session=session,
        deal_id=deal_id,
        rescue_id=rescue_id,
        user_id=current_user,
        invite_id=body.invite_id,
        now=now,
        llm=llm,
    )
    logger.info("Rescue %s confirmed for deal %s", rescue.id, deal_id)
    return RescueRequestOut.from_row(rescue)


@router.get(
    "/{deal_id}/handover",
    response_model=SharedHandoverOut,
)
def get_shared_handover_endpoint(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> SharedHandoverOut:
    """Get the shared handover pack for a rescued deal (members only)."""
    handover = get_shared_handover(
        session=session,
        new_deal_id=deal_id,
        user_id=current_user,
    )
    return SharedHandoverOut(**handover)
