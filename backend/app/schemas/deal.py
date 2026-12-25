"""Deal and milestone request and response schemas for the FreelanceGuard API."""

from datetime import date
from typing import Annotated, Final
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.clauses import Clause, ClauseType, ContractTerms
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money

# 10^12 is 10 billion rupees (in paise) or 1 trillion yen: far above any real deal and far
# below the database's integer limit.
MAX_AMOUNT: Final = 10**12

PriceInt = Annotated[
    int,
    Field(
        strict=True,
        ge=1,
        le=MAX_AMOUNT,
        description="Price in the smallest unit: paise for INR, yen for JPY",
    ),
]


class MilestoneIn(BaseModel):
    """Schema for incoming milestone creation data."""

    title: str
    done_when: list[str] = Field(min_length=1)
    price: PriceInt
    due_date: date


# Contract terms are days or revision counts; a year is more than enough.
TermInt = Annotated[int, Field(strict=True, ge=1, le=365)]


class TermsIn(BaseModel):
    """Schema for configurable contract terms input."""

    revisions_per_milestone: TermInt | None = None
    auto_release_days: TermInt | None = None
    reply_within_working_days: TermInt | None = None
    check_in_every_days: TermInt | None = None
    abandonment_grace_days: TermInt | None = None
    payment_due_max_days: TermInt | None = None

    def to_domain(self) -> ContractTerms:
        """Convert to the ContractTerms domain model."""
        return ContractTerms(**self.model_dump(exclude_none=True))


class DealIn(BaseModel):
    """Schema for incoming deal creation data."""

    title: str
    country: Country
    currency: Currency
    milestones: list[MilestoneIn] = Field(min_length=1)
    terms: TermsIn = Field(default_factory=TermsIn)

    def to_domain(self) -> Deal:
        """Convert to the Deal domain model."""
        milestones = tuple(
            Milestone(
                title=m.title,
                done_when=tuple(m.done_when),
                price=Money(m.price, self.currency),
                due_date=m.due_date,
                status=MilestoneStatus.DRAFT,
            )
            for m in self.milestones
        )
        return Deal(
            title=self.title,
            country=self.country,
            currency=self.currency,
            milestones=milestones,
            terms=self.terms.to_domain(),
        )


class MilestoneOut(BaseModel):
    """Schema for milestone response data."""

    title: str
    done_when: list[str]
    price: int
    currency: Currency
    due_date: date
    status: MilestoneStatus

    @classmethod
    def from_domain(cls, milestone: Milestone) -> "MilestoneOut":
        """Create a MilestoneOut schema from a Milestone domain model."""
        return cls(
            title=milestone.title,
            done_when=list(milestone.done_when),
            price=milestone.price.amount,
            currency=milestone.price.currency,
            due_date=milestone.due_date,
            status=milestone.status,
        )


class TermsOut(BaseModel):
    """Schema for contract terms response data."""

    revisions_per_milestone: int
    auto_release_days: int
    reply_within_working_days: int
    check_in_every_days: int
    abandonment_grace_days: int
    payment_due_max_days: int

    @classmethod
    def from_domain(cls, terms: ContractTerms) -> "TermsOut":
        """Create a TermsOut schema from a ContractTerms domain model."""
        return cls(
            revisions_per_milestone=terms.revisions_per_milestone,
            auto_release_days=terms.auto_release_days,
            reply_within_working_days=terms.reply_within_working_days,
            check_in_every_days=terms.check_in_every_days,
            abandonment_grace_days=terms.abandonment_grace_days,
            payment_due_max_days=terms.payment_due_max_days,
        )


class ClauseOut(BaseModel):
    """Schema for contract clause response data."""

    number: int
    type: ClauseType
    title: str
    text: str

    @classmethod
    def from_domain(cls, clause: Clause) -> "ClauseOut":
        """Create a ClauseOut schema from a Clause domain model."""
        return cls(
            number=clause.number,
            type=clause.type,
            title=clause.title,
            text=clause.text,
        )


class DealOut(BaseModel):
    """Schema for deal response data."""

    id: UUID
    title: str
    country: Country
    currency: Currency
    total_price: int
    milestones: list[MilestoneOut]
    terms: TermsOut

    @classmethod
    def from_domain(cls, deal_id: UUID, deal: Deal) -> "DealOut":
        """Create a DealOut schema from a Deal domain model."""
        return cls(
            id=deal_id,
            title=deal.title,
            country=deal.country,
            currency=deal.currency,
            total_price=deal.total_price().amount,
            milestones=[MilestoneOut.from_domain(m) for m in deal.milestones],
            terms=TermsOut.from_domain(deal.terms),
        )
