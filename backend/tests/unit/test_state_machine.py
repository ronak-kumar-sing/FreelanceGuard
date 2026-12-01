"""Unit tests for FreelanceGuard milestone state machine."""

import dataclasses

import pytest

from app.domain.deal import MilestoneStatus
from app.domain.state_machine import (
    TRANSITIONS,
    Action,
    Actor,
    MilestoneContext,
    TransitionError,
    allowed_actions,
    next_status,
)


def ctx(status: MilestoneStatus, **changes: object) -> MilestoneContext:
    """Build a MilestoneContext with default values and optional overrides."""
    base = MilestoneContext(
        status=status,
        contract_locked=True,
        revisions_used=0,
        revisions_allowed=3,
        has_submission=False,
    )
    if not changes:
        return base
    return dataclasses.replace(base, **changes)


def test_happy_path_fund_submit_approve() -> None:
    """Test happy path progression from draft to funded, submitted, and paid."""
    draft = ctx(MilestoneStatus.DRAFT)
    funded = next_status(draft, Action.FUND, Actor.CLIENT)
    assert funded == MilestoneStatus.FUNDED

    submitted = next_status(ctx(funded), Action.SUBMIT, Actor.FREELANCER)
    assert submitted == MilestoneStatus.SUBMITTED

    paid = next_status(ctx(submitted), Action.APPROVE, Actor.CLIENT)
    assert paid == MilestoneStatus.PAID


def test_revision_loop() -> None:
    """Test the revision loop transitioning from submitted to revision and back."""
    submitted = ctx(MilestoneStatus.SUBMITTED)
    revision = next_status(submitted, Action.REQUEST_REVISION, Actor.CLIENT)
    assert revision == MilestoneStatus.REVISION

    resubmitted = next_status(ctx(revision, revisions_used=1), Action.SUBMIT, Actor.FREELANCER)
    assert resubmitted == MilestoneStatus.SUBMITTED


def test_fund_needs_locked_contract() -> None:
    """Test that funding fails if the contract is not locked."""
    unlocked = ctx(MilestoneStatus.DRAFT, contract_locked=False)
    with pytest.raises(TransitionError, match="Cannot fund before both sides lock the contract"):
        next_status(unlocked, Action.FUND, Actor.CLIENT)


def test_freelancer_cannot_approve() -> None:
    """Test that a freelancer cannot approve a submitted milestone."""
    submitted = ctx(MilestoneStatus.SUBMITTED)
    with pytest.raises(TransitionError, match="A freelancer cannot approve"):
        next_status(submitted, Action.APPROVE, Actor.FREELANCER)


def test_client_cannot_submit() -> None:
    """Test that a client cannot submit work for a milestone."""
    funded = ctx(MilestoneStatus.FUNDED)
    with pytest.raises(TransitionError, match="A client cannot submit"):
        next_status(funded, Action.SUBMIT, Actor.CLIENT)


def test_revision_limit() -> None:
    """Test that revision requests fail when the revision limit has been reached."""
    submitted = ctx(MilestoneStatus.SUBMITTED, revisions_used=3, revisions_allowed=3)
    with pytest.raises(TransitionError, match="new work"):
        next_status(submitted, Action.REQUEST_REVISION, Actor.CLIENT)


def test_paid_is_final() -> None:
    """Test that a paid milestone cannot transition to any other status."""
    paid = ctx(MilestoneStatus.PAID)
    with pytest.raises(TransitionError, match="Milestone is paid: no more changes allowed"):
        next_status(paid, Action.OPEN_DISPUTE, Actor.CLIENT)


def test_refunded_is_final() -> None:
    """Test that a refunded milestone cannot transition to any other status."""
    refunded = ctx(MilestoneStatus.REFUNDED)
    with pytest.raises(TransitionError, match="Milestone is refunded: no more changes allowed"):
        next_status(refunded, Action.OPEN_DISPUTE, Actor.CLIENT)


