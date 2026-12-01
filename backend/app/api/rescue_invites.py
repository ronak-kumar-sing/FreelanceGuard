"""Rescue invite endpoints for FreelanceGuard."""

import logging
from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import AiAllowed, CurrentUserId, DbSession, Now, PrivateLLM
from app.schemas.api import InviteRanksIn, MyRescueInviteOut, RescueInviteOut
from app.services.rescue_invites import (
    answer_invite,
    create_invites,
    list_my_invites,
    list_rescue_invites,
    withdraw_invite,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["rescue_invites"])


@router.post(
    "/deals/{deal_id}/rescue/{rescue_id}/invites",
    status_code=status.HTTP_201_CREATED,
    response_model=list[RescueInviteOut],
)
def invite_candidates(
    deal_id: UUID,
    rescue_id: UUID,
    body: InviteRanksIn,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
    _ai: AiAllowed,
    private_llm: PrivateLLM,
) -> list[RescueInviteOut]:
    """Invite matched candidate freelancers by rank."""
    invites = create_invites(
        session,
        deal_id,
        rescue_id,
        user_id=current_user,
        ranks=body.ranks,
        now=now,
        client=private_llm,
    )
    logger.info("Created %d invites for rescue %s", len(invites), rescue_id)
    return [RescueInviteOut.from_row(inv, session) for inv in invites]


@router.get(
    "/deals/{deal_id}/rescue/{rescue_id}/invites",
    response_model=list[RescueInviteOut],
)
def get_rescue_invites(
    deal_id: UUID,
    rescue_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> list[RescueInviteOut]:
    """List all candidate invites for a rescue from the client's perspective."""
    invites = list_rescue_invites(
        session,
        deal_id,
        rescue_id,
        user_id=current_user,
        now=now,
    )
    return [RescueInviteOut.from_row(inv, session) for inv in invites]


@router.post(
    "/deals/{deal_id}/rescue/invites/{invite_id}/withdraw",
    response_model=RescueInviteOut,
)
def withdraw_rescue_invite(
    deal_id: UUID,
    invite_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> RescueInviteOut:
    """Withdraw a pending rescue invite."""
    invite = withdraw_invite(
        session,
        deal_id,
        invite_id,
        user_id=current_user,
        now=now,
    )
    logger.info("Withdrew invite %s for deal %s", invite_id, deal_id)
    return RescueInviteOut.from_row(invite, session)


@router.get(
    "/me/rescue-invites",
    response_model=list[MyRescueInviteOut],
)
def get_my_rescue_invites(
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> list[MyRescueInviteOut]:
    """List all rescue invites for the authenticated freelancer."""
    invites = list_my_invites(
        session,
        user_id=current_user,
        now=now,
    )
    return [MyRescueInviteOut.from_row(inv, session) for inv in invites]


@router.post(
    "/me/rescue-invites/{invite_id}/accept",
    response_model=MyRescueInviteOut,
)
def accept_rescue_invite(
    invite_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> MyRescueInviteOut:
    """Accept a pending rescue invite."""
    invite = answer_invite(
        session,
        invite_id,
        user_id=current_user,
        accept=True,
        now=now,
    )
    logger.info("Accepted invite %s", invite_id)
    return MyRescueInviteOut.from_row(invite, session)


@router.post(
    "/me/rescue-invites/{invite_id}/decline",
    response_model=MyRescueInviteOut,
)
def decline_rescue_invite(
    invite_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> MyRescueInviteOut:
    """Decline a pending rescue invite."""
    invite = answer_invite(
        session,
        invite_id,
        user_id=current_user,
        accept=False,
        now=now,
    )
    logger.info("Declined invite %s", invite_id)
    return MyRescueInviteOut.from_row(invite, session)
