"""Unit tests for BreachNoticeDraft schema validation and prompt version loading."""

import pytest
from pydantic import ValidationError

from app.ai.features.breach_notice import FEATURE, PROMPT_VERSION, BreachNoticeDraft
from app.ai.prompts import load_prompt


def _draft_payload(paragraphs: list[str]) -> dict[str, object]:
    """Build a minimal BreachNoticeDraft input dict from paragraph texts."""
    return {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [{"text": text, "refs": ["C6"]} for text in paragraphs],
    }


@pytest.mark.parametrize(
    ("text", "forbidden_snippet", "expected_rule"),
    [
        (
            "These remedies are automatically applied",
            "automatically applied",
            "automatically or has already happened",
        ),
        (
            "[facts]",
            "[facts]",
            "bracketed placeholders",
        ),
        (
            "the refund has already been paid",
            "already been paid",
            "automatically or has already happened",
        ),
    ],
)
def test_forbidden_patterns_rejected(
    text: str,
    forbidden_snippet: str,
    expected_rule: str,
) -> None:
    """Forbidden placeholder and automatic-remedy patterns raise ValidationError without quoting."""
    with pytest.raises(ValidationError) as exc_info:
        BreachNoticeDraft.model_validate(_draft_payload([text]))

    errors = exc_info.value.errors(include_input=False, include_url=False)
    message = "; ".join(err["msg"] for err in errors)
    assert "paragraph 1" in message
    assert expected_rule in message
    assert forbidden_snippet not in message


def test_second_paragraph_number_reported_on_failure() -> None:
    """Error messages report the 1-based paragraph number where the violation occurs."""
    payload = _draft_payload(
        [
            "Clause 6 applies to milestone 1 [C6].",
            "The penalty was ALREADY ENFORCED.",
        ]
    )
    with pytest.raises(ValidationError) as exc_info:
        BreachNoticeDraft.model_validate(payload)

    errors = exc_info.value.errors(include_input=False, include_url=False)
    message = "; ".join(err["msg"] for err in errors)
    assert "paragraph 2" in message
    assert "ALREADY ENFORCED" not in message


@pytest.mark.parametrize(
    "text",
    [
        "[C6]",
        "[E12]",
        "The client may choose to extend the deadline.",
    ],
)
def test_allowed_patterns_accepted(text: str) -> None:
    """Bracketed refs like [C6] and [E12] and client-choice wording are allowed."""
    draft = BreachNoticeDraft.model_validate(_draft_payload([text]))
    assert draft.paragraphs[0].text == text


def test_prompt_v2_loaded_and_v1_kept() -> None:
    """Breach notice loads v2 by default while v1 prompt remains on disk."""
    assert PROMPT_VERSION == "v2"

    v2_prompt = load_prompt(FEATURE, PROMPT_VERSION)
    v1_prompt = load_prompt(FEATURE, "v1")

    assert "Nothing happens automatically: the client decides." in v2_prompt
    assert "Never say that a remedy, refund, payment or penalty happens automatically" in v2_prompt
    assert "Never write placeholders such as [facts], [date] or [name]" in v2_prompt
    assert "Cite the due date and grace period with the refs given for them in <facts>" in v2_prompt
    assert "Nothing happens automatically" not in v1_prompt
