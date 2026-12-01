"""Deal and milestone domain models for FreelanceGuard contracts."""

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from app.domain.clauses import Clause, ContractTerms, default_clauses
from app.domain.country import Country
from app.domain.money import Currency, Money


class MilestoneStatus(StrEnum):
    """Where a milestone is. Allowed moves between states are decided in M3 (state machine)."""

    DRAFT = "draft"
    FUNDED = "funded"
    SUBMITTED = "submitted"
    REVISION = "revision"
    PAID = "paid"
    DISPUTED = "disputed"
    GHOSTED = "ghosted"
    REFUNDED = "refunded"
    TRANSFERRED = "transferred"


class DealStatus(StrEnum):
    """Lifecycle status of a deal."""

    DRAFT = "draft"
    LOCKED = "locked"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Milestone:
    """A distinct deliverable within a deal, with checklist and pricing."""

    title: str
    done_when: tuple[str, ...]
    price: Money
    due_date: date
    status: MilestoneStatus = MilestoneStatus.DRAFT

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("Milestone title cannot be empty")
        if not self.done_when:
            raise ValueError("Milestone needs at least one 'done when' item")
        if any(not item.strip() for item in self.done_when):
            raise ValueError("'done when' items cannot be empty")
        if self.price.amount == 0:
            raise ValueError("Milestone price must be more than zero")
        if type(self.due_date) is not date:
            raise ValueError("due_date must be a date, not a datetime")


@dataclass(frozen=True, slots=True)
class Deal:
    """A contract between a client and a freelancer split into milestones."""

    title: str
    country: Country
    currency: Currency
    milestones: tuple[Milestone, ...]
    terms: ContractTerms = field(default_factory=ContractTerms)

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("Deal title cannot be empty")
        if not self.milestones:
            raise ValueError("Deal needs at least one milestone")
        for m in self.milestones:
            if m.price.currency != self.currency:
                raise ValueError(
                    f"Milestone '{m.title}' is in {m.price.currency}, "
                    f"but the deal is in {self.currency}"
                )

    def total_price(self) -> Money:
        """Calculate the total price of all milestones in the deal."""
        return sum((m.price for m in self.milestones), start=Money.zero(self.currency))

    def clauses(self) -> tuple[Clause, ...]:
        """Return default contract clauses customized for this deal."""
        return default_clauses(self.country, self.terms)
