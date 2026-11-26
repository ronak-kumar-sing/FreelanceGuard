"""Domain models and enumerations for the AI deal assistant."""

from enum import StrEnum


class AssistantRunStatus(StrEnum):
    """Lifecycle status of an assistant execution run."""

    RUNNING = "running"
    WAITING = "waiting"
    DONE = "done"
    NOTHING_TO_DO = "nothing_to_do"
    FAILED = "failed"
