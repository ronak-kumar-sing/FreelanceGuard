"""Domain models and status enumerations for change requests."""

from enum import StrEnum


class ChangeRequestStatus(StrEnum):
    """Lifecycle status of a change request on a contract milestone."""

    PENDING = "pending"
    ACCEPTED_REVISION = "accepted_revision"
    ACCEPTED_NEW_WORK = "accepted_new_work"
    REJECTED = "rejected"


class ChangeLabel(StrEnum):
    """AI classification of whether a requested change is a revision or new work."""

    REVISION = "revision"
    NEW_WORK = "new_work"
