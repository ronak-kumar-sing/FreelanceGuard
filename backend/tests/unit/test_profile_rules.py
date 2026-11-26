"""Unit tests for freelancer profile validation rules and embedding text format."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.domain.money import Currency
from app.domain.profile import ProfileIn, profile_text


def _valid_profile_data(**overrides: object) -> dict:
    """Return a dictionary of valid profile data for testing."""
    base = {
        "headline": "Full-Stack Python Engineer",
        "skills": ["python", "fastapi", "postgres"],
        "languages": ["en", "ja"],
        "currency": Currency.JPY,
        "rate_min": 50000,
        "rate_max": 80000,
        "available_from": date(2026, 12, 1),
        "hours_per_week": 40,
        "bio": "Experienced developer building backend services.",
        "open_to_rescue": True,
    }
    base.update(overrides)
    return base


def test_valid_profile_passes() -> None:
    """Valid profile input payload constructs successfully."""
    data = _valid_profile_data()
    profile = ProfileIn(**data)
    assert profile.headline == "Full-Stack Python Engineer"
    assert profile.rate_max == 80000


def test_unknown_skill_rejected() -> None:
    """ProfileIn rejects skills not in the fixed SKILLS set."""
    data = _valid_profile_data(skills=["python", "unknown-super-skill"])
    with pytest.raises(ValidationError, match="Unknown skill"):
        ProfileIn(**data)


def test_unknown_language_rejected() -> None:
    """ProfileIn rejects languages not in the fixed LANGUAGES set."""
    data = _valid_profile_data(languages=["en", "xx"])
    with pytest.raises(ValidationError, match="Unknown language"):
        ProfileIn(**data)


def test_duplicate_skills_rejected() -> None:
    """ProfileIn rejects duplicate skill entries."""
    data = _valid_profile_data(skills=["python", "fastapi", "python"])
    with pytest.raises(ValidationError, match="Duplicate skills are not allowed"):
        ProfileIn(**data)


def test_rate_max_less_than_rate_min_rejected() -> None:
    """ProfileIn rejects rate_max strictly less than rate_min."""
    data = _valid_profile_data(rate_min=100000, rate_max=99999)
    with pytest.raises(ValidationError, match="rate_max must be greater than or equal to rate_min"):
        ProfileIn(**data)


def test_zero_hours_rejected() -> None:
    """ProfileIn rejects 0 hours per week."""
    data = _valid_profile_data(hours_per_week=0)
    with pytest.raises(ValidationError):
        ProfileIn(**data)


def test_sixty_one_hours_rejected() -> None:
    """ProfileIn rejects 61 hours per week."""
    data = _valid_profile_data(hours_per_week=61)
    with pytest.raises(ValidationError):
        ProfileIn(**data)


def test_bio_of_1001_characters_rejected() -> None:
    """ProfileIn rejects bio strings longer than 1000 characters."""
    data = _valid_profile_data(bio="a" * 1001)
    with pytest.raises(ValidationError):
        ProfileIn(**data)


def test_profile_text_has_no_name_or_email() -> None:
    """Profile text for embedding never includes display name, email, or user identifiers."""
    data = _valid_profile_data(
        headline="Senior Systems Architect",
        skills=["postgres", "fastapi", "python"],
        languages=["ja", "en"],
        bio="Specializes in distributed databases.",
    )
    profile = ProfileIn(**data)
    text = profile_text(profile)

    assert "Senior Systems Architect" in text
    assert "Skills: fastapi, postgres, python" in text
    assert "Languages: en, ja" in text
    assert "Specializes in distributed databases." in text

    # Verify no personal name or email patterns
    assert "@" not in text
    assert "Test Freelancer" not in text
    assert "example.test" not in text
