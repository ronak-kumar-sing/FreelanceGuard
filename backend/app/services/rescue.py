"""Rescue service for finding a replacement freelancer for unfinished work."""

import logging
import secrets
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow, RescueRequestRow
from app.domain.ai_run import AiRunStatus
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.injection import (
    neutralise_tags,
    redact_flagged_lines,
    scan_injection,
)
from app.domain.profile import SKILLS
from app.domain.rescue import RescueStatus, RoleSkills
from app.services.ai_runs import record_ai_run
from app.services.breach import detect_abandonment
from app.services.contracts import AccessDenied, ContractError, role_in_deal
from app.services.events import append_event
from app.services.handover import pseudonymise, redact_contacts, role_labels

logger = logging.getLogger(__name__)

FEATURE: Final = "rescue_role"
PROMPT_VERSION: Final = "v1"

HELD_STATUSES: Final = frozenset(
    {
        MilestoneStatus.FUNDED,
        MilestoneStatus.REVISION,
        MilestoneStatus.SUBMITTED,
        MilestoneStatus.GHOSTED,
    }
)


def _to_datetime_and_date(
    val: date | datetime | None,
) -> tuple[datetime, date]:
    """Convert input date or datetime to UTC datetime and date."""
    if isinstance(val, datetime):
        dt = val.astimezone(UTC) if val.tzinfo is not None else val.replace(tzinfo=UTC)
        return dt, dt.date()
    if isinstance(val, date):
        dt = datetime(val.year, val.month, val.day, 0, 0, 0, tzinfo=UTC)
        return dt, val
    now = datetime.now(UTC)
    return now, now.date()


def can_start_rescue(
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    today: date | datetime | None = None,
    now: datetime | None = None,
) -> bool:
    """Check whether a rescue can be started for the deal, raising on failure."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    # 1. Who: caller is client
    if user_id != deal.client_id:
        raise AccessDenied("Only the client can start a rescue")

    # 2. Deal: locked
    if deal.status != DealStatus.LOCKED:
        raise ContractError("Deal is not locked")

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(session.execute(stmt).scalars().all())

    # 3. Trigger: at least one milestone is ghosted, or detect_abandonment returns facts
    ref_now, _ = _to_datetime_and_date(now if now is not None else today)
    has_ghosted = any(m.status == MilestoneStatus.GHOSTED for m in milestones)
    has_abandoned = False
    if not has_ghosted:
        for m in milestones:
            if detect_abandonment(session, deal_id, m.id, now=ref_now) is not None:
                has_abandoned = True
                break
    if not (has_ghosted or has_abandoned):
        raise ContractError("Rescue is only possible after clause 6 (abandonment) is triggered")

    # 4. Disputes come first: no milestone is disputed
    if any(m.status == MilestoneStatus.DISPUTED for m in milestones):
        raise ContractError("A dispute is open. The rescue waits until an admin decides.")

    # 5. One at a time: no draft or matched rescue
    active_rescue_stmt = select(RescueRequestRow).where(
        RescueRequestRow.deal_id == deal_id,
        RescueRequestRow.status.in_([RescueStatus.DRAFT, RescueStatus.MATCHED]),
    )
    existing = session.execute(active_rescue_stmt.limit(1)).scalars().first()
    if existing is not None:
        raise ContractError("A rescue is already in progress for this deal")

    return True


def build_role(
    session: Session,
    deal_id: UUID,
    *,
    today: date | datetime,
    skills: list[str] | None = None,
    skills_source: str = "none",
) -> dict[str, Any]:
    """Compute the role profile for unfinished work in a deal."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    labels = role_labels(session, deal)
    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(session.execute(stmt).scalars().all())

    unfinished = [
        m
        for m in milestones
        if m.status
        not in (MilestoneStatus.PAID, MilestoneStatus.REFUNDED, MilestoneStatus.TRANSFERRED)
    ]

    ref_now, today_date = _to_datetime_and_date(today)

    milestones_data: list[dict[str, Any]] = []
    budget_left = 0
    movable_count = 0

    for m in unfinished:
        is_movable = False
        if not m.has_submission:
            if m.status == MilestoneStatus.GHOSTED:
                is_movable = True
            elif m.status == MilestoneStatus.FUNDED:
                is_movable = detect_abandonment(session, deal_id, m.id, now=ref_now) is not None

        m_data: dict[str, Any] = {
            "position": m.position,
            "title": redact_contacts(pseudonymise(m.title, labels)),
            "done_when": [redact_contacts(pseudonymise(dw, labels)) for dw in m.done_when],
            "movable": is_movable,
        }
        if is_movable:
            budget_left += m.price_amount
            movable_count += 1
        else:
            m_data["blocked_reason"] = (
                "Work was submitted but not paid: it needs a dispute decision first"
                if m.has_submission
                else "Not abandoned"
            )
        milestones_data.append(m_data)

    currency = deal.currency.value if hasattr(deal.currency, "value") else str(deal.currency)

    latest_due = max((m.due_date for m in unfinished), default=today_date)
    days_remaining = (latest_due - today_date).days
    deadline_date = today_date + timedelta(days=max(7, days_remaining))

    return {
        "milestones": milestones_data,
        "budget_left": budget_left,
        "movable_count": movable_count,
        "currency": currency,
        "deadline": deadline_date.isoformat(),
        "skills": list(skills) if skills is not None else [],
        "skills_source": skills_source,
    }


