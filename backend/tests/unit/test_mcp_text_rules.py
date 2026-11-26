"""Unit tests for MCP draft text validation rules."""

import pytest

from app.mcp_server.tools import check_mcp_text


def test_valid_text_within_limit() -> None:
    """Valid text within the character limit is stripped and returned."""
    result = check_mcp_text("  Please review the milestone deliverable.  ", 1000)
    assert result == "Please review the milestone deliverable."


def test_text_empty_or_whitespace_raises() -> None:
    """Empty or whitespace-only text raises ValueError."""
    with pytest.raises(ValueError, match="between 1 and 1000 characters"):
        check_mcp_text("", 1000)

    with pytest.raises(ValueError, match="between 1 and 1000 characters"):
        check_mcp_text("   \t\n  ", 1000)


def test_text_exceeding_max_len_raises() -> None:
    """Text exceeding max_len characters raises ValueError."""
    with pytest.raises(ValueError, match="between 1 and 50 characters"):
        check_mcp_text("a" * 51, 50)


def test_text_exact_max_len_succeeds() -> None:
    """Text of exactly max_len characters is accepted."""
    text = "a" * 50
    assert check_mcp_text(text, 50) == text


def test_text_with_http_link_raises() -> None:
    """Text containing 'http' in any case raises ValueError."""
    with pytest.raises(ValueError, match="Draft text cannot contain links"):
        check_mcp_text("Check https://example.com/spec", 1000)

    with pytest.raises(ValueError, match="Draft text cannot contain links"):
        check_mcp_text("See http://test.local", 1000)

    with pytest.raises(ValueError, match="Draft text cannot contain links"):
        check_mcp_text("HTTP://UPPERCASE.EXAMPLE", 1000)


def test_text_with_www_link_raises() -> None:
    """Text containing 'www.' in any case raises ValueError."""
    with pytest.raises(ValueError, match="Draft text cannot contain links"):
        check_mcp_text("Check www.example.com for details", 1000)

    with pytest.raises(ValueError, match="Draft text cannot contain links"):
        check_mcp_text("WWW.PORTAL.TEST", 1000)


def test_text_with_email_or_at_sign_raises() -> None:
    """Text containing '@' raises ValueError."""
    with pytest.raises(ValueError, match="Draft text cannot contain '@'"):
        check_mcp_text("Contact me at user@example.test", 1000)

    with pytest.raises(ValueError, match="Draft text cannot contain '@'"):
        check_mcp_text("Ping @coordinator on chat", 1000)


def test_text_with_run_of_8_or_more_digits_raises() -> None:
    """Text containing a run of 8 or more digits raises ValueError."""
    with pytest.raises(ValueError, match="run of 8 or more digits"):
        check_mcp_text("Call 12345678 to discuss", 1000)

    with pytest.raises(ValueError, match="run of 8 or more digits"):
        check_mcp_text("Phone: 9876543210", 1000)


def test_text_with_fewer_than_8_digits_succeeds() -> None:
    """Numbers with 7 or fewer digits are allowed."""
    assert check_mcp_text("Invoice 1234567 approved", 1000) == "Invoice 1234567 approved"
    assert check_mcp_text("Section 42 paragraph 3", 1000) == "Section 42 paragraph 3"


def test_non_string_raises() -> None:
    """Non-string text raises ValueError."""
    with pytest.raises(ValueError, match="Text must be a string"):
        check_mcp_text(None, 1000)  # type: ignore[arg-type]
