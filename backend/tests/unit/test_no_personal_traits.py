"""Unit test ensuring freelancer profiles never store personal traits."""

from app.db.models import FreelancerProfileRow
from app.domain.profile import ProfileIn

BANNED_WORDS = frozenset(
    {
        "gender",
        "sex",
        "religion",
        "caste",
        "age",
        "birth",
        "photo",
        "nationality",
        "marital",
        "ethnic",
        "race",
    }
)

# Attributes where benign English substrings like "age" in "languages" are allowed
EXEMPT_SUBSTRINGS = {"languages", "updated_at"}


def test_db_columns_contain_no_personal_traits() -> None:
    """Ensure database columns of FreelancerProfileRow contain no personal trait words."""
    column_names = [col.name for col in FreelancerProfileRow.__table__.columns]

    for name in column_names:
        # Check whole names
        assert name.lower() not in BANNED_WORDS

        # Check underscore-separated parts
        parts = name.lower().split("_")
        for part in parts:
            assert part not in BANNED_WORDS

        # Check substrings with care so languages and updated_at do not trigger false positives
        if name not in EXEMPT_SUBSTRINGS:
            for word in BANNED_WORDS:
                assert word not in name.lower(), f"Banned word '{word}' found in column '{name}'"


def test_profile_in_fields_contain_no_personal_traits() -> None:
    """Ensure fields of ProfileIn contain no personal trait words."""
    field_names = list(ProfileIn.model_fields.keys())

    for name in field_names:
        # Check whole names
        assert name.lower() not in BANNED_WORDS

        # Check underscore-separated parts
        parts = name.lower().split("_")
        for part in parts:
            assert part not in BANNED_WORDS

        # Check substrings with care
        if name not in EXEMPT_SUBSTRINGS:
            for word in BANNED_WORDS:
                assert word not in name.lower(), f"Banned word '{word}' found in field '{name}'"
