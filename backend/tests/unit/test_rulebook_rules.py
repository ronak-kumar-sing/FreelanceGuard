"""Unit tests for FreelanceGuard rulebook compliance domain checks."""

import dataclasses
import re
from datetime import date

import pytest

from app.domain.clauses import ContractTerms
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.rulebook import CheckStatus, RuleCheck, run_rule_checks


def _make_jp_deal(
    *,
    terms: ContractTerms | None = None,
    milestones: tuple[Milestone, ...] | None = None,
) -> Deal:
    if milestones is None:
        milestones = (
            Milestone(
                title="Milestone 1",
                done_when=("Scope item 1", "Scope item 2"),
                price=Money(40_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Milestone 2",
                done_when=("Scope item 3",),
                price=Money(40_000, Currency.JPY),
                due_date=date(2027, 1, 10),
            ),
            Milestone(
                title="Milestone 3",
                done_when=("Scope item 4",),
                price=Money(40_000, Currency.JPY),
                due_date=date(2027, 1, 20),
            ),
        )
    return Deal(
        title="Web Design JP",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=milestones,
        terms=terms if terms is not None else ContractTerms(),
    )


def _make_in_deal(
    *,
    terms: ContractTerms | None = None,
    milestones: tuple[Milestone, ...] | None = None,
) -> Deal:
    if milestones is None:
        milestones = (
            Milestone(
                title="Phase 1",
                done_when=("Deliverable A", "Deliverable B"),
                price=Money(1_500_000, Currency.INR),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Phase 2",
                done_when=("Deliverable C",),
                price=Money(2_000_000, Currency.INR),
                due_date=date(2027, 1, 10),
            ),
        )
    return Deal(
        title="Backend Engineering IN",
        country=Country.IN,
        currency=Currency.INR,
        milestones=milestones,
        terms=terms if terms is not None else ContractTerms(),
    )


def test_default_jp_deal_returns_five_pass_one_warning_in_order() -> None:
    """A default JP deal produces exactly 5 PASS + 1 WARNING in the specified order."""
    deal = _make_jp_deal()
    checks = run_rule_checks(deal)

    expected_ids = [
        "JP-SCOPE",
        "JP-FEE",
        "JP-PAYMENT-METHOD",
        "JP-PAYMENT-DATE",
        "JP-DELIVERY-DATE",
        "JP-FTC-RULES",
    ]
    assert [c.id for c in checks] == expected_ids

    passes = [c for c in checks if c.status == CheckStatus.PASS]
    warnings = [c for c in checks if c.status == CheckStatus.WARNING]
    missing = [c for c in checks if c.status == CheckStatus.MISSING]

    assert len(passes) == 5
    assert len(warnings) == 1
    assert len(missing) == 0
    assert warnings[0].id == "JP-FTC-RULES"


def test_jp_payment_date_missing_when_payment_due_max_days_90() -> None:
    """payment_due_max_days=90 results in JP-PAYMENT-DATE MISSING and detail mentions 90."""
    deal = _make_jp_deal(terms=ContractTerms(payment_due_max_days=90))
    checks = run_rule_checks(deal)

    check = next(c for c in checks if c.id == "JP-PAYMENT-DATE")
    assert check.status == CheckStatus.MISSING
    assert "90" in check.detail
    assert "60" in check.detail


def test_jp_payment_date_missing_when_auto_release_exceeds_limit() -> None:
    """auto_release_days=70 with payment_due_max_days=60 results in MISSING."""
    deal = _make_jp_deal(terms=ContractTerms(auto_release_days=70, payment_due_max_days=60))
    checks = run_rule_checks(deal)

    check = next(c for c in checks if c.id == "JP-PAYMENT-DATE")
    assert check.status == CheckStatus.MISSING
    assert "70" in check.detail
    assert "60" in check.detail


def test_default_in_deal_returns_five_pass_in_order() -> None:
    """A default IN deal produces exactly 5 PASS checks in the specified order."""
    deal = _make_in_deal()
    checks = run_rule_checks(deal)

    expected_ids = [
        "IN-SCOPE",
        "IN-FEE",
        "IN-DUE-DATES",
        "IN-CHANGES",
        "IN-REMEDIES",
    ]
    assert [c.id for c in checks] == expected_ids
    assert all(c.status == CheckStatus.PASS for c in checks)


def test_every_expected_heading_compiles_as_regex() -> None:
    """Every rule check's expected_heading regex compiles without errors."""
    deal_jp = _make_jp_deal()
    deal_in = _make_in_deal()

    all_checks: list[RuleCheck] = run_rule_checks(deal_jp) + run_rule_checks(deal_in)
    for check in all_checks:
        compiled = re.compile(check.expected_heading)
        assert compiled.pattern == check.expected_heading


def test_details_contain_deal_numbers() -> None:
    """Check details contain the deal's real numbers (counts, amounts, dates, days)."""
    deal_jp = _make_jp_deal()
    jp_checks = {c.id: c for c in run_rule_checks(deal_jp)}

    # JP-SCOPE contains milestone count
    assert str(len(deal_jp.milestones)) in jp_checks["JP-SCOPE"].detail

    # JP-FEE contains total amount and milestone count
    assert "120,000" in jp_checks["JP-FEE"].detail
    assert str(len(deal_jp.milestones)) in jp_checks["JP-FEE"].detail

    # JP-PAYMENT-DATE contains auto_release_days and payment_due_max_days
    assert str(deal_jp.terms.auto_release_days) in jp_checks["JP-PAYMENT-DATE"].detail
    assert str(deal_jp.terms.payment_due_max_days) in jp_checks["JP-PAYMENT-DATE"].detail

    # JP-DELIVERY-DATE contains milestone dates
    for m in deal_jp.milestones:
        assert m.due_date.isoformat() in jp_checks["JP-DELIVERY-DATE"].detail

    deal_in = _make_in_deal()
    in_checks = {c.id: c for c in run_rule_checks(deal_in)}

    # IN-SCOPE contains milestone count
    assert str(len(deal_in.milestones)) in in_checks["IN-SCOPE"].detail

    # IN-FEE contains total formatted amount (₹35,000) and milestone count
    assert "35,000" in in_checks["IN-FEE"].detail
    assert str(len(deal_in.milestones)) in in_checks["IN-FEE"].detail

    # IN-DUE-DATES contains milestone dates and abandonment grace days
    for m in deal_in.milestones:
        assert m.due_date.isoformat() in in_checks["IN-DUE-DATES"].detail
    assert str(deal_in.terms.abandonment_grace_days) in in_checks["IN-DUE-DATES"].detail


def test_unsupported_country_raises_value_error() -> None:
    """An unsupported country raises ValueError."""
    bad_deal = dataclasses.replace(_make_jp_deal(), country="FR")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unsupported country"):
        run_rule_checks(bad_deal)
