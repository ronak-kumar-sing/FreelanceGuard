"""Domain models and status enumerations for AI documents."""

from enum import StrEnum


class AiDocumentKind(StrEnum):
    """Kind of AI document."""

    EVIDENCE_PACK = "evidence_pack"
    BREACH_NOTICE = "breach_notice"
    RULEBOOK_CHECK = "rulebook_check"


class AiDocumentStatus(StrEnum):
    """Lifecycle status of an AI document."""

    DRAFT = "draft"
    SENT = "sent"
