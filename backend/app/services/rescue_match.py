"""Candidate retrieval, ranking, and explanation service for AI rescue."""

import logging
import re
import secrets
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final, Self
from uuid import UUID

import sqlalchemy as sa
from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.db.models import Deal as DealRow
from app.db.models import FreelancerProfileRow, RescueRequestRow
from app.domain.ai_run import AiRunStatus
from app.domain.injection import (
    neutralise_tags,
    redact_flagged_lines,
    scan_injection,
)
from app.domain.money import Currency
from app.domain.profile import TrustFacts
from app.domain.rescue import RescueStatus
from app.services.ai_runs import record_ai_run
from app.services.contracts import AccessDenied, ContractError
from app.services.events import append_event
from app.services.profiles import trust_facts

logger = logging.getLogger(__name__)

FEATURE: Final = "rescue_match"
PROMPT_VERSION: Final = "v1"

TRAIT_WORDS: Final = frozenset(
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


def _to_date(val: date | datetime | str) -> date:
    """Extract a date object from date, datetime, or ISO string."""
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val)[:10])


@dataclass(frozen=True, slots=True)
class Candidate:
    """Candidate freelancer for rescue matching."""

    user_id: UUID
    headline: str
    skills: list[str]
    languages: list[str]
    rate_min: int
    rate_max: int
    available_from: date
    hours_per_week: int
    distance: float
    trust: TrustFacts


@dataclass(frozen=True, slots=True)
class Ranked:
    """A scored and ranked rescue candidate with component breakdown."""

    candidate: Candidate
    score: float
    similarity: float
    overlap: float
    trust: float


class WhyLine(BaseModel):
    """Fit explanation line for a single candidate."""

    candidate: str = Field(pattern=r"^C[1-5]$")
    text: str = Field(min_length=10, max_length=160)


class WhyBatch(BaseModel):
    """Batch of candidate fit explanation lines."""

    lines: list[WhyLine] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def validate_why_lines(self, info: ValidationInfo) -> Self:
        """Validate candidate IDs, skill mentions, lack of digits, and absence of trait words."""
        context = info.context or {}
        expected_ids = context.get("ids")
        candidate_skills = context.get("skills", {})

        line_ids = [line.candidate for line in self.lines]

        # The ids are exactly the candidate ids, each once
        if len(line_ids) != len(set(line_ids)):
            raise ValueError("Duplicate candidate IDs in lines")

        if expected_ids is not None:
            if set(line_ids) != set(expected_ids) or len(line_ids) != len(expected_ids):
                raise ValueError("Line candidate IDs must match expected IDs exactly")

        for line in self.lines:
            # No digits
            if re.search(r"\d", line.text):
                raise ValueError(f"Text for {line.candidate} must not contain digits")

            # None of the trait words from test_no_personal_traits.py, matched whole word
            for word in TRAIT_WORDS:
                if re.search(rf"\b{word}\b", line.text, re.IGNORECASE):
                    raise ValueError(f"Text for {line.candidate} mentions personal trait: {word}")

            # Each text mentions at least one of that candidate's skills,
            # matched case-insensitively, with a hyphen also allowed to be a space
            skills = candidate_skills.get(line.candidate, [])
            if skills:
                matched_skill = False
                for skill in skills:
                    pattern = r"\b" + re.escape(skill).replace(r"\-", r"[- ]") + r"\b"
                    if re.search(pattern, line.text, re.IGNORECASE):
                        matched_skill = True
                        break
                if not matched_skill:
                    raise ValueError(
                        f"Text for {line.candidate} must mention at least one of its skills"
                    )

        return self


