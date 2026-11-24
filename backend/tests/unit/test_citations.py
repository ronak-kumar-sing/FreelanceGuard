"""Unit tests for citation extraction, citation checking, and event rendering."""

import uuid

from app.db.models import EventRow
from app.domain.money import Currency
from app.services.evidence import (
    CitedSentence,
    EventContext,
    check_citations,
    extract_refs,
    format_money,
    render_event,
)


def test_extract_refs_several_refs() -> None:
    """extract_refs finds multiple event, clause, and milestone refs in order."""
    text = "Based on [E12], confirmed in clause [C6], and verified by milestone [M1]."
    assert extract_refs(text) == ["E12", "C6", "M1"]


def test_extract_refs_none() -> None:
    """extract_refs returns an empty list when text contains no valid refs."""
    text = "There are no citations present in this claim sentence."
    assert extract_refs(text) == []


def test_extract_refs_ignores_lookalikes() -> None:
    """extract_refs ignores look-alike patterns like [E], [X1], [M], [C], [12], and [e1]."""
    text = "Lookalikes to ignore: [E], [X1], [M], [C], [12], [e1], [Z99], [M ], and []."
    assert extract_refs(text) == []


def test_extract_refs_ignores_zero_and_leading_zero() -> None:
    """extract_refs ignores refs starting with zero such as [E0] and [E01]."""
    text = "Invalid zero-index refs: [E0], [E01], [C0], [C02], [M0], [M007]."
    assert extract_refs(text) == []


def test_check_citations_kept() -> None:
    """A sentence is kept when all its references are present in valid_refs."""
    valid_refs = frozenset({"E1", "E2", "C1", "M1"})
    sentence = CitedSentence("Agreed milestone [M1] was locked [E2].", ("M1", "E2"))
    kept, dropped = check_citations([sentence], valid_refs)
    assert kept == [sentence]
    assert dropped == []


def test_check_citations_no_refs_dropped() -> None:
    """A sentence with no references is dropped."""
    valid_refs = frozenset({"E1", "C1", "M1"})
    sentence = CitedSentence("A sentence with no citations at all.", ())
    kept, dropped = check_citations([sentence], valid_refs)
    assert kept == []
    assert dropped == [sentence]


def test_check_citations_one_unknown_ref_drops_whole_sentence() -> None:
    """A sentence containing even one unknown ref is dropped without removing the bad ref."""
    valid_refs = frozenset({"E1", "C1"})
    sentence = CitedSentence("Partly valid [E1] but unknown [C99].", ("E1", "C99"))
    kept, dropped = check_citations([sentence], valid_refs)
    assert kept == []
    assert dropped == [sentence]


def test_check_citations_mixed_batch() -> None:
    """check_citations correctly separates kept and dropped sentences in a sequence."""
    valid_refs = frozenset({"E1", "E2", "C3", "M1"})
    s1 = CitedSentence("Fully valid [E1] and [C3].", ("E1", "C3"))
    s2 = CitedSentence("Missing citation.", ())
    s3 = CitedSentence("One good [E2], one bad [M99].", ("E2", "M99"))
    s4 = CitedSentence("Also valid [M1].", ("M1",))

    kept, dropped = check_citations([s1, s2, s3, s4], valid_refs)
    assert kept == [s1, s4]
    assert dropped == [s2, s3]


def test_format_money_inr() -> None:
    """format_money formats paise amounts in INR with rupee symbol and two decimals."""
    assert format_money(1_500_000, Currency.INR) == "₹15,000.00"
    assert format_money(500_000, Currency.INR) == "₹5,000.00"
    assert format_money(0, Currency.INR) == "₹0.00"
    assert format_money(50, Currency.INR) == "₹0.50"
    assert format_money(5, Currency.INR) == "₹0.05"


def test_format_money_jpy() -> None:
    """format_money formats yen amounts in JPY with yen symbol and no decimals."""
    assert format_money(80_000, Currency.JPY) == "¥80,000"
    assert format_money(1_200_000, Currency.JPY) == "¥1,200,000"
    assert format_money(0, Currency.JPY) == "¥0"


def test_render_event_change_requested_resolves_milestone_position() -> None:
    """change_requested with only milestone_id in payload renders position from context."""
    user_id = uuid.uuid4()
    milestone_id = uuid.uuid4()
    event = EventRow(
        event_type="change_requested",
        payload={"change_request_id": str(uuid.uuid4()), "milestone_id": str(milestone_id)},
        actor_id=user_id,
    )
    context = EventContext(
        users={user_id: "Asha Client"},
        milestone_positions={str(milestone_id): 2},
        currency=Currency.INR,
    )
    rendered = render_event(event, context)
    assert rendered == "Asha Client asked for a change on milestone 2."


def test_render_event_wallet_topped_up_inr() -> None:
    """wallet_topped_up renders formatted INR currency."""
    user_id = uuid.uuid4()
    event = EventRow(
        event_type="wallet_topped_up",
        payload={
            "amount": 1_500_000,
            "currency": "INR",
            "ledger_transaction_id": str(uuid.uuid4()),
        },
        actor_id=user_id,
    )
    context = EventContext(
        users={user_id: "Asha Client"},
        milestone_positions={},
        currency=Currency.INR,
    )
    rendered = render_event(event, context)
    assert rendered == "Asha Client added ₹15,000.00 to the client wallet."


def test_render_event_null_actor_renders_system() -> None:
    """Null actor_id renders 'System' as the acting entity."""
    event = EventRow(
        event_type="system_sweep",
        payload={},
        actor_id=None,
    )
    context = EventContext(
        users={},
        milestone_positions={},
        currency=Currency.INR,
    )
    rendered = render_event(event, context)
    assert rendered == "System recorded 'system_sweep'."


def test_render_event_unknown_non_null_actor_renders_unknown_user() -> None:
    """Non-null actor missing from context renders 'Unknown user' instead of 'System'."""
    unknown_id = uuid.uuid4()
    event = EventRow(
        event_type="deal_created",
        payload={"title": "Ramen Shop"},
        actor_id=unknown_id,
    )
    context = EventContext(
        users={},
        milestone_positions={},
        currency=Currency.INR,
    )
    rendered = render_event(event, context)
    assert rendered == "Unknown user created the deal 'Ramen Shop'."
