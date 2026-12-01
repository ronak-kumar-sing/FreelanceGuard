"""Unit tests for FreelanceGuard API schemas and domain conversions."""

from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.clauses import ContractTerms
from app.domain.country import Country
from app.domain.deal import MilestoneStatus
from app.domain.money import Currency, Money
from app.schemas.deal import ClauseOut, DealIn, DealOut, MilestoneIn, TermsIn

FAKE_DEAL_DATA = {
    "title": "Brand kit for a cafe",
    "country": "IN",
    "currency": "INR",
    "milestones": [
        {
            "title": "Logo design",
            "done_when": ["3 logo options as PNG"],
            "price": 1500000,
            "due_date": "2026-12-15",
        },
        {
            "title": "Menu card",
            "done_when": ["Print-ready PDF"],
            "price": 500000,
            "due_date": "2026-12-22",
        },
    ],
}


def test_deal_in_to_domain() -> None:
    """Test converting DealIn schema to domain Deal model with two milestones."""
    deal_in = DealIn.model_validate(FAKE_DEAL_DATA)
    deal = deal_in.to_domain()
    assert len(deal.milestones) == 2
    assert deal.milestones[0].title == "Logo design"
    assert deal.milestones[0].price == Money(1_500_000, Currency.INR)
    assert deal.milestones[0].status == MilestoneStatus.DRAFT
    assert deal.milestones[0].done_when == ("3 logo options as PNG",)
    assert deal.milestones[0].due_date == date(2026, 12, 15)
    assert deal.milestones[1].title == "Menu card"
    assert deal.milestones[1].price == Money(500_000, Currency.INR)
    assert deal.milestones[1].status == MilestoneStatus.DRAFT
    assert deal.milestones[1].done_when == ("Print-ready PDF",)
    assert deal.milestones[1].due_date == date(2026, 12, 22)
    assert deal.title == "Brand kit for a cafe"
    assert deal.country == Country.IN
    assert deal.currency == Currency.INR


def test_terms_default_from_domain() -> None:
    """Test that omitting terms produces default ContractTerms values."""
    terms_in = TermsIn.model_validate({})
    assert terms_in.to_domain() == ContractTerms()

    deal_in = DealIn.model_validate(FAKE_DEAL_DATA)
    assert deal_in.to_domain().terms == ContractTerms()


def test_terms_partial_override() -> None:
    """Test that specifying one term overrides it while keeping other defaults."""
    terms_in = TermsIn.model_validate({"revisions_per_milestone": 5})
    terms = terms_in.to_domain()
    assert terms.revisions_per_milestone == 5
    assert terms.auto_release_days == 7
    assert terms.reply_within_working_days == 2
    assert terms.check_in_every_days == 7
    assert terms.abandonment_grace_days == 3
    assert terms.payment_due_max_days == 60
    assert terms == ContractTerms(revisions_per_milestone=5)

    data = {**FAKE_DEAL_DATA, "terms": {"revisions_per_milestone": 5}}
    deal_in = DealIn.model_validate(data)
    assert deal_in.to_domain().terms == ContractTerms(revisions_per_milestone=5)


def test_price_rejects_float() -> None:
    """Test that price validation rejects float values."""
    milestone_data = {
        "title": "Logo design",
        "done_when": ["3 logo options as PNG"],
        "price": 10.5,
        "due_date": "2026-12-15",
    }
    with pytest.raises(ValidationError):
        MilestoneIn.model_validate(milestone_data)

    deal_data = {
        "title": "Brand kit for a cafe",
        "country": "IN",
        "currency": "INR",
        "milestones": [milestone_data],
    }
    with pytest.raises(ValidationError):
        DealIn.model_validate(deal_data)


def test_price_rejects_string() -> None:
    """Test that price validation rejects string values."""
    milestone_data = {
        "title": "Logo design",
        "done_when": ["3 logo options as PNG"],
        "price": "1500000",
        "due_date": "2026-12-15",
    }
    with pytest.raises(ValidationError):
        MilestoneIn.model_validate(milestone_data)

    deal_data = {
        "title": "Brand kit for a cafe",
        "country": "IN",
        "currency": "INR",
        "milestones": [milestone_data],
    }
    with pytest.raises(ValidationError):
        DealIn.model_validate(deal_data)


def test_price_rejects_zero() -> None:
    """Test that price validation rejects zero."""
    milestone_data = {
        "title": "Logo design",
        "done_when": ["3 logo options as PNG"],
        "price": 0,
        "due_date": "2026-12-15",
    }
    with pytest.raises(ValidationError):
        MilestoneIn.model_validate(milestone_data)

    deal_data = {
        "title": "Brand kit for a cafe",
        "country": "IN",
        "currency": "INR",
        "milestones": [milestone_data],
    }
    with pytest.raises(ValidationError):
        DealIn.model_validate(deal_data)


def test_deal_needs_milestones() -> None:
    """Test that deal validation rejects empty milestones list."""
    deal_data = {
        "title": "Brand kit for a cafe",
        "country": "IN",
        "currency": "INR",
        "milestones": [],
    }
    with pytest.raises(ValidationError):
        DealIn.model_validate(deal_data)


def test_blank_title_raises_domain_error() -> None:
    """Test that a blank title passes schema validation but raises ValueError in domain."""
    deal_data = {
        **FAKE_DEAL_DATA,
        "title": "   ",
    }
    deal_in = DealIn.model_validate(deal_data)
    with pytest.raises(ValueError, match="Deal title cannot be empty"):
        deal_in.to_domain()


def test_deal_out_from_domain() -> None:
    """Test converting domain Deal to DealOut schema and JSON serialization."""
    deal_in = DealIn.model_validate(FAKE_DEAL_DATA)
    deal = deal_in.to_domain()
    deal_id = uuid4()
    deal_out = DealOut.from_domain(deal_id, deal)

    assert deal_out.id == deal_id
    assert deal_out.total_price == 2_000_000
    assert deal_out.currency == Currency.INR
    assert len(deal_out.milestones) == 2
    assert deal_out.milestones[0].price == 1_500_000

    dumped = deal_out.model_dump(mode="json")
    assert dumped["total_price"] == 2_000_000
    assert dumped["milestones"][0]["price"] == 1500000
    assert type(dumped["milestones"][0]["price"]) is int

    clauses = deal.clauses()
    clause_out = ClauseOut.from_domain(clauses[0])
    assert clause_out.number == clauses[0].number
    assert clause_out.type == clauses[0].type
    assert clause_out.title == clauses[0].title
    assert clause_out.text == clauses[0].text