def find_candidates(
    session: Session,
    embedder: EmbeddingClient,
    role: dict[str, Any],
    *,
    exclude_user_ids: Collection[UUID] | None = None,
    today: date | datetime,
    limit: int = 20,
) -> list[Candidate]:
    """Retrieve candidate freelancers matching hard filters ordered by vector distance."""
    today_date = _to_date(today)
    deadline_date = _to_date(role.get("deadline", today_date + timedelta(days=7)))
    available_cutoff = deadline_date - timedelta(days=3)

    role_skills = role.get("skills", [])
    skills_line = "Skills needed: " + ", ".join(role_skills)

    work_lines: list[str] = []
    for m in role.get("milestones", []):
        work_lines.append(m.get("title", ""))
        for dw in m.get("done_when", []):
            work_lines.append(dw)
    raw_work = "\n".join(w for w in work_lines if w)
    flags = scan_injection(raw_work, source="untrusted_work")
    flagged_nos = {f.line_no for f in flags}
    unflagged_work = "\n".join(
        line for idx, line in enumerate(raw_work.splitlines(), start=1) if idx not in flagged_nos
    )
    query_text = f"{skills_line}\nWork: {unflagged_work}"

    query_vec = embedder.embed([query_text])[0]
    dist_col = FreelancerProfileRow.embedding.cosine_distance(query_vec).label("distance")

    currency_val = role.get("currency")
    if isinstance(currency_val, str):
        currency_obj = Currency(currency_val)
    else:
        currency_obj = currency_val

    stmt = select(FreelancerProfileRow, dist_col).where(
        FreelancerProfileRow.open_to_rescue.is_(True),
        FreelancerProfileRow.currency == currency_obj,
        FreelancerProfileRow.embedding.isnot(None),
        FreelancerProfileRow.embedding_model == embedder.model,
        FreelancerProfileRow.available_from <= available_cutoff,
        FreelancerProfileRow.rate_min <= role.get("budget_left", 0),
    )

    if exclude_user_ids:
        stmt = stmt.where(FreelancerProfileRow.user_id.notin_(list(exclude_user_ids)))

    if role_skills:
        stmt = stmt.where(
            FreelancerProfileRow.skills.has_any(sa.cast(list(role_skills), ARRAY(sa.Text)))
        )

    stmt = stmt.order_by(dist_col).limit(limit)
    rows = list(session.execute(stmt).all())

    role_skills_set = set(role_skills)
    candidates: list[Candidate] = []
    for profile, dist in rows:
        if role_skills_set and not any(s in role_skills_set for s in profile.skills):
            continue
        tf = trust_facts(session, user_id=profile.user_id)
        candidates.append(
            Candidate(
                user_id=profile.user_id,
                headline=profile.headline,
                skills=list(profile.skills),
                languages=list(profile.languages),
                rate_min=profile.rate_min,
                rate_max=profile.rate_max,
                available_from=profile.available_from,
                hours_per_week=profile.hours_per_week,
                distance=float(dist),
                trust=tf,
            )
        )
    return candidates


def rank(candidates: Sequence[Candidate], role: dict[str, Any]) -> list[Ranked]:
    """Score candidates by similarity, overlap, and trust, returning the top 5."""
    role_skills = role.get("skills", [])
    role_skills_set = set(role_skills)

    ranked: list[Ranked] = []
    for c in candidates:
        similarity = round(max(0.0, min(1.0, 1.0 - c.distance)), 4)
        overlap = (
            round(len(role_skills_set & set(c.skills)) / len(role_skills_set), 4)
            if role_skills_set
            else 0.0
        )
        if c.trust.status == "new":
            base_trust = 0.5
        else:
            on_time = c.trust.on_time_percent if c.trust.on_time_percent is not None else 50
            base_trust = on_time / 100.0

        trust = round(base_trust * (0.5**c.trust.deals_abandoned), 4)
        score = round(0.55 * similarity + 0.30 * overlap + 0.15 * trust, 4)

        ranked.append(
            Ranked(
                candidate=c,
                score=score,
                similarity=similarity,
                overlap=overlap,
                trust=trust,
            )
        )

    # Sort by score descending; break ties by higher overlap, then by user_id
    ranked.sort(key=lambda r: (-r.score, -r.overlap, r.candidate.user_id))
    return ranked[:5]


def explain_candidates(
    client: LLMClient,
    session: Session,
    role: dict[str, Any],
    ranked: list[Ranked],
    *,
    deal_id: UUID,
    user_id: UUID,
    today: date | datetime,
) -> tuple[dict[str, str], str, UUID | None]:
    """Generate one-line fit explanations for ranked candidates using LLM with code fallback."""
    if not ranked:
        return {}, "none", None

    today_date = _to_date(today)
    cid_map = {f"C{idx}": r for idx, r in enumerate(ranked, start=1)}
    candidate_ids = list(cid_map.keys())
    candidate_skills = {cid: r.candidate.skills for cid, r in cid_map.items()}

    boundary = secrets.token_hex(4)
    first_line = f'The candidate headlines are in the candidates block with id="{boundary}".'
    role_block = (
        f"<role>\n"
        f"Skills needed: {', '.join(role.get('skills', []))}\n"
        f"Milestones left: {len(role.get('milestones', []))}\n"
        f"</role>"
    )

    cand_lines: list[str] = []
    for cid, r in cid_map.items():
        c = r.candidate
        flags = scan_injection(c.headline, source="headline")
        redacted = redact_flagged_lines(c.headline, flags)
        cleaned = neutralise_tags(redacted, ("candidates", "role"))
        cleaned_single = " ".join(cleaned.splitlines())
        skills_str = ", ".join(c.skills)
        if c.trust.status == "new":
            trust_str = "new"
        else:
            on_time = c.trust.on_time_percent if c.trust.on_time_percent is not None else 50
            trust_str = (
                f"{c.trust.completed_milestones} milestones done, "
                f"on time {on_time}%, {c.trust.deals_abandoned} abandoned"
            )
        cand_lines.append(
            f'{cid}: headline_untrusted="{cleaned_single}"; '
            f"skills: {skills_str}; trust: {trust_str}"
        )

    candidates_block = (
        f'<candidates id="{boundary}">\n'
        + "\n".join(cand_lines)
        + f'\n</candidates id="{boundary}">'
    )
    user_prompt = f"{first_line}\n\n{role_block}\n\n{candidates_block}"
    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)
    context = {"ids": candidate_ids, "skills": candidate_skills}

    start_time = time.perf_counter()
    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=WhyBatch,
            max_output_tokens=600,
            max_input_chars=60_000,
            validation_context=context,
        )
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=result.provider,
            model=result.model,
            status=AiRunStatus.OK,
            attempts=result.attempts,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            thought_tokens=result.usage.thought_tokens,
            latency_ms=result.latency_ms,
            on=today_date,
            deal_id=deal_id,
            user_id=user_id,
        )
        why_dict = {line.candidate: line.text for line in result.value.lines}
        return why_dict, "ai", ai_run.id
    except LLMOutputInvalid as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.INVALID_OUTPUT,
            attempts=err.attempts,
            input_tokens=err.usage.input_tokens,
            output_tokens=err.usage.output_tokens,
            thought_tokens=err.usage.thought_tokens,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
    except LLMUnavailable as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
    except LLMInputTooLong as err:
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.INPUT_TOO_LONG,
            attempts=0,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=0,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
    except LLMError as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )

    # Code fallback
    why_dict = {}
    for cid, r in cid_map.items():
        common = [s for s in role.get("skills", []) if s in r.candidate.skills]
        why_dict[cid] = "Matches the needed skills: " + ", ".join(common)
    return why_dict, "code", ai_run.id


