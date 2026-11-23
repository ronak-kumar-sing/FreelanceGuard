"""Domain models for AI execution runs and telemetry."""

from enum import StrEnum


class AiRunStatus(StrEnum):
    """Execution status of an AI run."""

    OK = "ok"
    INVALID_OUTPUT = "invalid_output"
    UNAVAILABLE = "unavailable"
    INPUT_TOO_LONG = "input_too_long"
