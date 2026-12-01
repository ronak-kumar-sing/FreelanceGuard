"""Unit tests for FreelanceGuard canonical hashing and event chain verification."""

import dataclasses
from datetime import date

import pytest

from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.hashing import (
    GENESIS_HASH,
    ChainError,
    ChainEvent,
    HashingError,
    append_event,
    canonical_json,
    sha256_hex,
    verify_chain,
)
from app.domain.money import Currency, Money


def make_fake_deal(
    *,
    price: Money | None = None,
    status: MilestoneStatus = MilestoneStatus.DRAFT,
) -> Deal:
    """Create a fake deal for contract hash testing."""
    milestone = Milestone(
        title="Logo design",
        done_when=("3 logo options as PNG",),
        price=price if price is not None else Money(1_500_000, Currency.INR),
        due_date=date(2026, 12, 15),
        status=status,
    )
    return Deal(
        title="Brand kit for a cafe",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(milestone,),
    )


def test_canonical_json_sorts_keys() -> None:
    """Canonical JSON sorts dictionary keys alphabetically."""
    assert canonical_json({"b": 1, "a": 2}) == b'{"a":2,"b":1}'


def test_canonical_json_keeps_unicode() -> None:
    """Canonical JSON keeps unescaped UTF-8 unicode characters."""
    assert canonical_json({"name": "₹ and 円"}) == '{"name":"₹ and 円"}'.encode()


def test_canonical_json_rejects_float() -> None:
    """Canonical JSON raises HashingError when serializing float values."""
    with pytest.raises(HashingError, match="Floats are not allowed in hashed data"):
        canonical_json({"price": 1.5})


def test_canonical_json_rejects_non_str_key() -> None:
    """Canonical JSON raises HashingError for non-string dictionary keys."""
    with pytest.raises(HashingError, match="Dict keys must be strings"):
        canonical_json({1: "value"})


def test_canonical_json_rejects_unknown_type() -> None:
    """Canonical JSON raises HashingError for unsupported types such as set."""
    with pytest.raises(HashingError, match="Cannot hash a set"):
        canonical_json({1, 2})


def test_sha256_hex_known_value() -> None:
    """SHA-256 hex of empty bytes matches the standard known digest."""
    assert sha256_hex(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_contract_hash_is_stable() -> None:
    """Two equal deals produce the exact same contract hash."""
    deal1 = make_fake_deal()
    deal2 = make_fake_deal()
    assert contract_hash(deal1) == contract_hash(deal2)


def test_contract_hash_changes_with_price() -> None:
    """Changing milestone price produces a different contract hash."""
    deal1 = make_fake_deal()
    deal2 = make_fake_deal(price=Money(1_500_001, Currency.INR))
    assert contract_hash(deal1) != contract_hash(deal2)


def test_contract_hash_ignores_status() -> None:
    """Changing milestone status does not change the contract hash."""
    deal_draft = make_fake_deal(status=MilestoneStatus.DRAFT)
    deal_funded = make_fake_deal(status=MilestoneStatus.FUNDED)
    assert contract_hash(deal_draft) == contract_hash(deal_funded)


def test_first_event_uses_genesis() -> None:
    """The first event in a chain has seq 1 and prev_hash set to GENESIS_HASH."""
    event = append_event([], "deal_created", {"deal_id": "test-123"})
    assert event.seq == 1
    assert event.prev_hash == GENESIS_HASH


def test_chain_of_three_verifies() -> None:
    """A valid chain of three events verifies without errors."""
    events: list[ChainEvent] = []
    events.append(append_event(events, "deal_created", {"title": "Brand kit for a cafe"}))
    events.append(append_event(events, "contract_accepted", {"by": "client"}))
    events.append(append_event(events, "contract_accepted", {"by": "freelancer"}))
    verify_chain(events)


def test_edited_payload_breaks_chain() -> None:
    """Tampering with an event payload causes verify_chain to raise ChainError."""
    events: list[ChainEvent] = []
    events.append(append_event(events, "deal_created", {"title": "Brand kit for a cafe"}))
    events.append(append_event(events, "contract_accepted", {"by": "client"}))
    events.append(append_event(events, "contract_accepted", {"by": "freelancer"}))

    tampered_event = dataclasses.replace(events[1], payload={"by": "attacker"})
    corrupted_chain = [events[0], tampered_event, events[2]]

    with pytest.raises(ChainError, match="Event 2: hash does not match"):
        verify_chain(corrupted_chain)


def test_deleted_event_breaks_chain() -> None:
    """Deleting an event causes verify_chain to fail at the missing sequence position."""
    events: list[ChainEvent] = []
    events.append(append_event(events, "deal_created", {"title": "Brand kit for a cafe"}))
    events.append(append_event(events, "contract_accepted", {"by": "client"}))
    events.append(append_event(events, "contract_accepted", {"by": "freelancer"}))

    corrupted_chain = [events[0], events[2]]

    with pytest.raises(ChainError, match=r"Event 2: expected seq 2, found 3"):
        verify_chain(corrupted_chain)


def test_reordered_events_break_chain() -> None:
    """Reordering events in a chain causes verify_chain to raise ChainError."""
    events: list[ChainEvent] = []
    events.append(append_event(events, "deal_created", {"title": "Brand kit for a cafe"}))
    events.append(append_event(events, "contract_accepted", {"by": "client"}))
    events.append(append_event(events, "contract_accepted", {"by": "freelancer"}))

    reordered_chain = [events[1], events[0], events[2]]

    with pytest.raises(ChainError):
        verify_chain(reordered_chain)


def test_empty_chain_is_valid() -> None:
    """An empty chain passes verification without errors."""
    verify_chain([])
