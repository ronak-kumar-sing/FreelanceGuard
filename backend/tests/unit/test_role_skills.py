"""Unit tests for RoleSkills schema enum constraints and validation error naming."""

import pytest
from pydantic import ValidationError

from app.domain.profile import SKILLS
from app.domain.rescue import RoleSkills


def test_valid_skills_pass() -> None:
    """Valid skills from SKILLS list pass validation."""
    role = RoleSkills(skills=["python", "fastapi"])
    assert role.skills == ["python", "fastapi"]

    single = RoleSkills(skills=["logo-design"])
    assert single.skills == ["logo-design"]

    five = RoleSkills(skills=["python", "fastapi", "postgres", "react", "typescript"])
    assert len(five.skills) == 5


def test_unknown_skill_raises_error() -> None:
    """An unknown skill raises a ValidationError."""
    with pytest.raises(ValidationError, match="use only skills from <skill_list>"):
        RoleSkills(skills=["quantum-computing"])


def test_duplicate_skills_raise_error() -> None:
    """Duplicate skills raise a ValidationError."""
    with pytest.raises(ValidationError, match="use only skills from <skill_list>"):
        RoleSkills(skills=["python", "python"])


def test_zero_or_six_skills_raise_error() -> None:
    """Zero or six skills violate length constraints and raise ValidationError."""
    with pytest.raises(ValidationError):
        RoleSkills(skills=[])

    with pytest.raises(ValidationError):
        RoleSkills(skills=["python", "fastapi", "postgres", "react", "typescript", "aws"])


def test_role_skills_json_schema_has_enum_with_40_items() -> None:
    """The JSON schema of RoleSkills defines an enum on skills items with exactly 40 skills."""
    schema = RoleSkills.model_json_schema()
    skills_prop = schema["properties"]["skills"]
    assert skills_prop["type"] == "array"
    assert skills_prop["minItems"] == 1
    assert skills_prop["maxItems"] == 5

    items_schema = skills_prop["items"]
    # items schema contains the Literal enum values
    enum_values = items_schema.get("enum")
    assert enum_values is not None
    assert len(enum_values) == 40
    assert set(enum_values) == SKILLS
    assert enum_values == sorted(SKILLS)


def test_role_skills_error_names_bad_skills() -> None:
    """The validator error lists invalid skills by name in the message."""
    # Single bad skill
    with pytest.raises(ValidationError) as exc_single:
        RoleSkills(skills=["docker"])
    assert "use only skills from <skill_list>; not: docker" in str(exc_single.value)

    # Multiple bad skills
    with pytest.raises(ValidationError) as exc_multi:
        RoleSkills(skills=["docker", "pytest"])
    assert "use only skills from <skill_list>; not: docker, pytest" in str(exc_multi.value)

    # Valid and bad mixed
    with pytest.raises(ValidationError) as exc_mixed:
        RoleSkills(skills=["python", "kubernetes"])
    assert "use only skills from <skill_list>; not: kubernetes" in str(exc_mixed.value)


def test_role_skills_rejects_duplicates() -> None:
    """Duplicate valid skills are rejected with an explicit error."""
    with pytest.raises(ValidationError) as exc:
        RoleSkills(skills=["python", "python"])
    assert "duplicate skills are not allowed" in str(exc.value)
