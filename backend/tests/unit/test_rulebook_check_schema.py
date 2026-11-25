"""Unit tests for rulebook check schemas, reference validation, and formatting."""

import pytest
from pydantic import ValidationError

from app.ai.features.evidence_pack import strip_inline_refs
from app.ai.features.rulebook_check import (
    CheckExplanation,
    RulebookExplanations,
)


def test_l_ref_pattern_valid() -> None:
    """Valid refs like L1, L2, L10, L99 match pattern."""
    exp1 = CheckExplanation(
        check_id="JP-PAYMENT-DATE",
        text="Valid explanation text.",
        refs=["L1", "L2", "L10"],
    )
    assert exp1.refs == ["L1", "L2", "L10"]

    exp2 = CheckExplanation(
        check_id="JP-PAYMENT-DATE",
        text="Valid explanation text.",
        refs=["L99"],
    )
    assert exp2.refs == ["L99"]


@pytest.mark.parametrize(
    "invalid_ref",
    [
        "L0",
        "L01",
        "E1",
        "C1",
        "M1",
        "L",
        "",
        "123",
        "L-1",
        "l1",
        "[L1]",
    ],
)
def test_l_ref_pattern_invalid(invalid_ref: str) -> None:
    """Invalid refs that do not match ^L[1-9][0-9]*$ raise ValidationError."""
    with pytest.raises(ValidationError):
        CheckExplanation(
            check_id="JP-PAYMENT-DATE",
            text="Invalid ref explanation.",
            refs=[invalid_ref],
        )


def test_refs_min_length_one() -> None:
    """At least one reference is required per explanation."""
    with pytest.raises(ValidationError):
        CheckExplanation(check_id="JP-PAYMENT-DATE", text="No refs", refs=[])


def test_refs_max_length_three() -> None:
    """At most three references are allowed per explanation."""
    with pytest.raises(ValidationError):
        CheckExplanation(
            check_id="JP-PAYMENT-DATE",
            text="Too many refs",
            refs=["L1", "L2", "L3", "L4"],
        )

    exp = CheckExplanation(
        check_id="JP-PAYMENT-DATE",
        text="Three refs",
        refs=["L1", "L2", "L3"],
    )
    assert len(exp.refs) == 3


def test_check_explanation_text_bounds() -> None:
    """Text must be between 1 and 300 characters."""
    with pytest.raises(ValidationError):
        CheckExplanation(check_id="JP-PAYMENT-DATE", text="", refs=["L1"])

    with pytest.raises(ValidationError):
        CheckExplanation(check_id="JP-PAYMENT-DATE", text="a" * 301, refs=["L1"])

    exp = CheckExplanation(check_id="JP-PAYMENT-DATE", text="a" * 300, refs=["L1"])
    assert len(exp.text) == 300


def test_missing_check_id_raises_validation_error() -> None:
    """Missing a required check_id raises ValidationError."""
    data = {
        "explanations": [
            {"check_id": "JP-SCOPE", "text": "Scope explanation.", "refs": ["L1"]},
        ]
    }
    context = {
        "check_ids": ["JP-SCOPE", "JP-PAYMENT-DATE"],
        "allowed_refs": {"JP-SCOPE": ["L1"], "JP-PAYMENT-DATE": ["L2"]},
    }
    with pytest.raises(ValidationError, match="write exactly one explanation for each check"):
        RulebookExplanations.model_validate(data, context=context)


def test_extra_check_id_raises_validation_error() -> None:
    """Extra unexpected check_id raises ValidationError."""
    data = {
        "explanations": [
            {"check_id": "JP-SCOPE", "text": "Scope explanation.", "refs": ["L1"]},
            {"check_id": "JP-UNKNOWN", "text": "Extra explanation.", "refs": ["L1"]},
        ]
    }
    context = {
        "check_ids": ["JP-SCOPE"],
        "allowed_refs": {"JP-SCOPE": ["L1"]},
    }
    with pytest.raises(ValidationError, match="write exactly one explanation for each check"):
        RulebookExplanations.model_validate(data, context=context)


def test_unallowed_ref_raises_validation_error() -> None:
    """Citing a ref not allowed for that check raises ValidationError."""
    data = {
        "explanations": [
            {"check_id": "JP-SCOPE", "text": "Scope explanation.", "refs": ["L1", "L4"]},
        ]
    }
    context = {
        "check_ids": ["JP-SCOPE"],
        "allowed_refs": {"JP-SCOPE": ["L1", "L2", "L3"]},
    }
    with pytest.raises(ValidationError, match="JP-SCOPE may only cite L1, L2, L3; not L4"):
        RulebookExplanations.model_validate(data, context=context)


def test_valid_explanations_succeed() -> None:
    """Valid explanations matching check_ids and allowed_refs validate cleanly."""
    data = {
        "explanations": [
            {"check_id": "JP-SCOPE", "text": "Scope explanation.", "refs": ["L1"]},
            {
                "check_id": "JP-PAYMENT-DATE",
                "text": "Payment date explanation.",
                "refs": ["L2", "L3"],
            },
        ]
    }
    context = {
        "check_ids": ["JP-PAYMENT-DATE", "JP-SCOPE"],
        "allowed_refs": {
            "JP-SCOPE": ["L1"],
            "JP-PAYMENT-DATE": ["L2", "L3"],
        },
    }
    result = RulebookExplanations.model_validate(data, context=context)
    assert len(result.explanations) == 2


def test_strip_inline_refs_removes_l_refs() -> None:
    """strip_inline_refs removes [L2] and (L1, L3) and tidies whitespace."""
    assert (
        strip_inline_refs("Under Article 4 [L2], payment is due.")
        == "Under Article 4, payment is due."
    )
    assert (
        strip_inline_refs("Under Article 3 (L1, L3), scope is clear.")
        == "Under Article 3, scope is clear."
    )
    assert (
        strip_inline_refs("[L2] The payment date must be set.") == "The payment date must be set."
    )
    assert strip_inline_refs("Contract complies (L1).") == "Contract complies."
