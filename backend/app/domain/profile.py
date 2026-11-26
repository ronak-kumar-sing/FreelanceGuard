"""Domain models and validation rules for freelancer profiles."""

from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from app.domain.money import Currency

SKILLS: Final = frozenset(
    {
        "logo-design",
        "brand-identity",
        "illustration",
        "ui-design",
        "ux-research",
        "figma",
        "web-frontend",
        "react",
        "react-native",
        "expo",
        "vue",
        "html-css",
        "typescript",
        "python",
        "django",
        "fastapi",
        "node",
        "postgres",
        "api-design",
        "devops",
        "aws",
        "wordpress",
        "shopify",
        "seo",
        "copywriting",
        "blog-writing",
        "technical-writing",
        "translation-en-ja",
        "translation-en-hi",
        "video-editing",
        "motion-graphics",
        "photography",
        "social-media",
        "data-analysis",
        "machine-learning",
        "qa-testing",
        "mobile-ios",
        "mobile-android",
        "3d-modeling",
        "music-production",
    }
)

LANGUAGES: Final = frozenset({"en", "ja", "hi", "bn", "ta", "te", "mr", "ko", "zh"})


class ProfileIn(BaseModel):
    """Input payload for creating or updating a freelancer profile."""

    headline: str = Field(min_length=1, max_length=120)
    skills: list[str] = Field(min_length=1, max_length=10)
    languages: list[str] = Field(min_length=1, max_length=5)
    currency: Currency
    rate_min: int = Field(gt=0)
    rate_max: int = Field(gt=0)
    available_from: date
    hours_per_week: int = Field(ge=1, le=60)
    bio: str | None = Field(default=None, max_length=1000)
    open_to_rescue: bool = False

    @field_validator("headline")
    @classmethod
    def validate_headline(cls, v: str) -> str:
        """Ensure headline has non-whitespace content."""
        stripped = v.strip()
        if not stripped:
            raise ValueError("Headline cannot be blank")
        return stripped

    @field_validator("skills")
    @classmethod
    def validate_skills(cls, v: list[str]) -> list[str]:
        """Validate skills against SKILLS set with no duplicates."""
        if not (1 <= len(v) <= 10):
            raise ValueError("Skills must contain between 1 and 10 items")
        if len(v) != len(set(v)):
            raise ValueError("Duplicate skills are not allowed")
        for skill in v:
            if skill not in SKILLS:
                raise ValueError(f"Unknown skill: {skill}")
        return v

    @field_validator("languages")
    @classmethod
    def validate_languages(cls, v: list[str]) -> list[str]:
        """Validate languages against LANGUAGES set with no duplicates."""
        if not (1 <= len(v) <= 5):
            raise ValueError("Languages must contain between 1 and 5 items")
        if len(v) != len(set(v)):
            raise ValueError("Duplicate languages are not allowed")
        for lang in v:
            if lang not in LANGUAGES:
                raise ValueError(f"Unknown language: {lang}")
        return v

    @model_validator(mode="after")
    def validate_rate_range(self) -> Self:
        """Ensure rate_max is at least rate_min."""
        if self.rate_max < self.rate_min:
            raise ValueError("rate_max must be greater than or equal to rate_min")
        return self


@dataclass(frozen=True, slots=True)
class TrustFacts:
    """Trust metrics calculated from completed milestone history."""

    completed_milestones: int
    on_time_percent: int | None
    deals_abandoned: int
    status: Literal["new", "has_history"]


def profile_text(profile: ProfileIn | Any) -> str:
    """Build the plain text representation of a profile for embedding.

    Never includes display name, email, or other personal identifiers.
    """
    headline = getattr(profile, "headline", "")
    skills = getattr(profile, "skills", [])
    languages = getattr(profile, "languages", [])
    bio = getattr(profile, "bio", "") or ""

    sorted_skills = ", ".join(sorted(skills))
    sorted_languages = ", ".join(sorted(languages))
    return f"{headline}\nSkills: {sorted_skills}\nLanguages: {sorted_languages}\n{bio}"
