"""Agent draft API endpoints for FreelanceGuard."""

import logging
from uuid import UUID

from fastapi import APIRouter

from app.ai.agent.runner import on_draft_decided
from app.api.deps import AgentApp, CurrentUserId, DbSession, Now
from app.domain.agent_draft import DraftStatus
from app.schemas.api import AgentDraftOut, DraftApproveIn, DraftRejectIn
from app.services.agent_drafts import approve_draft, list_drafts, reject_draft

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["drafts"])


@router.get(
    "/{deal_id}/drafts",
    response_model=list[AgentDraftOut],
)
def get_agent_drafts(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
    status: DraftStatus | None = None,
) -> list[AgentDraftOut]:
    """List agent drafts for a deal visible to current user, newest first."""
    drafts = list_drafts(
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        status=status,
    )
    return [AgentDraftOut.from_row(d) for d in drafts]


@router.post(
    "/{deal_id}/drafts/{draft_id}/approve",
    response_model=AgentDraftOut,
)
def approve_agent_draft(
    deal_id: UUID,
    draft_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    agent_app: AgentApp,
    body: DraftApproveIn | None = None,
) -> AgentDraftOut:
    """Approve a pending agent draft as the target user."""
    edited_text = body.edited_text if body is not None else None
    draft = approve_draft(
        session=session,
        deal_id=deal_id,
        draft_id=draft_id,
        user_id=current_user,
        edited_text=edited_text,
        now=now,
    )
    logger.info("Draft %s approved for deal %s", draft_id, deal_id)
    try:
        with session.begin_nested():
            on_draft_decided(agent_app, session, draft, now=now)
    except Exception:
        logger.exception("Failed to resume assistant run for draft %s deal %s", draft_id, deal_id)
    return AgentDraftOut.from_row(draft)


@router.post(
    "/{deal_id}/drafts/{draft_id}/reject",
    response_model=AgentDraftOut,
)
def reject_agent_draft(
    deal_id: UUID,
    draft_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    agent_app: AgentApp,
    body: DraftRejectIn | None = None,
) -> AgentDraftOut:
    """Reject a pending agent draft as the target user."""
    note = body.note if body is not None else None
    draft = reject_draft(
        session=session,
        deal_id=deal_id,
        draft_id=draft_id,
        user_id=current_user,
        note=note,
        now=now,
    )
    logger.info("Draft %s rejected for deal %s", draft_id, deal_id)
    try:
        with session.begin_nested():
            on_draft_decided(agent_app, session, draft, now=now)
    except Exception:
        logger.exception("Failed to resume assistant run for draft %s deal %s", draft_id, deal_id)
    return AgentDraftOut.from_row(draft)
