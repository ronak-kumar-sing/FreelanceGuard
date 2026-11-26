"""Unit tests for handover pack privacy checks."""

import pytest

from app.services.handover import assert_no_private_details, name_parts, pseudonymise


def test_catches_email_in_nested_string() -> None:
    """assert_no_private_details catches an email address nested inside content structures."""
    content = {
        "agreed": [
            {
                "position": 1,
                "title": "Clean Title",
                "done_when": ["Nested detail", "Contact at dev@example.com for info"],
            }
        ]
    }
    with pytest.raises(ValueError, match="Content contains private email address") as exc_info:
        assert_no_private_details(content)
    assert "dev@example.com" not in str(exc_info.value)


def test_catches_phone_number_in_nested_string() -> None:
    """assert_no_private_details catches a phone number nested inside content structures."""
    content = {
        "delivered": [
            {
                "position": 1,
                "notes": {"contact_phone": "+1 555-123-4567"},
            }
        ]
    }
    with pytest.raises(ValueError, match="Content contains private phone number") as exc_info:
        assert_no_private_details(content)
    assert "+1 555-123-4567" not in str(exc_info.value)


def test_catches_display_name_in_nested_string() -> None:
    """assert_no_private_details catches a 3+ character display name case-insensitively."""
    content = {
        "summary": [
            {
                "text": "The previous freelancer Asha Client delivered the first part.",
                "refs": ["E1"],
            }
        ]
    }
    with pytest.raises(ValueError, match="Content contains private display name") as exc_info:
        assert_no_private_details(content, display_names=["Asha Client"])
    assert "Asha Client" not in str(exc_info.value)


def test_passes_clean_content() -> None:
    """assert_no_private_details passes clean content containing ISO dates without raising."""
    content = {
        "agreed": [
            {
                "position": 1,
                "title": "Build user dashboard",
                "done_when": ["Wireframes approved", "API endpoints hooked up"],
                "price": 100_000,
                "currency": "JPY",
                "due_date": "2026-12-15",
            }
        ],
        "held_total": 100_000,
        "summary": [
            {
                "text": "The client and previous freelancer agreed on terms.",
                "refs": ["C1"],
            }
        ],
    }
    assert_no_private_details(content, display_names=["Kenji Freelancer", "Alice Smith"])


def test_short_name_is_ignored() -> None:
    """A short display name (2 characters) is ignored by assert_no_private_details."""
    content = {
        "agreed": [
            {
                "position": 1,
                "title": "Website for Bo",
                "done_when": ["Bo approved wireframes"],
            }
        ]
    }
    assert_no_private_details(content, display_names=["Bo"])


def test_pseudonymise_replaces_whole_words_longest_first_and_ignores_partial_words() -> None:
    """pseudonymise replaces whole words in any case, longest name first.

    It ignores partial matches such as "Ravioli".
    """
    labels = {
        "Ravi Okafor": "the previous freelancer",
        "Ravi": "the client",
    }
    text = (
        "Ravi Okafor submitted the work. ravi approved it, while Ravioli was eaten by RAVI OKAFOR."
    )
    result = pseudonymise(text, labels)
    assert result == (
        "the previous freelancer submitted the work. the client approved it, "
        "while Ravioli was eaten by the previous freelancer."
    )


def test_pseudonymise_skips_short_names() -> None:
    """Names shorter than 3 characters are skipped by pseudonymise."""
    labels = {
        "Bo": "the client",
        "Al": "the previous freelancer",
        "Ravi": "the previous freelancer",
    }
    text = "Bo and Al met Ravi."
    result = pseudonymise(text, labels)
    assert result == "Bo and Al met the previous freelancer."


def test_name_parts_cases() -> None:
    """name_parts splits on spaces, hyphens, and dots.

    It skips short parts (< 3 characters) and deduplicates case-insensitively.
    """
    # Spaces
    assert name_parts("Ravi Okafor") == ["Ravi Okafor", "Ravi", "Okafor"]
    # Hyphen
    assert name_parts("Mira Tanabe-Sato") == ["Mira Tanabe-Sato", "Mira", "Tanabe", "Sato"]
    # Dots and spaces
    assert name_parts("Dr. Ravi Okafor") == ["Dr. Ravi Okafor", "Ravi", "Okafor"]
    # Short part like "Al" or "Bo" skipped (< 3 characters)
    assert name_parts("Al Gore") == ["Al Gore", "Gore"]
    assert name_parts("Bo") == []
    # Duplicates case-insensitively while preserving order
    assert name_parts("Ravi ravi") == ["Ravi ravi", "Ravi"]
    assert name_parts("Boutros Boutros-Ghali") == [
        "Boutros Boutros-Ghali",
        "Boutros",
        "Ghali",
    ]
    # Empty string or None
    assert name_parts("") == []
    assert name_parts(None) == []


def test_assert_no_private_details_catches_first_and_last_name_alone() -> None:
    """assert_no_private_details catches a first name alone and a last name alone."""
    content_first = {
        "summary": [
            {
                "text": "The work was submitted by Ravi for review.",
                "refs": ["E1"],
            }
        ]
    }
    with pytest.raises(ValueError, match="Content contains private display name") as exc_info:
        assert_no_private_details(content_first, display_names=["Ravi Okafor"])
    assert "Ravi" not in str(exc_info.value)
    assert "Okafor" not in str(exc_info.value)

    content_last = {
        "summary": [
            {
                "text": "The work was submitted by Okafor for review.",
                "refs": ["E1"],
            }
        ]
    }
    with pytest.raises(ValueError, match="Content contains private display name") as exc_info:
        assert_no_private_details(content_last, display_names=["Ravi Okafor"])
    assert "Ravi" not in str(exc_info.value)
    assert "Okafor" not in str(exc_info.value)


def test_assert_no_private_details_does_not_match_partial_words() -> None:
    """assert_no_private_details matches whole words only, so Ravioli is not a match for Ravi."""
    content = {
        "summary": [
            {
                "text": "The team had Ravioli for lunch.",
                "refs": ["E1"],
            }
        ]
    }
    assert_no_private_details(content, display_names=["Ravi Okafor"])
    assert_no_private_details(content, display_names=["Ravi"])


def test_name_parts_skips_label_words() -> None:
    """name_parts skips words that appear in role labels."""
    assert name_parts("Asha Client") == ["Asha Client", "Asha"]
    assert name_parts("Kenji Freelancer") == ["Kenji Freelancer", "Kenji"]
    assert name_parts("Admin") == []


def test_assert_no_private_details_allows_role_labels_with_test_names() -> None:
    """Role labels like 'the client' and 'an admin' are not flagged as private."""
    content = {
        "summary": [
            {
                "text": "Sent to the client and the previous freelancer by an admin.",
                "refs": [],
            }
        ]
    }
    names = ["Asha Client", "Kenji Freelancer", "Admin"]
    assert_no_private_details(content, display_names=names)

    # With the same names, a text containing "Asha" alone still raises the fixed error
    bad_content = {
        "summary": [
            {
                "text": "Sent to Asha and the previous freelancer by an admin.",
                "refs": [],
            }
        ]
    }
    with pytest.raises(ValueError, match="Content contains private display name") as exc_info:
        assert_no_private_details(bad_content, display_names=names)
    assert "Asha" not in str(exc_info.value)
