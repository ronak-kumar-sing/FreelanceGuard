"""Runner for executing and resuming deal assistant graph runs."""

import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.agent.deal_assistant import AgentContext, State, build_graph
from app.ai.llm_client import LLMClient
from app.db.models import AgentDraftRow, AssistantRunRow
from app.db.models import Deal as DealRow
from app.domain.agent_draft import DraftStatus
from app.domain.assistant import AssistantRunStatus
from app.domain.state_machine import Actor
from app.services.contracts import AccessDenied, ContractError, role_in_deal
from app.services.events import append_event

__all__ = ["build_graph", "start_run", "on_draft_decided"]


def start_run(
    app: Any,
    session: Session,
    llm: LLMClient,
    deal_id: UUID | str,
    *,
    user_id: UUID | str,
    now: datetime,
) -> AssistantRunRow:
    """Start a new deal assistant run for a deal and user."""
    if isinstance(deal_id, str):
        deal_id = UUID(deal_id)
    if isinstance(user_id, str):
        user_id = UUID(user_id)

    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal = session.execute(deal_stmt).scalar_one_or_none()
    if deal is None:
        raise LookupError("Deal not found")

    role = role_in_deal(session, deal, user_id)
    if role not in (Actor.CLIENT, Actor.FREELANCER):
        raise AccessDenied("Only client or freelancer can start an assistant run")

    waiting_stmt = select(AssistantRunRow).where(
        AssistantRunRow.deal_id == deal_id,
        AssistantRunRow.user_id == user_id,
        AssistantRunRow.status == AssistantRunStatus.WAITING,
    )
    existing_waiting = session.execute(waiting_stmt).scalar_one_or_none()
    if existing_waiting is not None:
        raise ContractError("You already have an assistant run waiting for your decision")

    run = AssistantRunRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        user_id=user_id,
        status=AssistantRunStatus.RUNNING,
        findings=[],
        draft_ids=[],
        outcome=None,
        ai_run_id=None,
        created_at=now,
        finished_at=None,
    )
    session.add(run)
    session.flush()

    input_data: State = {
        "run_id": str(run.id),
        "deal_id": str(deal_id),
        "user_id": str(user_id),
        "findings": [],
        "proposals": [],
        "texts": {},
        "text_source": "ai",
        "draft_ids": [],
        "ai_run_id": None,
        "decisions": {},
        "error_kind": None,
    }
    config = {"configurable": {"thread_id": str(run.id)}}
    context = AgentContext(session=session, llm=llm, now=now)

    result = app.invoke(input_data, config, context=context)

    if result and "__interrupt__" in result:
        run.status = AssistantRunStatus.WAITING
        session.flush()
    else:
        session.refresh(run)

    event_payload: dict[str, Any] = {
        "run_id": str(run.id),
        "findings": len(run.findings),
        "drafts": len(run.draft_ids),
    }
    if isinstance(run.outcome, dict) and "text_source" in run.outcome:
        event_payload["text_source"] = run.outcome["text_source"]

    append_event(
        session,
        deal_id,
        "assistant_run_started",
        event_payload,
        actor_id=user_id,
    )

    return run


def on_draft_decided(
    app: Any,
    session: Session,
    draft: AgentDraftRow,
    *,
    now: datetime,
) -> AssistantRunRow | None:
    """Resume a waiting assistant run if all its drafts have been decided."""
    runs_stmt = select(AssistantRunRow).where(
        AssistantRunRow.deal_id == draft.deal_id,
        AssistantRunRow.status == AssistantRunStatus.WAITING,
    )
    waiting_runs = list(session.execute(runs_stmt).scalars().all())

    matching_run: AssistantRunRow | None = None
    for r in waiting_runs:
        if str(draft.id) in [str(d) for d in (r.draft_ids or [])]:
            matching_run = r
            break

    if matching_run is None:
        return None

    draft_uuids = [UUID(str(d)) for d in matching_run.draft_ids]
    drafts_stmt = select(AgentDraftRow).where(AgentDraftRow.id.in_(draft_uuids))
    all_drafts = list(session.execute(drafts_stmt).scalars().all())

    if any(d.status == DraftStatus.PENDING for d in all_drafts):
        return matching_run

    resume_map = {str(d.id): d.status.value for d in all_drafts}
    config = {"configurable": {"thread_id": str(matching_run.id)}}
    context = AgentContext(session=session, llm=None, now=now)

    app.invoke(Command(resume=resume_map), config, context=context)
    session.refresh(matching_run)
    return matching_run
