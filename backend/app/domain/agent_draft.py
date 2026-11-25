"""Domain models and enumerations for agent drafts."""

from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DraftKind(StrEnum):
    """Supported types of agent drafts."""

    REMINDER = "reminder"
    CHANGE_REQUEST = "change_request"
    HANDOVER_PACK = "handover_pack"


class DraftStatus(StrEnum):
    """Lifecycle status of an agent draft."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class DraftSource(StrEnum):
    """Originator source of the draft."""

    AGENT = "agent"
    MCP = "mcp"


class ReminderDraftContent(BaseModel):
    """Content payload for a reminder draft."""

    model_config = ConfigDict(extra="forbid")

    to_user_id: UUID
    text: str = Field(min_length=1, max_length=1000)
    edited: bool | None = None

    @field_validator("text")
    @classmethod
    def validate_text_not_empty(cls, v: str) -> str:
        """Ensure reminder text is not blank or whitespace only."""
        if not v.strip():
            raise ValueError("Reminder text cannot be empty or whitespace only")
        return v


class ChangeRequestDraftContent(BaseModel):
    """Content payload for a change request draft."""

    model_config = ConfigDict(extra="forbid")

    milestone_id: UUID
    text: str = Field(min_length=1, max_length=2000)
    edited: bool | None = None

    @field_validator("text")
    @classmethod
    def validate_text_not_empty(cls, v: str) -> str:
        """Ensure change request text is not blank or whitespace only."""
        if not v.strip():
            raise ValueError("Change request text cannot be empty or whitespace only")
        return v


class HandoverPackDraftContent(BaseModel):
    """Content payload for a handover pack draft."""

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    to_user_id: UUID | None = None


# Type aliases for convenience
ReminderContent = ReminderDraftContent
ChangeRequestContent = ChangeRequestDraftContent
HandoverPackContent = HandoverPackDraftContent

CONTENT_MODELS: dict[DraftKind, type[BaseModel]] = {
    DraftKind.REMINDER: ReminderDraftContent,
    DraftKind.CHANGE_REQUEST: ChangeRequestDraftContent,
    DraftKind.HANDOVER_PACK: HandoverPackDraftContent,
}


def validate_draft_content(
    kind: DraftKind | str,
    content: Any,
) -> ReminderDraftContent | ChangeRequestDraftContent | HandoverPackDraftContent:
    """Validate content dictionary against the model corresponding to kind."""
    try:
        kind_enum = DraftKind(kind) if isinstance(kind, str) else kind
    except ValueError:
        raise ValueError(f"Unknown draft kind: {kind}") from None

    model_cls = CONTENT_MODELS.get(kind_enum)
    if model_cls is None:
        raise ValueError(f"No validation model for draft kind: {kind_enum}")

    if not isinstance(content, dict):
        raise ValueError("Draft content must be a dictionary")

    try:
        return model_cls.model_validate(content)
    except Exception as exc:
        raise ValueError(f"Invalid content for {kind_enum.value}: {exc}") from exc
