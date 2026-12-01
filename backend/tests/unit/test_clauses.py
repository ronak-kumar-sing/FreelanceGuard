"""Unit tests for FreelanceGuard contract terms and default clauses."""

import dataclasses

import pytest

from app.domain.clauses import ClauseType, ContractTerms, default_clauses
from app.domain.country import Country


def test_default_terms_match_design_doc() -> None:
    """Verify all six default contract terms match design doc specifications."""
    terms = ContractTerms()
    assert terms.revisions_per_milestone == 3
    assert terms.auto_release_days == 7
    assert terms.reply_within_working_days == 2
    assert terms.check_in_every_days == 7
    assert terms.abandonment_grace_days == 3
    assert terms.payment_due_max_days == 60


def test_terms_reject_zero() -> None:
    """Verify contract terms reject zero values with ValueError."""
    with pytest.raises(ValueError, match="auto_release_days must be a positive int"):
        ContractTerms(auto_release_days=0)


def test_terms_reject_bool() -> None:
    """Verify contract terms reject boolean values with ValueError."""
    with pytest.raises(ValueError, match="revisions_per_milestone must be a positive int"):
        ContractTerms(revisions_per_milestone=True)


def test_india_has_eight_clauses() -> None:
    """Verify India deals have clauses 1 through 8 with no Japan required terms."""
    clauses = default_clauses(Country.IN)
    assert len(clauses) == 8
    assert [c.number for c in clauses] == list(range(1, 9))
    assert all(c.type != ClauseType.REQUIRED_TERMS_JP for c in clauses)


def test_japan_has_nine_clauses() -> None:
    """Verify Japan deals have nine clauses ending with REQUIRED_TERMS_JP containing '60'."""
    clauses = default_clauses(Country.JP)
    assert len(clauses) == 9
    assert clauses[-1].type == ClauseType.REQUIRED_TERMS_JP
    assert "60" in clauses[-1].text


def test_clause_text_uses_custom_terms() -> None:
    """Verify clause text uses numbers from custom terms."""
    terms = ContractTerms(revisions_per_milestone=5)
    clauses = default_clauses(Country.IN, terms=terms)
    revisions_clause = next(c for c in clauses if c.type == ClauseType.REVISIONS)
    assert "5" in revisions_clause.text


def test_clauses_are_immutable() -> None:
    """Verify assigning to a clause title raises FrozenInstanceError."""
    clauses = default_clauses(Country.IN)
    with pytest.raises(dataclasses.FrozenInstanceError):
        clauses[0].title = "Modified Scope"
