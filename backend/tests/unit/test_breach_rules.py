"""Unit tests for Clause 6 abandonment remedies and BreachNoticeDraft validation."""

from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.ai.features.breach_notice import BreachNoticeDraft
from app.services.breach import AbandonmentFacts, format_facts, remedies


def test_remedies_without_submission() -> None:
    """Remedies without submission allow cancellation and held money refund."""
    facts = AbandonmentFacts(
        milestone_id=uuid4(),
        position=1,
        title="Initial milestone",
        due_date=date(2026, 12, 15),
        grace_days=3,
        days_overdue=3,
        last_freelancer_ref="E4",
        has_submission=False,
    )
    rem = remedies(facts)
    assert rem == [
        "Extend the due date through a new accepted contract version.",
        "Find a replacement freelancer through AI Rescue.",
        "Cancel this milestone and get the held money back.",
    ]


def test_remedies_with_submission() -> None:
    """Remedies with submission require dispute process for refund."""
    facts = AbandonmentFacts(
        milestone_id=uuid4(),
        position=1,
        title="Revised milestone",
        due_date=date(2026, 12, 15),
        grace_days=3,
        days_overdue=3,
        last_freelancer_ref="E4",
        has_submission=True,
    )
    rem = remedies(facts)
    assert rem == [
        "Extend the due date through a new accepted contract version.",
        "Find a replacement freelancer through AI Rescue.",
        (
            "Open a dispute. Because work was submitted, a refund needs the "
            "freelancer's agreement or an admin decision."
        ),
    ]


def test_schema_requires_c6_when_required_ref_in_context() -> None:
    """When required_ref is set, at least one paragraph must cite C6."""
    valid_data = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [
            {"text": "Under Clause 6, work was abandoned.", "refs": ["C6"]},
            {"text": "Due date was 2026-12-15.", "refs": ["M1"]},
        ],
    }
    validated = BreachNoticeDraft.model_validate(
        valid_data,
        context={"valid_refs": frozenset({"C6", "M1"}), "required_ref": "C6"},
    )
    assert validated.subject == valid_data["subject"]
    assert len(validated.paragraphs) == 2

    missing_c6_data = {
        "subject": "Breach Notice: milestone 1",
        "paragraphs": [
            {"text": "Due date was 2026-12-15.", "refs": ["M1"]},
        ],
    }
    with pytest.raises(ValidationError, match=r"the notice must cite clause 6 \[C6\]"):
        BreachNoticeDraft.model_validate(
            missing_c6_data,
            context={"valid_refs": frozenset({"C6", "M1"}), "required_ref": "C6"},
        )


def test_schema_validates_unknown_refs() -> None:
    """Paragraphs cannot cite refs outside valid_refs."""
    invalid_data = {
        "subject": "Breach Notice: milestone 1",
        "paragraphs": [
            {"text": "Under Clause 6, work was abandoned.", "refs": ["C6", "E999"]},
        ],
    }
    with pytest.raises(ValidationError, match=r"unknown refs: E999"):
        BreachNoticeDraft.model_validate(
            invalid_data,
            context={"valid_refs": frozenset({"C6"}), "required_ref": "C6"},
        )


def test_format_facts_with_activity() -> None:
    """format_facts prints 'Last freelancer activity: E4 on 2026-12-03'."""
    facts = AbandonmentFacts(
        milestone_id=uuid4(),
        position=1,
        title="Initial milestone",
        due_date=date(2026, 12, 15),
        grace_days=3,
        days_overdue=3,
        last_freelancer_ref="E4",
        has_submission=False,
        last_freelancer_activity_on=date(2026, 12, 3),
    )
    text = format_facts(facts)
    assert "<facts>\n" in text
    assert "Last freelancer activity: E4 on 2026-12-03" in text
    assert "\n</facts>" in text


def test_format_facts_without_activity() -> None:
    """format_facts prints 'Last freelancer activity: none since the deal started'."""
    facts = AbandonmentFacts(
        milestone_id=uuid4(),
        position=1,
        title="Initial milestone",
        due_date=date(2026, 12, 15),
        grace_days=3,
        days_overdue=3,
        last_freelancer_ref=None,
        has_submission=False,
        last_freelancer_activity_on=None,
    )
    text = format_facts(facts)
    assert "<facts>\n" in text
    assert "Last freelancer activity: none since the deal started" in text
    assert "\n</facts>" in text