def run_match(
    client: LLMClient,
    embedder: EmbeddingClient,
    session: Session,
    deal_id: UUID,
    rescue_id: UUID,
    *,
    user_id: UUID,
    today: date | datetime,
) -> RescueRequestRow:
    """Find, rank, and explain candidate freelancers to rescue unfinished work in a deal."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    if user_id != deal.client_id:
        raise AccessDenied("Only the client can match")

    rescue = session.get(RescueRequestRow, rescue_id)
    if rescue is None or rescue.deal_id != deal_id:
        raise LookupError(f"Rescue request {rescue_id} not found")

    if rescue.status not in (RescueStatus.DRAFT, RescueStatus.MATCHED):
        raise ContractError("Rescue request must be in draft or matched status")

    role_skills = rescue.role.get("skills", [])
    if not role_skills:
        raise ContractError("Choose at least one skill before matching")

    exclude_user_ids = {deal.client_id, deal.freelancer_id}
    candidates = find_candidates(
        session,
        embedder,
        rescue.role,
        exclude_user_ids=exclude_user_ids,
        today=today,
        limit=20,
    )
    ranked = rank(candidates, rescue.role)

    role = dict(rescue.role)
    if not ranked:
        role["note"] = "No open freelancer matches yet. Try fewer or different skills."
        rescue.role = role
        rescue.candidates = []
        rescue.status = RescueStatus.MATCHED
        rescue.updated_at = datetime.now(UTC)
        session.flush()

        append_event(
            session,
            deal_id=deal_id,
            event_type="rescue_matched",
            payload={
                "rescue_id": str(rescue.id),
                "candidates": 0,
                "why_source": "none",
            },
            actor_id=user_id,
        )
        return rescue

    role.pop("note", None)
    rescue.role = role

    why_texts, why_source, ai_run_id = explain_candidates(
        client,
        session,
        rescue.role,
        ranked,
        deal_id=deal_id,
        user_id=user_id,
        today=today,
    )

    stored_candidates: list[dict[str, Any]] = []
    for idx, r in enumerate(ranked, start=1):
        cid = f"C{idx}"
        c = r.candidate
        stored_candidates.append(
            {
                "rank": idx,
                "user_id": str(c.user_id),
                "headline": c.headline,
                "skills": list(c.skills),
                "languages": list(c.languages),
                "rate_min": c.rate_min,
                "rate_max": c.rate_max,
                "available_from": c.available_from.isoformat()
                if isinstance(c.available_from, (date, datetime))
                else str(c.available_from),
                "hours_per_week": c.hours_per_week,
                "trust": {
                    "completed_milestones": c.trust.completed_milestones,
                    "on_time_percent": c.trust.on_time_percent,
                    "deals_abandoned": c.trust.deals_abandoned,
                    "status": c.trust.status,
                },
                "score": r.score,
                "parts": {
                    "similarity": r.similarity,
                    "overlap": r.overlap,
                    "trust": r.trust,
                },
                "why": why_texts.get(cid, ""),
                "why_source": why_source,
            }
        )

    rescue.candidates = stored_candidates
    rescue.status = RescueStatus.MATCHED
    rescue.ai_run_id = ai_run_id
    rescue.updated_at = datetime.now(UTC)
    session.flush()

    append_event(
        session,
        deal_id=deal_id,
        event_type="rescue_matched",
        payload={
            "rescue_id": str(rescue.id),
            "candidates": len(stored_candidates),
            "why_source": why_source,
        },
        actor_id=user_id,
    )

    return rescue
