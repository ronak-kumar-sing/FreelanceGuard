"""Unit tests for milestone transfer rules and transfer ledger operations."""

from uuid import UUID

import pytest

from app.domain.deal import MilestoneStatus
from app.domain.ledger import (
    AccountKind,
    AccountRef,
    LedgerError,
    TransactionKind,
    fund,
    replay,
    top_up,
    transfer,
)
from app.domain.money import Currency, Money
from app.domain.state_machine import (
    Action,
    Actor,
    MilestoneContext,
    TransitionError,
    allowed_actions,
    next_status,
)


def _ctx(status: MilestoneStatus, **overrides: object) -> MilestoneContext:
    base = {
        "status": status,
        "contract_locked": True,
        "revisions_used": 0,
        "revisions_allowed": 3,
        "has_submission": False,
    }
    base.update(overrides)
    return MilestoneContext(**base)


def test_transfer_out_from_ghosted_without_submission() -> None:
    """TRANSFER_OUT from ghosted with no submission transitions to transferred."""
    context = _ctx(MilestoneStatus.GHOSTED, has_submission=False)
    assert next_status(context, Action.TRANSFER_OUT, Actor.SYSTEM) == MilestoneStatus.TRANSFERRED


def test_transfer_out_with_submission_raises_transition_error() -> None:
    """TRANSFER_OUT with a submission raises TransitionError with specific message."""
    context = _ctx(MilestoneStatus.GHOSTED, has_submission=True)
    with pytest.raises(
        TransitionError,
        match=(
            "Work was submitted for this milestone: it needs a dispute decision before it can move"
        ),
    ):
        next_status(context, Action.TRANSFER_OUT, Actor.SYSTEM)


def test_transfer_out_from_any_other_status_raises_error() -> None:
    """TRANSFER_OUT from any status other than ghosted raises TransitionError."""
    other_statuses = [s for s in MilestoneStatus if s != MilestoneStatus.GHOSTED]
    for status in other_statuses:
        context = _ctx(status, has_submission=False)
        with pytest.raises(TransitionError):
            next_status(context, Action.TRANSFER_OUT, Actor.SYSTEM)


def test_transfer_out_by_non_system_actor_raises_error() -> None:
    """TRANSFER_OUT initiated by client, freelancer, or admin raises TransitionError."""
    context = _ctx(MilestoneStatus.GHOSTED, has_submission=False)
    for actor in (Actor.CLIENT, Actor.FREELANCER, Actor.ADMIN):
        with pytest.raises(TransitionError, match=f"A {actor} cannot transfer_out"):
            next_status(context, Action.TRANSFER_OUT, actor)


def test_fund_by_transfer_draft_to_funded_only_for_system() -> None:
    """FUND_BY_TRANSFER transitions draft to funded only when initiated by system."""
    draft_ctx = _ctx(MilestoneStatus.DRAFT)
    assert next_status(draft_ctx, Action.FUND_BY_TRANSFER, Actor.SYSTEM) == MilestoneStatus.FUNDED

    for actor in (Actor.CLIENT, Actor.FREELANCER, Actor.ADMIN):
        with pytest.raises(TransitionError, match=f"A {actor} cannot fund_by_transfer"):
            next_status(draft_ctx, Action.FUND_BY_TRANSFER, actor)

    for status in [s for s in MilestoneStatus if s != MilestoneStatus.DRAFT]:
        context = _ctx(status)
        with pytest.raises(TransitionError):
            next_status(context, Action.FUND_BY_TRANSFER, Actor.SYSTEM)


def test_transferred_status_has_no_allowed_actions_for_anyone() -> None:
    """Transferred status is final and allows no actions for any actor."""
    context = _ctx(MilestoneStatus.TRANSFERRED)
    for actor in Actor:
        assert allowed_actions(context, actor) == []
        for action in Action:
            with pytest.raises(
                TransitionError, match="Milestone is transferred: no more changes allowed"
            ):
                next_status(context, action, actor)


def test_transfer_transaction_builder_rules() -> None:
    """transfer() adds up to zero, touches no wallet, and rejects 0 and same milestone."""
    m1 = UUID(int=1)
    m2 = UUID(int=2)
    money = Money(50_000, Currency.JPY)

    tx = transfer(m1, m2, money)
    assert tx.kind == TransactionKind.TRANSFER
    assert len(tx.postings) == 2
    assert sum(p.amount for p in tx.postings) == 0
    assert tx.postings[0].amount == -50_000
    assert tx.postings[1].amount == 50_000

    # Never touches a wallet
    for posting in tx.postings:
        assert posting.account.kind == AccountKind.ESCROW

    # Rejects zero amount
    with pytest.raises(LedgerError, match="Amount must be more than zero"):
        transfer(m1, m2, Money(0, Currency.JPY))

    # Rejects from == to
    with pytest.raises(LedgerError, match="Cannot transfer between the same milestone"):
        transfer(m1, m1, money)


def test_replay_fund_then_transfer_balances() -> None:
    """Replay of fund then transfer leaves old escrow at 0 and new escrow with full price."""
    client_id = UUID(int=10)
    m1 = UUID(int=1)
    m2 = UUID(int=2)
    amount = 50_000
    money = Money(amount, Currency.JPY)

    tx_top_up = top_up(client_id, money)
    tx_fund = fund(client_id, m1, money)
    tx_transfer = transfer(m1, m2, money)

    balances = replay([tx_top_up, tx_fund, tx_transfer])

    old_escrow = AccountRef(kind=AccountKind.ESCROW, milestone_id=m1)
    new_escrow = AccountRef(kind=AccountKind.ESCROW, milestone_id=m2)
    client_wallet = AccountRef(kind=AccountKind.CLIENT_WALLET, owner_id=client_id)

    assert balances[old_escrow] == 0
    assert balances[new_escrow] == amount
    assert balances[client_wallet] == 0
