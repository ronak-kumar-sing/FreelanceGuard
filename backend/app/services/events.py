"""Deal audit event chain service."""

from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal, EventRow
from app.domain.hashing import GENESIS_HASH, ChainEvent, compute_event_hash, verify_chain


def append_event(
    session: Session,
    deal_id: UUID,
    event_type: str,
    payload: Mapping[str, object],
    actor_id: UUID | None,
) -> EventRow:
    """Lock the deal, compute the next event in the hash chain, and append it."""
    stmt = select(Deal).where(Deal.id == deal_id).with_for_update()
    deal = session.execute(stmt).scalar_one_or_none()
    if deal is None:
        raise LookupError("Deal not found")

    last_event_stmt = (
        select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.desc()).limit(1)
    )
    last_event = session.execute(last_event_stmt).scalar_one_or_none()

    if last_event is not None:
        seq = last_event.seq + 1
        prev_hash = last_event.hash
    else:
        seq = 1
        prev_hash = GENESIS_HASH

    payload_dict = dict(payload)
    event_hash = compute_event_hash(prev_hash, seq, event_type, payload_dict)

    event_row = EventRow(
        deal_id=deal_id,
        seq=seq,
        event_type=event_type,
        payload=payload_dict,
        actor_id=actor_id,
        prev_hash=prev_hash,
        hash=event_hash,
    )
    session.add(event_row)
    session.flush()
    return event_row


def load_chain(session: Session, deal_id: UUID) -> list[ChainEvent]:
    """Load all events of a deal ordered by sequence number as ChainEvents."""
    stmt = select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.asc())
    rows = session.execute(stmt).scalars().all()
    return [
        ChainEvent(
            seq=row.seq,
            event_type=row.event_type,
            payload=row.payload,
            prev_hash=row.prev_hash,
            hash=row.hash,
        )
        for row in rows
    ]


def verify_deal_chain(session: Session, deal_id: UUID) -> None:
    """Verify cryptographic integrity of the deal event chain."""
    verify_chain(load_chain(session, deal_id))
