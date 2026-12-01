"""API endpoints for Deal assistant execution runs."""

import logging
from uuid import UUID

from fastapi import APIRouter, status
from sqlalchemy import select

from app.ai.agent.runner import start_run
from app.api.deps import LLM, AgentApp, AiAllowed, CurrentUserId, DbSession, Now
from app.db.models import AssistantRunRow
from app.db.models import Deal as DealRow
from app.schemas.api import AssistantRunOut
from app.services.contracts import role_in_deal

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["assistant"])


@router.post(
    "/{deal_id}/assistant/runs",
    response_model=AssistantRunOut,
    status_code=status.HTTP_201_CREATED,
)
def create_assistant_run(
    deal_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
    agent_app: AgentApp,
) -> AssistantRunOut:
    """Start a deal assistant run (returns 201 also when failed or nothing_to_do)."""
    run = start_run(
        app=agent_app,
        session=session,
        llm=llm,
        deal_id=deal_id,
        user_id=current_user,
        now=now,
    )
    return AssistantRunOut.from_row(run)


@router.get(
    "/{deal_id}/assistant/runs",
    response_model=list[AssistantRunOut],
)
def list_assistant_runs(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> list[AssistantRunOut]:
    """List caller's assistant runs for a deal, newest first."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    role_in_deal(session, deal, current_user)

    stmt = (
        select(AssistantRunRow)
        .where(
            AssistantRunRow.deal_id == deal_id,
            AssistantRunRow.user_id == current_user,
        )
        .order_by(AssistantRunRow.created_at.desc())
    )
    runs = list(session.execute(stmt).scalars().all())
    return [AssistantRunOut.from_row(r) for r in runs]
