"""Unit tests for WhyLine and WhyBatch structured output validation."""

import pytest
from pydantic import ValidationError

from app.services.rescue_match import WhyBatch


def test_missing_or_wrong_candidate_ids_raises_error() -> None:
    """Missing or mismatched candidate IDs trigger a validation error."""
    context = {"ids": ["C1", "C2"], "skills": {"C1": ["python"], "C2": ["fastapi"]}}

    # Missing C2
    data_missing = {
        "lines": [{"candidate": "C1", "text": "Solid experience delivering python web services."}]
    }
    with pytest.raises(ValidationError) as exc:
        WhyBatch.model_validate(data_missing, context=context)
    assert "Line candidate IDs must match expected IDs exactly" in str(exc.value)

    # Wrong ID (C3 instead of C2)
    data_wrong = {
        "lines": [
            {"candidate": "C1", "text": "Solid experience delivering python web services."},
            {"candidate": "C3", "text": "Builds high-performance fastapi endpoints."},
        ]
    }
    with pytest.raises(ValidationError) as exc:
        WhyBatch.model_validate(data_wrong, context=context)
    assert "Line candidate IDs must match expected IDs exactly" in str(exc.value)

    # Duplicate candidate ID
    data_dup = {
        "lines": [
            {"candidate": "C1", "text": "Solid experience delivering python web services."},
            {"candidate": "C1", "text": "Second line for the same candidate python."},
        ]
    }
    with pytest.raises(ValidationError) as exc:
        WhyBatch.model_validate(data_dup, context=context)
    assert "Duplicate candidate IDs in lines" in str(exc.value)


def test_text_without_candidate_skill_raises_error() -> None:
    """An explanation line that does not mention any of that candidate's skills fails validation."""
    context = {"ids": ["C1"], "skills": {"C1": ["fastapi", "postgres"]}}

    # Text mentions rust and golang instead of candidate's skills
    data = {
        "lines": [
            {"candidate": "C1", "text": "Great software engineer with expertise in rust systems."}
        ]
    }
    with pytest.raises(ValidationError) as exc:
        WhyBatch.model_validate(data, context=context)
    assert "must mention at least one of its skills" in str(exc.value)


def test_text_containing_digit_raises_error() -> None:
    """An explanation line containing digits fails validation."""
    context = {"ids": ["C1"], "skills": {"C1": ["python"]}}

    data = {
        "lines": [
            {
                "candidate": "C1",
                "text": "Delivers robust python backend code with 3 years history.",
            }
        ]
    }
    with pytest.raises(ValidationError) as exc:
        WhyBatch.model_validate(data, context=context)
    assert "must not contain digits" in str(exc.value)


def test_text_containing_personal_trait_word_raises_error() -> None:
    """An explanation line mentioning banned trait words fails validation."""
    context = {"ids": ["C1"], "skills": {"C1": ["python"]}}

    # Mentions "age" as a standalone word
    data_banned = {
        "lines": [
            {"candidate": "C1", "text": "A mature developer of senior age writing python apps."}
        ]
    }
    with pytest.raises(ValidationError) as exc:
        WhyBatch.model_validate(data_banned, context=context)
    assert "mentions personal trait: age" in str(exc.value)

    # Benign word containing 'age' like 'manage' must be allowed
    data_benign = {
        "lines": [
            {"candidate": "C1", "text": "Skilled engineer who can manage python web services."}
        ]
    }
    batch = WhyBatch.model_validate(data_benign, context=context)
    assert len(batch.lines) == 1


def test_react_native_space_matches_hyphenated_skill() -> None:
    """'react native' with space matches the hyphenated skill 'react-native'."""
    context = {"ids": ["C1"], "skills": {"C1": ["react-native"]}}

    data = {
        "lines": [
            {
                "candidate": "C1",
                "text": "Builds polished cross-platform apps using react native.",
            }
        ]
    }
    batch = WhyBatch.model_validate(data, context=context)
    assert batch.lines[0].candidate == "C1"
    assert "react native" in batch.lines[0].text
