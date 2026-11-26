"""Unit tests for ReminderText and ReminderBatch schemas and validation."""

import re

import pytest
from pydantic import ValidationError

from app.ai.agent.deal_assistant import ReminderBatch, ReminderText


def test_proposal_ids_must_match_exactly() -> None:
    """Proposal IDs in batch items must match context proposal_ids exactly without duplicates."""
    valid_data = {
        "items": [
            {
                "proposal_id": "P1",
                "text": "This is a friendly reminder for {milestone} due tomorrow.",
            },
            {
                "proposal_id": "P2",
                "text": "This is a friendly reminder for {milestone} due next week.",
            },
        ]
    }

    batch = ReminderBatch.model_validate(
        valid_data,
        context={
            "proposal_ids": ["P1", "P2"],
            "allowed": {
                "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                "P2": ["{milestone}", "{title}", "{days}", "{due_date}"],
            },
        },
    )
    assert len(batch.items) == 2

    # Missing P2
    with pytest.raises(ValidationError, match="Items proposal_ids"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "This is a friendly reminder for {milestone} due tomorrow.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1", "P2"],
                "allowed": {
                    "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                    "P2": ["{milestone}", "{title}", "{days}", "{due_date}"],
                },
            },
        )

    # Duplicate P1
    with pytest.raises(ValidationError, match="Duplicate proposal ids"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "First reminder text with {milestone} and enough character count.",
                    },
                    {
                        "proposal_id": "P1",
                        "text": "Second reminder text with {milestone} and enough character count.",
                    },
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
            },
        )

    # Unexpected P3
    with pytest.raises(ValidationError, match="Items proposal_ids"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P3",
                        "text": "This is a friendly reminder for {milestone} in the project.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
            },
        )


def test_link_email_or_phone_in_text_raises_error() -> None:
    """Reminder text must not contain http links, www links, emails, or 8+ digit numbers."""
    context = {
        "proposal_ids": ["P1"],
        "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
    }

    # http link
    with pytest.raises(ValidationError, match="must not contain links"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Please check {milestone} at http://example.com/status.",
                    }
                ]
            },
            context=context,
        )

    # www link
    with pytest.raises(ValidationError, match="must not contain links"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Please check {milestone} at www.example.com updates.",
                    }
                ]
            },
            context=context,
        )

    # Email
    with pytest.raises(ValidationError, match="must not contain email"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Please email user@example.com regarding {milestone}.",
                    }
                ]
            },
            context=context,
        )

    # 8+ consecutive digits (phone)
    with pytest.raises(ValidationError, match="must not contain 8\\+ consecutive digits"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "You can reach out at 12345678 regarding {milestone}.",
                    }
                ]
            },
            context=context,
        )


def test_reminder_text_fields() -> None:
    """ReminderText validates proposal_id format and character length."""
    rt = ReminderText(
        proposal_id="P1", text="This is a valid reminder text with sufficient length."
    )
    assert rt.proposal_id == "P1"
    assert "sufficient length" in rt.text

    # Invalid proposal_id format (e.g. not matching r"^P[1-9]$")
    with pytest.raises(ValidationError):
        ReminderText(proposal_id="X1", text="Valid text with enough length.")

    # Too short (< 20 chars)
    with pytest.raises(ValidationError):
        ReminderText(proposal_id="P1", text="Too short")


def test_garbled_date_rejected() -> None:
    """Garbled cut-off date like 2026-1: is rejected under the no-digit rule."""
    with pytest.raises(ValidationError, match="do not write numbers or dates"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "{milestone} reminder due in 1 day on 2026-1: please update.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {
                    "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                },
            },
        )


def test_wrong_date_rejected() -> None:
    """Date with digits like 2026-12-20 is rejected under the no-digit rule."""
    with pytest.raises(ValidationError, match="do not write numbers or dates"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "{milestone} reminder due in 1 day on 2026-12-20 please update.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {
                    "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                },
            },
        )


def test_month_name_rejected() -> None:
    """Month names with numbers like November 26 are rejected because they have digits."""
    with pytest.raises(ValidationError, match="do not write numbers or dates"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "{milestone} is due on November 26, please send your deliverable.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {
                    "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                },
            },
        )


def test_wrong_number_rejected() -> None:
    """Number like 3 days is rejected under the no-digit rule."""
    with pytest.raises(ValidationError, match="do not write numbers or dates"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "{milestone} is due in 3 days on {due_date}. Please submit.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {
                    "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                },
            },
        )


