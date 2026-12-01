"""Unit tests for FreelanceGuard deal and milestone domain models."""

import dataclasses
from datetime import date, datetime

import pytest

from app.domain.clauses import ClauseType, ContractTerms
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money


def make_milestone(**changes: object) -> Milestone:
    """Build a valid milestone and apply changes with dataclasses.replace."""
    base = Milestone(
        title="Logo design",
        done_when=("3 logo options as PNG", "Final logo as SVG"),
        price=Money(1_500_000, Currency.INR),
        due_date=date(2026, 12, 15),
    )
    if not changes:
        return base
    return dataclasses.replace(base, **changes)


def test_milestone_defaults_to_draft() -> None:
    """Test that milestone status defaults to MilestoneStatus.DRAFT."""
    milestone = make_milestone()
    assert milestone.status == MilestoneStatus.DRAFT


def test_milestone_status_has_eight_states() -> None:
    """Test that MilestoneStatus enum defines exactly eight states."""
    assert len(MilestoneStatus) == 9  # + transferred (M7-09b1)


def test_milestone_rejects_empty_title() -> None:
    """Test that milestone rejects an empty or whitespace title."""
    with pytest.raises(ValueError, match="Milestone title cannot be empty"):
        make_milestone(title="   ")


def test_milestone_needs_done_when_item() -> None:
    """Test that milestone rejects an empty done_when tuple."""
    with pytest.raises(ValueError, match="Milestone needs at least one 'done when' item"):
        make_milestone(done_when=())


def test_milestone_rejects_blank_done_when_item() -> None:
    """Test that milestone rejects blank items in done_when."""
    with pytest.raises(ValueError, match="'done when' items cannot be empty"):
        make_milestone(done_when=("PNG files", " "))


def test_milestone_rejects_zero_price() -> None:
    """Test that milestone rejects a price of zero."""
    with pytest.raises(ValueError, match="Milestone price must be more than zero"):
        make_milestone(price=Money(0, Currency.INR))


def test_milestone_rejects_datetime_due_date() -> None:
    """Test that milestone rejects a datetime instance for due_date."""
    with pytest.raises(ValueError, match="due_date must be a date, not a datetime"):
        make_milestone(due_date=datetime(2026, 12, 15, 10, 0))


def test_deal_total_price() -> None:
    """Test that deal total_price calculates the sum of all milestone prices."""
    m1 = make_milestone(price=Money(1_500_000, Currency.INR))
    m2 = make_milestone(
        title="Brand guidelines",
        price=Money(500_000, Currency.INR),
    )
    deal = Deal(
        title="Branding project",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(m1, m2),
    )
    assert deal.total_price() == Money(2_000_000, Currency.INR)


def test_deal_needs_a_milestone() -> None:
    """Test that creating a deal with no milestones raises ValueError."""
    with pytest.raises(ValueError, match="Deal needs at least one milestone"):
        Deal(
            title="Branding project",
            country=Country.IN,
            currency=Currency.INR,
            milestones=(),
        )


def test_deal_rejects_mixed_currency() -> None:
    """Test that a deal rejects milestones in a different currency."""
    m_jpy = make_milestone(price=Money(30_000, Currency.JPY))
    with pytest.raises(ValueError, match="JPY"):
        Deal(
            title="Branding project",
            country=Country.IN,
            currency=Currency.INR,
            milestones=(m_jpy,),
        )


def test_japan_deal_has_nine_clauses() -> None:
    """Test that a Japan deal generates nine contract clauses."""
    m = make_milestone(price=Money(30_000, Currency.JPY))
    deal = Deal(
        title="Website translation",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(m,),
    )
    assert len(deal.clauses()) == 9


def test_deal_uses_custom_terms_in_clauses() -> None:
    """Test that deal clauses incorporate custom contract terms."""
    m = make_milestone()
    deal = Deal(
        title="Logo design",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(m,),
        terms=ContractTerms(revisions_per_milestone=5),
    )
    clauses = deal.clauses()
    revisions_clause = next(c for c in clauses if c.type == ClauseType.REVISIONS)
    assert "5" in revisions_clause.text
