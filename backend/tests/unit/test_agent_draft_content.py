"""Unit tests for agent draft content validation and models."""

import uuid

import pytest

from app.domain.agent_draft import (
    ChangeRequestDraftContent,
    DraftKind,
    HandoverPackDraftContent,
    ReminderDraftContent,
    validate_draft_content,
)


def test_reminder_content_valid() -> None:
    """Valid reminder content passes validation."""
    to_user = uuid.uuid4()
    content = {"to_user_id": to_user, "text": "Please check the draft contract"}
    validated = validate_draft_content(DraftKind.REMINDER, content)
    assert isinstance(validated, ReminderDraftContent)
    assert validated.to_user_id == to_user
    assert validated.text == "Please check the draft contract"
    assert validated.edited is None

    # Test max length text (1000 characters)
    max_text_content = {"to_user_id": str(to_user), "text": "a" * 1000}
    validated_max = validate_draft_content("reminder", max_text_content)
    assert len(validated_max.text) == 1000


def test_reminder_content_invalid_empty_text() -> None:
    """Empty or whitespace-only reminder text is rejected."""
    to_user = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.REMINDER, {"to_user_id": to_user, "text": ""})

    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.REMINDER, {"to_user_id": to_user, "text": "   "})


def test_reminder_content_invalid_too_long() -> None:
    """Reminder text exceeding 1000 characters is rejected."""
    to_user = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.REMINDER, {"to_user_id": to_user, "text": "a" * 1001})


def test_reminder_content_missing_fields() -> None:
    """Missing to_user_id or text in reminder is rejected."""
    to_user = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.REMINDER, {"text": "Missing recipient"})

    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.REMINDER, {"to_user_id": to_user})


def test_reminder_content_extra_field_rejected() -> None:
    """Unknown fields in reminder content are rejected."""
    to_user = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(
            DraftKind.REMINDER,
            {"to_user_id": to_user, "text": "Hello", "extra_field": "forbidden"},
        )


def test_change_request_content_valid() -> None:
    """Valid change request content passes validation."""
    m_id = uuid.uuid4()
    content = {"milestone_id": m_id, "text": "Adjust delivery timeline by 2 days"}
    validated = validate_draft_content(DraftKind.CHANGE_REQUEST, content)
    assert isinstance(validated, ChangeRequestDraftContent)
    assert validated.milestone_id == m_id
    assert validated.text == "Adjust delivery timeline by 2 days"
    assert validated.edited is None

    # Test max length text (2000 characters)
    max_text_content = {"milestone_id": str(m_id), "text": "a" * 2000}
    validated_max = validate_draft_content("change_request", max_text_content)
    assert len(validated_max.text) == 2000


def test_change_request_content_invalid_empty_text() -> None:
    """Empty or whitespace-only change request text is rejected."""
    m_id = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.CHANGE_REQUEST, {"milestone_id": m_id, "text": ""})

    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.CHANGE_REQUEST, {"milestone_id": m_id, "text": "   "})


def test_change_request_content_invalid_too_long() -> None:
    """Change request text exceeding 2000 characters is rejected."""
    m_id = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(
            DraftKind.CHANGE_REQUEST,
            {"milestone_id": m_id, "text": "a" * 2001},
        )


def test_change_request_content_missing_fields() -> None:
    """Missing milestone_id or text in change request is rejected."""
    m_id = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.CHANGE_REQUEST, {"text": "Missing milestone"})

    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.CHANGE_REQUEST, {"milestone_id": m_id})


def test_change_request_content_extra_field_rejected() -> None:
    """Unknown fields in change request content are rejected."""
    m_id = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(
            DraftKind.CHANGE_REQUEST,
            {"milestone_id": m_id, "text": "Changes", "extra_field": "forbidden"},
        )


def test_handover_pack_content_valid() -> None:
    """Valid handover pack content passes validation."""
    doc_id = uuid.uuid4()
    to_user = uuid.uuid4()

    # With to_user_id set
    validated = validate_draft_content(
        DraftKind.HANDOVER_PACK,
        {"document_id": doc_id, "to_user_id": to_user},
    )
    assert isinstance(validated, HandoverPackDraftContent)
    assert validated.document_id == doc_id
    assert validated.to_user_id == to_user

    # With to_user_id is None
    validated_none = validate_draft_content(
        DraftKind.HANDOVER_PACK,
        {"document_id": str(doc_id), "to_user_id": None},
    )
    assert validated_none.to_user_id is None

    # With to_user_id omitted
    validated_omitted = validate_draft_content(
        DraftKind.HANDOVER_PACK,
        {"document_id": str(doc_id)},
    )
    assert validated_omitted.to_user_id is None


def test_handover_pack_content_missing_fields() -> None:
    """Missing document_id in handover pack is rejected."""
    to_user = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(DraftKind.HANDOVER_PACK, {"to_user_id": to_user})


def test_handover_pack_content_invalid_type() -> None:
    """Invalid UUID format in handover pack is rejected."""
    with pytest.raises(ValueError):
        validate_draft_content(
            DraftKind.HANDOVER_PACK,
            {"document_id": "not-a-valid-uuid"},
        )


def test_handover_pack_content_extra_field_rejected() -> None:
    """Unknown fields in handover pack content are rejected."""
    doc_id = uuid.uuid4()
    with pytest.raises(ValueError):
        validate_draft_content(
            DraftKind.HANDOVER_PACK,
            {"document_id": doc_id, "extra": "invalid"},
        )


def test_validate_draft_content_invalid_kind_or_payload() -> None:
    """Invalid draft kind or non-dict content raises ValueError."""
    with pytest.raises(ValueError, match="Unknown draft kind"):
        validate_draft_content("unknown_kind", {"text": "hello"})

    with pytest.raises(ValueError, match="Draft content must be a dictionary"):
        validate_draft_content(DraftKind.REMINDER, "not-a-dict")