def test_milestone_number_and_right_date_pass() -> None:
    """Placeholders pass validation."""
    batch = ReminderBatch.model_validate(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": (
                        "Friendly reminder that {milestone} is due on {due_date}. Please update."
                    ),
                }
            ]
        },
        context={
            "proposal_ids": ["P1"],
            "allowed": {
                "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
            },
        },
    )
    assert len(batch.items) == 1
    assert batch.items[0].proposal_id == "P1"


def test_reminder_with_no_numbers_passes() -> None:
    """Reminder text with placeholders passes validation."""
    batch = ReminderBatch.model_validate(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": (
                        "Friendly reminder regarding {milestone}. Could you please share an update?"
                    ),
                }
            ]
        },
        context={
            "proposal_ids": ["P1"],
            "allowed": {
                "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
            },
        },
    )
    assert len(batch.items) == 1
    assert batch.items[0].proposal_id == "P1"


def test_may_as_a_word_passes_but_may_with_day_is_rejected() -> None:
    """'you may' passes; 'May 26' has digits and is rejected."""
    context = {
        "proposal_ids": ["P1"],
        "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
    }
    ok = {
        "items": [
            {
                "proposal_id": "P1",
                "text": "{milestone}: you may send it by {due_date} if ready.",
            }
        ]
    }
    assert ReminderBatch.model_validate(ok, context=context).items[0].proposal_id == "P1"
    bad = {
        "items": [
            {
                "proposal_id": "P1",
                "text": "{milestone} is due on May 26, please send it.",
            }
        ]
    }
    with pytest.raises(ValidationError, match="do not write numbers or dates"):
        ReminderBatch.model_validate(bad, context=context)


def test_unknown_placeholder_rejected() -> None:
    """Unknown placeholder like {bogus} is rejected."""
    with pytest.raises(ValidationError, match=r"unknown placeholder \{bogus\}"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Friendly reminder: {milestone} has an unknown {bogus}.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
            },
        )


def test_stray_brace_rejected() -> None:
    """Stray opening or closing brace is rejected."""
    context = {
        "proposal_ids": ["P1"],
        "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
    }
    with pytest.raises(ValidationError, match="stray"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Friendly reminder: {milestone} is due soon {.",
                    }
                ]
            },
            context=context,
        )
    with pytest.raises(ValidationError, match="stray"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Friendly reminder: {milestone} is due soon }.",
                    }
                ]
            },
            context=context,
        )
    with pytest.raises(ValidationError, match="stray"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Friendly reminder: {{milestone}} is due soon.",
                    }
                ]
            },
            context=context,
        )


def test_missing_milestone_and_title_rejected() -> None:
    """Reminder missing both {milestone} and {title} is rejected."""
    with pytest.raises(ValidationError, match=r"must contain '\{milestone\}' or '\{title\}'"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Friendly reminder that your work is due in {days}.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
            },
        )


def test_placeholder_allowed_for_another_proposal_rejected() -> None:
    """Placeholder valid for P2 but not P1 is rejected on P1."""
    with pytest.raises(ValidationError, match=r"unknown placeholder \{check_in_days\}"):
        ReminderBatch.model_validate(
            {
                "items": [
                    {
                        "proposal_id": "P1",
                        "text": "Friendly reminder: {milestone} check-in is {check_in_days}.",
                    }
                ]
            },
            context={
                "proposal_ids": ["P1"],
                "allowed": {
                    "P1": ["{milestone}", "{title}", "{days}", "{due_date}"],
                    "P2": ["{milestone}", "{title}", "{days}", "{check_in_days}"],
                },
            },
        )


def test_repeated_days_unit_rejected() -> None:
    """{days} days late, {days} day and {days}-days are rejected with the new message."""
    context = {
        "proposal_ids": ["P1"],
        "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
    }
    expected = (
        "P1: {days} already includes the word 'days'; write '{days} late', not '{days} days late'"
    )

    for snippet in ("{days} days late", "{days} day", "{days}-days"):
        with pytest.raises(ValidationError, match=re.escape(expected)):
            ReminderBatch.model_validate(
                {
                    "items": [
                        {
                            "proposal_id": "P1",
                            "text": f"Friendly reminder: {{milestone}} is {snippet}.",
                        }
                    ]
                },
                context=context,
            )


def test_days_late_passes() -> None:
    """{days} late passes validation."""
    context = {
        "proposal_ids": ["P1"],
        "allowed": {"P1": ["{milestone}", "{title}", "{days}", "{due_date}"]},
    }
    batch = ReminderBatch.model_validate(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": "Friendly reminder: {milestone} is {days} late.",
                }
            ]
        },
        context=context,
    )
    assert len(batch.items) == 1
    assert batch.items[0].proposal_id == "P1"
