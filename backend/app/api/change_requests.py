"""Change request API endpoints for FreelanceGuard."""

import logging
from uuid import UUID

from fastapi import APIRouter, status
from sqlalchemy import select

from app.ai.features.change_classifier import classify_change
from app.ai.llm_client import (
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
)
from app.api.deps import LLM, AiAllowed, CurrentUserId, DbSession, Now
from app.db.models import ChangeRequestRow
from app.db.models import Deal as DealRow
from app.schemas.api import ChangeRequestIn, ChangeRequestOut, DecisionIn
from app.services.change_requests import create_change_request, decide_change_request
from app.services.contracts import role_in_deal

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["change-requests"])


@router.post(
    "/{deal_id}/change-requests",
    status_code=status.HTTP_201_CREATED,
    response_model=ChangeRequestOut,
)
def submit_change_request(
    deal_id: UUID,
    body: ChangeRequestIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> ChangeRequestOut:
    """Submit a change request on a locked milestone and run AI classification."""
    cr_row = create_change_request(
        session=session,
        deal_id=deal_id,
        milestone_id=body.milestone_id,
        user_id=current_user,
        text=body.text,
        now=now,
    )

    ai_error: str | None = None
    try:
        cr_row = classify_change(
            client=llm,
            session=session,
            change_request_id=cr_row.id,
            today=now.date(),
            user_id=current_user,
        )
    except LLMUnavailable:
        ai_error = "The AI model is not available right now"
    except LLMOutputInvalid:
        ai_error = "The AI answer was not valid. Try again."
    except LLMInputTooLong:
        ai_error = "The text is too long"
    except LLMError:
        ai_error = "The AI model is not available right now"

    logger.info("Change request %s created for deal %s", cr_row.id, deal_id)
    return ChangeRequestOut.from_row(cr_row, ai_error=ai_error)


@router.get(
    "/{deal_id}/change-requests",
    response_model=list[ChangeRequestOut],
)
def list_change_requests(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> list[ChangeRequestOut]:
    """List change requests for a deal, newest first (members and admins)."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    role_in_deal(session, deal, current_user)

    stmt = (
        select(ChangeRequestRow)
        .where(ChangeRequestRow.deal_id == deal_id)
        .order_by(ChangeRequestRow.created_at.desc())
    )
    rows = session.execute(stmt).scalars().all()
    return [ChangeRequestOut.from_row(row) for row in rows]


@router.post(
    "/{deal_id}/change-requests/{cr_id}/decision",
    response_model=ChangeRequestOut,
)
def decide_on_change_request(
    deal_id: UUID,
    cr_id: UUID,
    body: DecisionIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
) -> ChangeRequestOut:
    """Decide on a pending change request by the counterparty."""
    cr = session.get(ChangeRequestRow, cr_id)
    if cr is None or cr.deal_id != deal_id:
        raise LookupError("Change request not found")

    decided = decide_change_request(
        session=session,
        change_request_id=cr_id,
        user_id=current_user,
        decision=body.decision,
        now=now,
    )
    logger.info("Change request %s decided: %s", cr_id, body.decision)
    return ChangeRequestOut.from_row(decided)
