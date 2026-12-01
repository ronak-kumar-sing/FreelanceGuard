"""Evidence collection, citation verification, and plain text rendering for FreelanceGuard."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import DealVersion, EventRow, MilestoneRow, User
from app.domain.contract import deal_from_content
from app.domain.hashing import GENESIS_HASH
from app.domain.money import Currency
from app.services.events import verify_deal_chain

_REF_PATTERN = re.compile(r"\[([ECM][1-9]\d*)\]")


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """An atomic piece of verified evidence from events, clauses, or milestones."""

    ref: str
    kind: Literal["event", "clause", "milestone"]
    occurred_at: datetime | None
    text: str


@dataclass(frozen=True, slots=True)
class EvidenceSet:
    """Complete cryptographic evidence set and reference index for a deal."""

    deal_id: UUID
    items: tuple[EvidenceItem, ...]
    chain_head_hash: str
    refs: frozenset[str]


@dataclass(frozen=True)
class CitedSentence:
    """A claim sentence paired with evidence citations extracted from text."""

    text: str
    refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EventContext:
    """Context for rendering events into plain English sentences."""

    users: Mapping[UUID, str]
    milestone_positions: Mapping[str, int]
    currency: Currency


def extract_refs(text: str) -> list[str]:
    """Find and return all [E12], [C6], [M1] style references in text."""
    return _REF_PATTERN.findall(text)


def check_citations(
    sentences: Sequence[CitedSentence],
    valid_refs: frozenset[str],
) -> tuple[list[CitedSentence], list[CitedSentence]]:
    """Filter sentences by verifying all cited references against valid_refs.

    Returns (kept, dropped). A sentence is kept only if it has at least one ref
    and all its refs are in valid_refs; invalid refs cause the whole sentence to be dropped.
    """
    kept: list[CitedSentence] = []
    dropped: list[CitedSentence] = []
    for sentence in sentences:
        if sentence.refs and all(ref in valid_refs for ref in sentence.refs):
            kept.append(sentence)
        else:
            dropped.append(sentence)
    return kept, dropped


def format_money(amount: int, currency: Currency) -> str:
    """Format monetary amount in minor units to standard display string."""
    match currency:
        case Currency.INR:
            rupees = amount // 100
            paise = amount % 100
            return f"₹{rupees:,}.{paise:02d}"
        case Currency.JPY:
            return f"¥{amount:,}"


def _milestone_phrase(payload: dict[str, object], context: EventContext) -> str:
    """Return 'milestone <position>' or 'an unknown milestone'."""
    if "position" in payload and payload["position"] is not None:
        return f"milestone {payload['position']}"
    if "milestone_id" in payload:
        m_id_str = str(payload["milestone_id"])
        if m_id_str in context.milestone_positions:
            return f"milestone {context.milestone_positions[m_id_str]}"
    return "an unknown milestone"


def render_event(event: EventRow, context: EventContext) -> str:
    """Render a plain English sentence for an event using only payload fields and actor name."""
    payload = event.payload
    event_type = event.event_type

    if event.actor_id is None:
        actor = "System"
    else:
        actor = context.users.get(event.actor_id, "Unknown user")

    match event_type:
        case "deal_created":
            title = payload.get("title", "")
            return f"{actor} created the deal '{title}'."
        case "version_proposed":
            number = payload.get("number", "")
            return f"{actor} proposed contract version {number}."
        case "version_accepted":
            number = payload.get("number", "")
            return f"{actor} accepted contract version {number}."
        case "contract_locked":
            number = payload.get("number", "")
            return f"The contract was locked at version {number}."
        case "wallet_topped_up":
            amount = int(payload.get("amount", 0))  # type: ignore[arg-type]
            currency = (
                Currency(str(payload["currency"])) if "currency" in payload else context.currency
            )
            formatted = format_money(amount, currency)
            return f"{actor} added {formatted} to the client wallet."
        case _ if event_type.startswith("milestone_"):
            action = event_type.removeprefix("milestone_")
            milestone_target = _milestone_phrase(payload, context)
            from_status = payload.get("from_status", "")
            to_status = payload.get("to_status", "")
            base = f"{actor} did '{action}' on {milestone_target}: {from_status} → {to_status}."
            if "ledger_transaction_id" in payload and payload["ledger_transaction_id"]:
                return f"{base} Money moved."
            return base
        case "change_requested":
            milestone_target = _milestone_phrase(payload, context)
            return f"{actor} asked for a change on {milestone_target}."
        case "change_labelled":
            short_id = str(payload.get("change_request_id", ""))[:8]
            label = payload.get("label", "")
            confidence = payload.get("confidence", "")
            return (
                f"The AI labelled change request {short_id} as {label} "
                f"(confidence {confidence}). This is advice only."
            )
        case "change_decided":
            short_id = str(payload.get("change_request_id", ""))[:8]
            decision = payload.get("decision", "")
            return f"{actor} decided change request {short_id}: {decision}."
        case "deal_completed":
            return "The deal was completed."
        case _:
            return f"{actor} recorded '{event_type}'."


def build_evidence(session: Session, deal_id: UUID | str) -> EvidenceSet:
    """Build cryptographic evidence set for a deal.

    1. verify_deal_chain(session, deal_id) first; a ChainError propagates.
    2. One E<seq> item per event, ordered by seq, text from render_event(event, context).
    3. If the deal is locked: one C<n> item per clause of the locked version,
       and one M<position> item per milestone row.
    """
    if isinstance(deal_id, str):
        deal_id = UUID(deal_id)

    verify_deal_chain(session, deal_id)

    deal_row = session.get(DealRow, deal_id)
    if deal_row is None:
        raise LookupError(f"Deal {deal_id} not found")

    event_stmt = select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.asc())
    events = list(session.execute(event_stmt).scalars().all())

    actor_ids = {ev.actor_id for ev in events if ev.actor_id is not None}
    user_map: dict[UUID, str] = {}
    if actor_ids:
        user_stmt = select(User).where(User.id.in_(actor_ids))
        users = session.execute(user_stmt).scalars().all()
        user_map = {u.id: u.display_name for u in users}

    milestone_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(session.execute(milestone_stmt).scalars().all())
    milestone_positions = {str(m.id): m.position for m in milestones}

    context = EventContext(
        users=user_map,
        milestone_positions=milestone_positions,
        currency=deal_row.currency,
    )

    items: list[EvidenceItem] = []

    for ev in events:
        items.append(
            EvidenceItem(
                ref=f"E{ev.seq}",
                kind="event",
                occurred_at=ev.created_at,
                text=render_event(ev, context),
            )
        )

    if deal_row.locked_version_id is not None:
        locked_version = session.get(DealVersion, deal_row.locked_version_id)
        if locked_version is not None:
            contract_deal = deal_from_content(locked_version.content)
            for clause in contract_deal.clauses():
                items.append(
                    EvidenceItem(
                        ref=f"C{clause.number}",
                        kind="clause",
                        occurred_at=None,
                        text=f"Clause {clause.number} {clause.title}: {clause.text}",
                    )
                )

        for m in milestones:
            formatted_price = format_money(m.price_amount, deal_row.currency)
            status_val = m.status.value if hasattr(m.status, "value") else str(m.status)
            items.append(
                EvidenceItem(
                    ref=f"M{m.position}",
                    kind="milestone",
                    occurred_at=None,
                    text=(
                        f"Milestone {m.position} '{m.title}': {formatted_price}, "
                        f"due {m.due_date}, status {status_val}, {m.revisions_used} revisions used."
                    ),
                )
            )

    chain_head_hash = events[-1].hash if events else GENESIS_HASH
    item_tuple = tuple(items)
    refs = frozenset(item.ref for item in item_tuple)

    return EvidenceSet(
        deal_id=deal_id,
        items=item_tuple,
        chain_head_hash=chain_head_hash,
        refs=refs,
    )
