"""Domain constants, types, and limits for milestone submissions."""

from enum import StrEnum

# Submission limits
MAX_FILES: int = 5
MAX_FILE_BYTES: int = 5 * 1024 * 1024  # 5 MB
MAX_TOTAL_BYTES: int = 15 * 1024 * 1024  # 15 MB
MAX_PDF_PAGES: int = 100
MAX_TEXT_CHARS: int = 100_000
MAX_LINKS: int = 10
MAX_LINK_CHARS: int = 500
MAX_NOTE_CHARS: int = 5_000


class TextStatus(StrEnum):
    """Text extraction status for a submitted file."""

    OK = "ok"
    NO_TEXT = "no_text"
    TRUNCATED = "truncated"
    UNREADABLE = "unreadable"
