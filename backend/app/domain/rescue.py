"""Domain models and validation rules for AI rescue."""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.profile import SKILLS

Skill = Literal[tuple(sorted(SKILLS))]


class RescueStatus(StrEnum):
    """Lifecycle status of a rescue request."""

    DRAFT = "draft"
    MATCHED = "matched"
    CLOSED = "closed"
    CONFIRMED = "confirmed"


class InviteStatus(StrEnum):
    """Lifecycle status of a rescue invite sent to a candidate."""

    INVITED = "invited"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"
    WITHDRAWN = "withdrawn"


class RoleSkills(BaseModel):
    """Skills required for a rescue role."""

    skills: list[Skill] = Field(min_length=1, max_length=5)

    @field_validator("skills", mode="before")
    @classmethod
    def validate_skills(cls, v: Any) -> Any:
        """Validate skills are from SKILLS list and contain no duplicates."""
        if not isinstance(v, list):
            return v
        bad: list[str] = []
        for skill in v:
            if (not isinstance(skill, str) or skill not in SKILLS) and str(skill) not in bad:
                bad.append(str(skill))
        if bad:
            raise ValueError(f"use only skills from <skill_list>; not: {', '.join(bad)}")
        if len(v) != len(set(v)):
            raise ValueError("use only skills from <skill_list>; duplicate skills are not allowed")
        return v
