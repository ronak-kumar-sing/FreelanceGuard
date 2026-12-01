"""Rulebook compliance check generation for FreelanceGuard contracts."""

import logging
import re
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Final
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.features.evidence_pack import strip_inline_refs
from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.db.models import AiDocumentRow, DealVersion, EventRow
from app.db.models import Deal as DealRow
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.contract import deal_from_content
from app.domain.hashing import GENESIS_HASH
from app.domain.rulebook import CheckStatus, RuleCheck, run_rule_checks
from app.services.ai_runs import record_ai_run
from app.services.contracts import role_in_deal
from app.services.events import append_event
from app.services.retrieval import SearchHit
from app.services.rulebook_retrieval import binding_ja_text, retrieve_for_check

logger = logging.getLogger(__name__)

FEATURE: Final = "rulebook_check"
PROMPT_VERSION: Final = "v1"
DISCLAIMER: Final = "FreelanceGuard checks a few required terms. It is not legal advice."
L_REF: Final = r"^L[1-9][0-9]*$"


@dataclass(frozen=True, slots=True)
class LawExcerpt:
    """A unique law chunk excerpt formatted for the LLM prompt."""

    ref: str
    heading: str | None
    document_title: str
    text: str


class CheckExplanation(BaseModel):
    """An AI-generated explanation for a single rule check."""

    check_id: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=300)
    refs: list[Annotated[str, Field(pattern=L_REF)]] = Field(min_length=1, max_length=3)


class RulebookExplanations(BaseModel):
    """Structured output schema for rulebook check explanations."""

    explanations: list[CheckExplanation] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def matches_checks(self, info: ValidationInfo) -> "RulebookExplanations":
        """Validate that explanations match expected check IDs and allowed refs."""
        ctx = info.context or {}
        ids = ctx.get("check_ids")
        if ids is not None:
            got = [e.check_id for e in self.explanations]
            if sorted(got) != sorted(ids):
                raise ValueError(f"write exactly one explanation for each check: {', '.join(ids)}")
        allowed = ctx.get("allowed_refs")
        if allowed is not None:
            for e in self.explanations:
                check_allowed = allowed.get(e.check_id, [])
                bad = sorted(set(e.refs) - set(check_allowed))
                if bad:
                    raise ValueError(
                        f"{e.check_id} may only cite {', '.join(check_allowed)}; "
                        f"not {', '.join(bad)}"
                    )
        return self


def format_checks_and_law(
    checks: Sequence[RuleCheck],
    allowed_refs: Mapping[str, Sequence[str]],
    law_chunks: Sequence[LawExcerpt | Any],
) -> str:
    """Format rule checks and unique law excerpts into XML-fenced user prompt text."""
    checks_lines: list[str] = []
    for c in checks:
        refs_str = ", ".join(allowed_refs.get(c.id, []))
        checks_lines.append(
            f"[{c.id}] {c.title} — status: {c.status.value}\n"
            f"Detail: {c.detail}\n"
            f"Law you may cite for this check: {refs_str}"
        )
    checks_body = "\n\n".join(checks_lines)
    neutralized_checks = re.sub(r"</checks>", "</checks_>", checks_body, flags=re.IGNORECASE)
    fenced_checks = f"<checks>\n{neutralized_checks}\n</checks>"

    law_lines: list[str] = []
    for chunk in law_chunks:
        if isinstance(chunk, dict):
            ref = chunk["ref"]
            heading = chunk.get("heading")
            doc_title = chunk.get("document_title", "")
            text = chunk.get("text", "")
        else:
            ref = getattr(chunk, "ref", "")
            heading = getattr(chunk, "heading", None)
            doc_title = getattr(chunk, "document_title", "")
            text = getattr(chunk, "text", "")
        heading_part = f"{heading} — " if heading else ""
        header = f"[{ref}] {heading_part}{doc_title}"
        text_cut = text[:1200]
        law_lines.append(f"{header}\n{text_cut}")
    law_body = "\n\n".join(law_lines)
    neutralized_law = re.sub(r"</law>", "</law_>", law_body, flags=re.IGNORECASE)
    fenced_law = f"<law>\n{neutralized_law}\n</law>"

    return f"{fenced_checks}\n{fenced_law}"