def suggest_skills(
    client: LLMClient,
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    today: date | datetime,
    role: dict[str, Any] | None = None,
) -> tuple[list[str], str, UUID | None]:
    """Suggest 1-5 skills using AI, returning (skills, skills_source, ai_run_id)."""
    _, today_date = _to_datetime_and_date(today)
    if role is None:
        role = build_role(session, deal_id, today=today_date)

    boundary = secrets.token_hex(4)
    first_line = (
        f'The milestone texts are between the two untrusted_work tags with id="{boundary}".'
    )
    skill_list_text = "\n".join(sorted(SKILLS))
    skill_list_block = f"<skill_list>\n{skill_list_text}\n</skill_list>"

    work_lines: list[str] = []
    for m in role["milestones"]:
        work_lines.append(f"Milestone {m['position']}: {m['title']}")
        for dw in m["done_when"]:
            work_lines.append(f"- {dw}")
    raw_work = "\n".join(work_lines)

    flags = scan_injection(raw_work, source="untrusted_work")
    redacted_work = redact_flagged_lines(raw_work, flags)
    cleaned_work = neutralise_tags(redacted_work, ("untrusted_work", "skill_list"))
    untrusted_block = (
        f'<untrusted_work id="{boundary}">\n{cleaned_work}\n</untrusted_work id="{boundary}">'
    )

    user_prompt = f"{first_line}\n\n{skill_list_block}\n\n{untrusted_block}"
    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)

    start_time = time.perf_counter()
    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=RoleSkills,
            max_output_tokens=300,
            max_input_chars=60_000,
        )
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=result.provider,
            model=result.model,
            status=AiRunStatus.OK,
            attempts=result.attempts,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            thought_tokens=result.usage.thought_tokens,
            latency_ms=result.latency_ms,
            on=today_date,
            deal_id=deal_id,
            user_id=user_id,
        )
        return result.value.skills, "ai", ai_run.id
    except LLMOutputInvalid as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.INVALID_OUTPUT,
            attempts=err.attempts,
            input_tokens=err.usage.input_tokens,
            output_tokens=err.usage.output_tokens,
            thought_tokens=err.usage.thought_tokens,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return [], "none", ai_run.id
    except LLMUnavailable as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return [], "none", ai_run.id
    except LLMInputTooLong as err:
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.INPUT_TOO_LONG,
            attempts=0,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=0,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return [], "none", ai_run.id
    except LLMError as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return [], "none", ai_run.id


def start_rescue(
    client: LLMClient,
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    today: date | datetime,
) -> RescueRequestRow:
    """Initiate an AI rescue by validating preconditions, building role, and suggesting skills."""
    _, today_date = _to_datetime_and_date(today)
    can_start_rescue(session, deal_id, user_id=user_id, today=today_date)

    role = build_role(session, deal_id, today=today_date)
    skills, skills_source, ai_run_id = suggest_skills(
        client,
        session,
        deal_id,
        user_id=user_id,
        today=today_date,
        role=role,
    )
    role["skills"] = skills
    role["skills_source"] = skills_source

    rescue_row = RescueRequestRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        created_by_id=user_id,
        status=RescueStatus.DRAFT,
        role=role,
        candidates=None,
        ai_run_id=ai_run_id,
    )
    session.add(rescue_row)
    session.flush()

    append_event(
        session,
        deal_id=deal_id,
        event_type="rescue_started",
        payload={
            "rescue_id": str(rescue_row.id),
            "skills_source": skills_source,
            "budget_left": role["budget_left"],
        },
        actor_id=user_id,
    )

    logger.info(
        "Rescue %s created for deal %s by client %s (skills_source=%s)",
        rescue_row.id,
        deal_id,
        user_id,
        skills_source,
    )
    return rescue_row


def set_role_skills(
    session: Session,
    deal_id: UUID,
    rescue_id: UUID,
    *,
    user_id: UUID,
    skills: list[str],
) -> RescueRequestRow:
    """Allow the client to manually update the skills on a draft rescue role."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    if user_id != deal.client_id:
        raise AccessDenied("Only the client can update rescue skills")

    rescue = session.get(RescueRequestRow, rescue_id)
    if rescue is None or rescue.deal_id != deal_id:
        raise LookupError(f"Rescue request {rescue_id} not found")

    if rescue.status not in (RescueStatus.DRAFT, RescueStatus.MATCHED):
        raise ContractError("Rescue request must be in draft or matched status")

    validated = RoleSkills(skills=skills)

    rescue.status = RescueStatus.DRAFT
    rescue.candidates = None
    role = dict(rescue.role)
    role["skills"] = list(validated.skills)
    role["skills_source"] = "client"
    rescue.role = role
    rescue.updated_at = datetime.now(UTC)
    session.flush()

    append_event(
        session,
        deal_id=deal_id,
        event_type="rescue_role_updated",
        payload={
            "rescue_id": str(rescue.id),
            "skills": list(validated.skills),
        },
        actor_id=user_id,
    )

    logger.info("Rescue %s skills updated by client %s", rescue.id, user_id)
    return rescue


def get_latest_rescue(
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
) -> RescueRequestRow:
    """Return the latest rescue request for a deal (members only)."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    role_in_deal(session, deal, user_id)

    stmt = (
        select(RescueRequestRow)
        .where(RescueRequestRow.deal_id == deal_id)
        .order_by(RescueRequestRow.created_at.desc())
        .limit(1)
    )
    rescue = session.execute(stmt).scalar_one_or_none()
    if rescue is None:
        raise LookupError(f"No rescue request found for deal {deal_id}")
    return rescue
