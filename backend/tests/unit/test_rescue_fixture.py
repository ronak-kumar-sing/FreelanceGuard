"""Unit tests verifying structure, diversity, and privacy rules of the rescue seed fixture."""

import json
import re
from datetime import date, timedelta
from pathlib import Path

from app.domain.money import Currency
from app.domain.profile import SKILLS, ProfileIn

FIXTURE_PATH = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "rescue" / "profiles.json"
)

TRAIT_WORDS = frozenset(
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


def test_rescue_fixture_conforms_to_design_rules() -> None:
    """Validate 50 profiles, skill coverage, rescue opt-in split, and lack of personal traits."""
    raw_text = FIXTURE_PATH.read_text(encoding="utf-8")

    # No text contains an @ or digit run of 8 or more
    assert "@" not in raw_text, "Found '@' symbol in fixture text"
    assert not re.search(r"\d{8,}", raw_text), "Found run of 8 or more digits in fixture text"

    profiles = json.loads(raw_text)

    # Exactly 50 profiles with unique keys fp01..fp50
    assert len(profiles) == 50
    keys = [p["key"] for p in profiles]
    assert len(set(keys)) == 50
    for idx in range(1, 51):
        assert f"fp{idx:02d}" in keys

    # Exactly 40 open to rescue, 10 not
    open_count = sum(1 for p in profiles if p.get("open_to_rescue") is True)
    not_open_count = sum(1 for p in profiles if p.get("open_to_rescue") is False)
    assert open_count == 40
    assert not_open_count == 10

    # Currencies: both JPY and INR present
    currencies = {p["currency"] for p in profiles}
    assert "JPY" in currencies
    assert "INR" in currencies

    # Japanese and Hindi languages represented
    languages_used = {lang for p in profiles for lang in p["languages"]}
    assert "ja" in languages_used
    assert "hi" in languages_used

    # Every skill used at least once
    skills_used = {skill for p in profiles for skill in p["skills"]}
    assert skills_used == SKILLS

    # At least 5 profiles with near-duplicate skills (e.g. core python/fastapi/postgres/api-design)
    core_skills = {"python", "fastapi", "postgres", "api-design"}
    near_dupes = [p for p in profiles if core_skills.issubset(set(p["skills"]))]
    assert len(near_dupes) >= 5

    # Every profile parses cleanly through ProfileIn and bios contain no trait words
    base_date = date(2026, 12, 1)
    for p in profiles:
        avail_date = base_date + timedelta(days=p["available_in_days"])
        profile_in = ProfileIn(
            headline=p["headline"],
            skills=p["skills"],
            languages=p["languages"],
            currency=Currency(p["currency"]),
            rate_min=p["rate_min"],
            rate_max=p["rate_max"],
            available_from=avail_date,
            hours_per_week=p["hours_per_week"],
            bio=p.get("bio"),
            open_to_rescue=p["open_to_rescue"],
        )
        assert profile_in.rate_max >= profile_in.rate_min

        bio = (p.get("bio") or "").lower()
        for word in TRAIT_WORDS:
            assert word not in bio, f"Banned word '{word}' found in bio of key {p['key']}"