def test_auto_release_only_by_system() -> None:
    """Test that auto-release is only permitted for the system actor."""
    submitted = ctx(MilestoneStatus.SUBMITTED)
    assert next_status(submitted, Action.AUTO_RELEASE, Actor.SYSTEM) == MilestoneStatus.PAID

    with pytest.raises(TransitionError, match="A client cannot auto_release"):
        next_status(submitted, Action.AUTO_RELEASE, Actor.CLIENT)

    with pytest.raises(TransitionError, match="A freelancer cannot auto_release"):
        next_status(submitted, Action.AUTO_RELEASE, Actor.FREELANCER)


def test_dispute_from_funded_by_freelancer() -> None:
    """Test that a freelancer can open a dispute from funded status."""
    funded = ctx(MilestoneStatus.FUNDED)
    assert next_status(funded, Action.OPEN_DISPUTE, Actor.FREELANCER) == MilestoneStatus.DISPUTED


def test_admin_resolves_dispute_pay() -> None:
    """Test that an admin can resolve a dispute in favor of payout."""
    disputed = ctx(MilestoneStatus.DISPUTED)
    assert next_status(disputed, Action.RESOLVE_PAY, Actor.ADMIN) == MilestoneStatus.PAID


def test_admin_resolves_dispute_refund() -> None:
    """Test that an admin can resolve a dispute in favor of refund."""
    disputed = ctx(MilestoneStatus.DISPUTED)
    assert next_status(disputed, Action.RESOLVE_REFUND, Actor.ADMIN) == MilestoneStatus.REFUNDED


def test_ghosted_extend_returns_to_funded() -> None:
    """Test that extending a ghosted milestone returns it to funded status."""
    ghosted = ctx(MilestoneStatus.GHOSTED)
    assert next_status(ghosted, Action.EXTEND, Actor.CLIENT) == MilestoneStatus.FUNDED


def test_cancel_refund_without_submission() -> None:
    """Test cancelling and refunding a ghosted milestone without submission."""
    ghosted = ctx(MilestoneStatus.GHOSTED, has_submission=False)
    assert next_status(ghosted, Action.CANCEL_REFUND, Actor.CLIENT) == MilestoneStatus.REFUNDED


def test_cancel_refund_blocked_after_submission() -> None:
    """Test that cancel and refund is blocked if work has been submitted."""
    ghosted = ctx(MilestoneStatus.GHOSTED, has_submission=True)
    with pytest.raises(TransitionError, match="open a dispute"):
        next_status(ghosted, Action.CANCEL_REFUND, Actor.CLIENT)


def test_ghosted_can_open_dispute() -> None:
    """Test that a dispute can be opened for a ghosted milestone."""
    ghosted = ctx(MilestoneStatus.GHOSTED)
    assert next_status(ghosted, Action.OPEN_DISPUTE, Actor.CLIENT) == MilestoneStatus.DISPUTED
    assert next_status(ghosted, Action.OPEN_DISPUTE, Actor.FREELANCER) == MilestoneStatus.DISPUTED


def test_cannot_submit_from_draft() -> None:
    """Test that submitting work directly from draft status is rejected."""
    draft = ctx(MilestoneStatus.DRAFT)
    with pytest.raises(TransitionError, match="Cannot submit a milestone that is draft"):
        next_status(draft, Action.SUBMIT, Actor.FREELANCER)


def test_allowed_actions_for_client_on_submitted() -> None:
    """Test allowed actions for client on a submitted milestone."""
    submitted = ctx(MilestoneStatus.SUBMITTED)
    assert allowed_actions(submitted, Actor.CLIENT) == [
        Action.REQUEST_REVISION,
        Action.APPROVE,
        Action.OPEN_DISPUTE,
    ]


def test_every_status_appears_in_table() -> None:
    """Test that every MilestoneStatus appears as a from_state or to_state in TRANSITIONS."""
    states_in_table: set[MilestoneStatus] = set()
    for transition in TRANSITIONS.values():
        states_in_table.update(transition.from_states)
        states_in_table.add(transition.to_state)
    assert states_in_table == set(MilestoneStatus)