def create_rulebook_check(
    client: LLMClient,
    embedder: EmbeddingClient,
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    today: date,
    max_input_chars: int = 60_000,
) -> AiDocumentRow:
    """Run rulebook compliance check, retrieve laws, and record AI explanations."""
    deal_row = session.get(DealRow, deal_id)
    if deal_row is None:
        raise LookupError(f"Deal {deal_id} not found")

    role_in_deal(session, deal_row, user_id)

    latest_stmt = (
        select(DealVersion)
        .where(DealVersion.deal_id == deal_id)
        .order_by(DealVersion.number.desc())
        .limit(1)
    )
    latest_version = session.execute(latest_stmt).scalar_one_or_none()
    if latest_version is None:
        raise LookupError(f"No versions found for deal {deal_id}")

    deal = deal_from_content(latest_version.content)
    version_number = latest_version.number

    checks = run_rule_checks(deal)

    chunk_to_ref: dict[UUID, str] = {}
    unique_excerpts: list[LawExcerpt] = []
    allowed_refs: dict[str, list[str]] = {}
    check_hits: dict[str, list[SearchHit]] = {}

    for check in checks:
        hits = retrieve_for_check(session, embedder, check, jurisdiction=deal.country, k=3)
        check_hits[check.id] = hits
        refs_for_check: list[str] = []
        for hit in hits:
            if hit.chunk_id not in chunk_to_ref:
                ref = f"L{len(chunk_to_ref) + 1}"
                chunk_to_ref[hit.chunk_id] = ref
                unique_excerpts.append(
                    LawExcerpt(
                        ref=ref,
                        heading=hit.heading,
                        document_title=hit.document_title,
                        text=hit.text,
                    )
                )
            refs_for_check.append(chunk_to_ref[hit.chunk_id])
        allowed_refs[check.id] = refs_for_check

    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)
    user_prompt = format_checks_and_law(checks, allowed_refs, unique_excerpts)

    check_ids = [c.id for c in checks]
    start_time = time.perf_counter()
    explanations_by_id: dict[str, CheckExplanation] | None = None
    ai_run_id: UUID | None = None

    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=RulebookExplanations,
            max_output_tokens=3000,
            max_input_chars=max_input_chars,
            validation_context={"check_ids": check_ids, "allowed_refs": allowed_refs},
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
            on=today,
            deal_id=deal_id,
            user_id=user_id,
        )
        ai_run_id = ai_run.id
        explanations_by_id = {e.check_id: e for e in result.value.explanations}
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
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        ai_run_id = ai_run.id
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
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        ai_run_id = ai_run.id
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
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        ai_run_id = ai_run.id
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
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        ai_run_id = ai_run.id

    explanations_available = explanations_by_id is not None

    summary = {
        "pass": sum(1 for c in checks if c.status == CheckStatus.PASS),
        "missing": sum(1 for c in checks if c.status == CheckStatus.MISSING),
        "warning": sum(1 for c in checks if c.status == CheckStatus.WARNING),
    }

    checks_content: list[dict[str, Any]] = []
    for check in checks:
        if explanations_by_id is not None and check.id in explanations_by_id:
            exp = explanations_by_id[check.id]
            explanation_text = strip_inline_refs(exp.text)
            explanation_refs = list(exp.refs)
        else:
            explanation_text = None
            explanation_refs = []

        citations: list[dict[str, Any]] = []
        for hit in check_hits.get(check.id, []):
            binding_ja: str | None = None
            if hit.document_slug == "jp-freelance-act-en" and hit.heading:
                ja_text = binding_ja_text(session, hit.heading, doc_slug="jp-freelance-act-ja")
                if ja_text:
                    binding_ja = ja_text[:400]

            citations.append(
                {
                    "ref": chunk_to_ref[hit.chunk_id],
                    "citation_id": hit.citation_id,
                    "document_title": hit.document_title,
                    "heading": hit.heading,
                    "source_note": hit.source_note,
                    "binding_ja": binding_ja,
                }
            )

        checks_content.append(
            {
                "id": check.id,
                "title": check.title,
                "status": check.status.value,
                "detail": check.detail,
                "explanation": explanation_text,
                "refs": explanation_refs,
                "citations": citations,
            }
        )

    content: dict[str, Any] = {
        "country": deal.country.value,
        "version_number": version_number,
        "summary": summary,
        "explanations_available": explanations_available,
        "checks": checks_content,
        "disclaimer": DISCLAIMER,
    }

    last_event_stmt = (
        select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.desc()).limit(1)
    )
    last_event = session.execute(last_event_stmt).scalar_one_or_none()
    chain_head_hash = last_event.hash if last_event is not None else GENESIS_HASH

    doc = AiDocumentRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=None,
        kind=AiDocumentKind.RULEBOOK_CHECK,
        status=AiDocumentStatus.DRAFT,
        content=content,
        chain_head_hash=chain_head_hash,
        ai_run_id=ai_run_id,
        created_by_id=user_id,
        sent_at=None,
    )
    session.add(doc)
    session.flush()

    append_event(
        session,
        deal_id=deal_id,
        event_type="rulebook_check_created",
        payload={
            "document_id": str(doc.id),
            "version_number": version_number,
            "missing": summary["missing"],
            "warning": summary["warning"],
        },
        actor_id=user_id,
    )

    logger.info(
        "Rulebook check %s created for deal %s by user %s (explanations_available=%s)",
        doc.id,
        deal_id,
        user_id,
        explanations_available,
    )
    return doc
