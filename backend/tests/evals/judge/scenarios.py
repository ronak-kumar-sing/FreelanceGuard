"""Scenario builder for creating fake deals and lifecycle events from JSON specs."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import EventRow, MilestoneRow
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.submissions import create_submission


@dataclass(frozen=True)
class ScenarioResult:
    """Result of building a scenario deal with populated milestones and IDs."""

    deal_row: DealRow
    milestones: list[MilestoneRow]
    milestone_by_pos: dict[int, MilestoneRow]
    dispute_milestone_id: UUID | None
    breach_milestone_id: UUID | None
    now: datetime
    today: date
    focus: str | None
    client_id: UUID
    freelancer_id: UUID


def _parse_utc_datetime(dt_str: str) -> datetime:
    dt = datetime.fromisoformat(dt_str)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def build_scenario(session: Session, spec: dict[str, Any]) -> ScenarioResult:
    """Build a fake deal scenario inside db_session according to JSON spec."""
    seed_users(session)
    client_id = CLIENT_ID
    freelancer_id = FREELANCER_ID

    country = Country(spec.get("country", "IN"))
    currency = Currency(spec.get("currency", "INR"))
    terms_dict = spec.get("terms", {})
    terms = ContractTerms(**terms_dict)

    ms_specs = spec["milestones"]
    milestones = tuple(
        Milestone(
            title=m["title"],
            done_when=tuple(m["done_when"]),
            price=Money(m["price_amount"], currency),
            due_date=date.fromisoformat(m["due_date"]),
        )
        for m in ms_specs
    )
    deal = Deal(
        title=spec["title"],
        country=country,
        currency=currency,
        milestones=milestones,
        terms=terms,
    )

    created_at = _parse_utc_datetime(spec.get("created_at", "2026-11-20T09:00:00Z"))
    deal_row = create_deal(
        session, client_id, freelancer_id, deal, created_at, clarity_required=False
    )
    accept_version(session, deal_row.id, freelancer_id, 1, contract_hash(deal), created_at)

    total_amount = sum(m["price_amount"] for m in ms_specs)
    payment_provider = SimulatedPaymentProvider()
    top_up(session, deal_row.id, client_id, total_amount, payment_provider)

    setup_events = (
        session.execute(select(EventRow).where(EventRow.deal_id == deal_row.id)).scalars().all()
    )
    for ev in setup_events:
        ev.created_at = created_at
    session.flush()

    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position.asc())
    )
    milestone_rows = list(session.execute(m_stmt).scalars().all())
    milestone_by_pos = {m.position: m for m in milestone_rows}

    actions = spec.get("actions", [])
    for act in actions:
        action_name = act["action"]
        m_pos = act.get("milestone")
        target_m = milestone_by_pos[m_pos] if m_pos is not None else None
        act_time = _parse_utc_datetime(act["time"])

        existing_seq_stmt = select(EventRow.seq).where(EventRow.deal_id == deal_row.id)
        existing_seqs = set(session.execute(existing_seq_stmt).scalars().all())

        match action_name:
            case "fund":
                assert target_m is not None
                perform_action(session, deal_row.id, target_m.id, Action.FUND, client_id, act_time)
            case "submit":
                assert target_m is not None
                files_spec = act.get("files")
                links_spec = act.get("links")
                note_spec = act.get("note", "Milestone submission")
                if files_spec or links_spec:
                    prepared_files = []
                    if files_spec:
                        for f in files_spec:
                            fname = f["filename"]
                            content_str = f.get("content", f"Content for {fname}")
                            content_bytes = (
                                content_str.encode("utf-8")
                                if isinstance(content_str, str)
                                else content_str
                            )
                            prepared_files.append((fname, content_bytes))
                    create_submission(
                        session,
                        deal_row.id,
                        target_m.id,
                        user_id=freelancer_id,
                        note=note_spec,
                        links=links_spec,
                        files=prepared_files if prepared_files else None,
                        now=act_time,
                    )
                else:
                    perform_action(
                        session,
                        deal_row.id,
                        target_m.id,
                        Action.SUBMIT,
                        freelancer_id,
                        act_time,
                    )
            case "request_revision":
                assert target_m is not None
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.REQUEST_REVISION,
                    client_id,
                    act_time,
                )
            case "approve":
                assert target_m is not None
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.APPROVE,
                    client_id,
                    act_time,
                )
            case "open_dispute":
                assert target_m is not None
                actor = act.get("actor", "client")
                actor_id = freelancer_id if actor == "freelancer" else client_id
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.OPEN_DISPUTE,
                    actor_id,
                    act_time,
                )
            case "mark_ghosted":
                assert target_m is not None
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.MARK_GHOSTED,
                    None,
                    act_time,
                )
            case "resolve_pay":
                assert target_m is not None
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.RESOLVE_PAY,
                    ADMIN_ID,
                    act_time,
                )
            case "resolve_refund":
                assert target_m is not None
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.RESOLVE_REFUND,
                    ADMIN_ID,
                    act_time,
                )
            case "cancel_refund":
                assert target_m is not None
                perform_action(
                    session,
                    deal_row.id,
                    target_m.id,
                    Action.CANCEL_REFUND,
                    client_id,
                    act_time,
                )
            case "top_up":
                amt = act.get("amount", 100_000)
                top_up(session, deal_row.id, client_id, amt, payment_provider)
            case _:
                if target_m is not None and hasattr(Action, action_name.upper()):
                    enum_act = Action(action_name)
                    perform_action(
                        session,
                        deal_row.id,
                        target_m.id,
                        enum_act,
                        client_id,
                        act_time,
                    )

        new_events_stmt = select(EventRow).where(
            EventRow.deal_id == deal_row.id,
            EventRow.seq.not_in(existing_seqs),
        )
        for ev in session.execute(new_events_stmt).scalars().all():
            ev.created_at = act_time
        session.flush()

    now_dt = _parse_utc_datetime(spec.get("now", "2026-12-15T09:00:00Z"))
    today_val = date.fromisoformat(spec["today"]) if "today" in spec else now_dt.date()

    dispute_m_pos = spec.get("dispute_milestone")
    dispute_m_id = milestone_by_pos[dispute_m_pos].id if dispute_m_pos else None

    breach_m_pos = spec.get("breach_milestone")
    breach_m_id = milestone_by_pos[breach_m_pos].id if breach_m_pos else None

    session.expire_all()
    milestone_rows = list(session.execute(m_stmt).scalars().all())
    milestone_by_pos = {m.position: m for m in milestone_rows}

    return ScenarioResult(
        deal_row=deal_row,
        milestones=milestone_rows,
        milestone_by_pos=milestone_by_pos,
        dispute_milestone_id=dispute_m_id,
        breach_milestone_id=breach_m_id,
        now=now_dt,
        today=today_val,
        focus=spec.get("focus"),
        client_id=client_id,
        freelancer_id=freelancer_id,
    )
