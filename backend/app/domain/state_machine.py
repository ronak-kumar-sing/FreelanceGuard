"""Milestone state machine for FreelanceGuard contracts.

Rules dictate allowed transitions and permitted actors for each milestone action.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from app.domain.deal import MilestoneStatus


class Actor(StrEnum):
    """Actors that can initiate actions on a milestone."""

    CLIENT = "client"
    FREELANCER = "freelancer"
    ADMIN = "admin"
    SYSTEM = "system"


class Action(StrEnum):
    """Actions that can be taken on a milestone to transition its status."""

    FUND = "fund"
    SUBMIT = "submit"
    REQUEST_REVISION = "request_revision"
    APPROVE = "approve"
    AUTO_RELEASE = "auto_release"
    OPEN_DISPUTE = "open_dispute"
    RESOLVE_PAY = "resolve_pay"
    RESOLVE_REFUND = "resolve_refund"
    MARK_GHOSTED = "mark_ghosted"
    EXTEND = "extend"
    CANCEL_REFUND = "cancel_refund"
    TRANSFER_OUT = "transfer_out"
    FUND_BY_TRANSFER = "fund_by_transfer"


@dataclass(frozen=True, slots=True)
class Transition:
    """Specification of a valid milestone state transition and authorized actors."""

    from_states: frozenset[MilestoneStatus]
    to_state: MilestoneStatus
    actors: frozenset[Actor]


TRANSITIONS: Final[Mapping[Action, Transition]] = MappingProxyType(
    {
        Action.FUND: Transition(
            from_states=frozenset({MilestoneStatus.DRAFT}),
            to_state=MilestoneStatus.FUNDED,
            actors=frozenset({Actor.CLIENT}),
        ),
        Action.SUBMIT: Transition(
            from_states=frozenset({MilestoneStatus.FUNDED, MilestoneStatus.REVISION}),
            to_state=MilestoneStatus.SUBMITTED,
            actors=frozenset({Actor.FREELANCER}),
        ),
        Action.REQUEST_REVISION: Transition(
            from_states=frozenset({MilestoneStatus.SUBMITTED}),
            to_state=MilestoneStatus.REVISION,
            actors=frozenset({Actor.CLIENT}),
        ),
        Action.APPROVE: Transition(
            from_states=frozenset({MilestoneStatus.SUBMITTED}),
            to_state=MilestoneStatus.PAID,
            actors=frozenset({Actor.CLIENT}),
        ),
        Action.AUTO_RELEASE: Transition(
            from_states=frozenset({MilestoneStatus.SUBMITTED}),
            to_state=MilestoneStatus.PAID,
            actors=frozenset({Actor.SYSTEM}),
        ),
        Action.OPEN_DISPUTE: Transition(
            from_states=frozenset(
                {
                    MilestoneStatus.FUNDED,
                    MilestoneStatus.SUBMITTED,
                    MilestoneStatus.REVISION,
                    MilestoneStatus.GHOSTED,
                }
            ),
            to_state=MilestoneStatus.DISPUTED,
            actors=frozenset({Actor.CLIENT, Actor.FREELANCER}),
        ),
        Action.RESOLVE_PAY: Transition(
            from_states=frozenset({MilestoneStatus.DISPUTED}),
            to_state=MilestoneStatus.PAID,
            actors=frozenset({Actor.ADMIN}),
        ),
        Action.RESOLVE_REFUND: Transition(
            from_states=frozenset({MilestoneStatus.DISPUTED}),
            to_state=MilestoneStatus.REFUNDED,
            actors=frozenset({Actor.ADMIN}),
        ),
        Action.MARK_GHOSTED: Transition(
            from_states=frozenset({MilestoneStatus.FUNDED, MilestoneStatus.REVISION}),
            to_state=MilestoneStatus.GHOSTED,
            actors=frozenset({Actor.SYSTEM}),
        ),
        Action.EXTEND: Transition(
            from_states=frozenset({MilestoneStatus.GHOSTED}),
            to_state=MilestoneStatus.FUNDED,
            actors=frozenset({Actor.CLIENT}),
        ),
        Action.CANCEL_REFUND: Transition(
            from_states=frozenset({MilestoneStatus.GHOSTED}),
            to_state=MilestoneStatus.REFUNDED,
            actors=frozenset({Actor.CLIENT}),
        ),
        Action.TRANSFER_OUT: Transition(
            from_states=frozenset({MilestoneStatus.GHOSTED}),
            to_state=MilestoneStatus.TRANSFERRED,
            actors=frozenset({Actor.SYSTEM}),
        ),
        Action.FUND_BY_TRANSFER: Transition(
            from_states=frozenset({MilestoneStatus.DRAFT}),
            to_state=MilestoneStatus.FUNDED,
            actors=frozenset({Actor.SYSTEM}),
        ),
    }
)

FINAL_STATES: Final = frozenset(
    {MilestoneStatus.PAID, MilestoneStatus.REFUNDED, MilestoneStatus.TRANSFERRED}
)


class TransitionError(ValueError):
    """Raised when an invalid state machine transition is attempted."""


@dataclass(frozen=True, slots=True)
class MilestoneContext:
    """Facts about milestone status and deal terms needed to evaluate transition rules."""

    status: MilestoneStatus
    contract_locked: bool
    revisions_used: int
    revisions_allowed: int
    has_submission: bool


def next_status(context: MilestoneContext, action: Action, actor: Actor) -> MilestoneStatus:
    """Determine the next milestone status or raise TransitionError if the move is invalid."""
    if context.status in FINAL_STATES:
        raise TransitionError(f"Milestone is {context.status}: no more changes allowed")

    transition = TRANSITIONS[action]
    if context.status not in transition.from_states:
        raise TransitionError(f"Cannot {action} a milestone that is {context.status}")

    if actor not in transition.actors:
        raise TransitionError(f"A {actor} cannot {action}")

    if action in (Action.FUND, Action.FUND_BY_TRANSFER) and not context.contract_locked:
        raise TransitionError("Cannot fund before both sides lock the contract")

    if action is Action.TRANSFER_OUT and not context.contract_locked:
        raise TransitionError("Cannot transfer out before both sides lock the contract")

    if action is Action.TRANSFER_OUT and context.has_submission:
        raise TransitionError(
            "Work was submitted for this milestone: it needs a dispute decision before it can move"
        )

    if action is Action.REQUEST_REVISION and context.revisions_used >= context.revisions_allowed:
        raise TransitionError(
            f"Revision limit reached ({context.revisions_allowed}): "
            "this is new work with a new price"
        )

    if action is Action.CANCEL_REFUND and context.has_submission:
        raise TransitionError("Work was submitted for this milestone: open a dispute instead")

    return transition.to_state


def allowed_actions(context: MilestoneContext, actor: Actor) -> list[Action]:
    """Return every action for which next_status would not raise, in Action order."""
    allowed: list[Action] = []
    for action in Action:
        try:
            next_status(context, action, actor)
            allowed.append(action)
        except TransitionError:
            pass
    return allowed
