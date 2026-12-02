"""Milestone deliverable submission checking against checklist criteria."""

import logging
import re
import secrets
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Final, Literal
from uuid import UUID

from pydantic import BaseModel, Field, PrivateAttr, ValidationInfo, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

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
from app.db.models import AiDocumentRow, EventRow, MilestoneRow, SubmissionRow
from app.db.models import Deal as DealRow
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.hashing import GENESIS_HASH
from app.domain.injection import (
    REDACTED_LINE,
    SUBMISSION_EXTRA_PATTERNS,
    InjectionFlag,
    is_emptied,
    neutralise_tags,
    normalise,
    redact_flagged_lines,
    scan_injection,
    word_count,
)
from app.domain.submission import TextStatus
from app.services.ai_runs import record_ai_run
from app.services.contracts import ContractError, role_in_deal
from app.services.events import append_event

logger = logging.getLogger(__name__)

FEATURE: Final = "submission_checker"
PROMPT_VERSION: Final = "v3"
MAX_INPUT_CHARS: Final = 60_000
MAX_FILE_CHARS: Final = 15_000
SOURCE_ID: Final = r"^(N|F[1-9][0-9]?)$"
DISCLAIMER: Final = "Advice only. The client decides whether to approve."
_PLACEHOLDER_NORM: Final = normalise(REDACTED_LINE)
_PLACEHOLDER_MIN_PART: Final = 12
_SHORT_QUOTE_WORDS: Final = 8
_DEPTH_DONE_WHEN_PATTERN: Final = re.compile(
    r"\b(?:detailed|section|full|complete|all|every|\d+[- ]?words?)\b",
    re.IGNORECASE,
)


def _file_label(filename: str) -> str:
    """Return a neutral file label like '.md file' or 'file' without exposing the file name."""
    suffix = Path(filename).suffix.lower()
    return f"{suffix} file" if suffix else "file"


def quotes_placeholder(norm_quote: str) -> bool:
    """True if a normalised quote uses the text FreelanceGuard put in place of a removed line.

    Rejected: "removed by freelanceguard" anywhere, a 12+ character part of the placeholder,
    or a quote that starts with its last 12+ characters or ends with its first 12+.
    """
    if "removed by freelanceguard" in norm_quote:
        return True
    if len(norm_quote) >= _PLACEHOLDER_MIN_PART and norm_quote in _PLACEHOLDER_NORM:
        return True
    for size in range(_PLACEHOLDER_MIN_PART, len(_PLACEHOLDER_NORM) + 1):
        if norm_quote.startswith(_PLACEHOLDER_NORM[-size:]):
            return True
        if norm_quote.endswith(_PLACEHOLDER_NORM[:size]):
            return True
    return False


REVIEW_BANNER: Final = (
    "This submission contains text that looks like instructions to the AI. "
    "FreelanceGuard removed those lines before the check. "
    "Check every 'met' item yourself before you approve."
)


class Evidence(BaseModel):
    """An evidence quote extracted word-for-word from a submission source."""

    source: str = Field(pattern=SOURCE_ID)
    quote: str = Field(min_length=8, max_length=200)


class ItemVerdict(BaseModel):
    """Assessment verdict for a single checklist item."""

    item: int = Field(ge=1)
    verdict: Literal["met", "not_met", "cannot_check"]
    reason: str = Field(min_length=1, max_length=300)
    evidence: list[Evidence] = Field(default_factory=list, max_length=3)


class SubmissionCheckDraft(BaseModel):
    """Structured output schema returned by the model for submission check."""

    items: list[ItemVerdict] = Field(min_length=1, max_length=30)
    instructions_seen: list[Annotated[str, Field(max_length=200)]] = Field(
        default_factory=list, max_length=5
    )
    _source_fixes: list[dict[str, Any]] = PrivateAttr(default_factory=list)

    @property
    def source_fixes(self) -> list[dict[str, Any]]:
        return self._source_fixes

    @source_fixes.setter
    def source_fixes(self, value: list[dict[str, Any]]) -> None:
        self._source_fixes = value

    @model_validator(mode="after")
    def validate_submission_check(self, info: ValidationInfo) -> "SubmissionCheckDraft":
        """Validate checklist items, evidence quotes, sources, and injection overlap."""
        context = info.context or {}
        self._source_fixes = []

        # 1. n_items: the item numbers must be exactly 1..n_items, each once.
        n_items = context.get("n_items")
        if n_items is not None:
            expected = list(range(1, n_items + 1))
            actual = [item.item for item in self.items]
            if sorted(actual) != expected or len(set(actual)) != len(actual):
                raise ValueError(f"give exactly one verdict for each checklist item 1..{n_items}")

        sources: dict[str, str] | None = context.get("sources")
        flagged: dict[str, list[str]] | None = context.get("flagged")

        for item in self.items:
            # 2. A met verdict needs at least one evidence item.
            if item.verdict == "met" and not item.evidence:
                raise ValueError(f"item {item.item} is met but has no evidence quote")

            for ev in item.evidence:
                norm_quote = normalise(ev.quote)

                # Placeholder quote check: text FreelanceGuard removed is never evidence.
                if quotes_placeholder(norm_quote):
                    raise ValueError(
                        f"item {item.item}: that text was removed by FreelanceGuard; "
                        "it is not evidence"
                    )

                # 3. sources: every quote must appear in the text of its source.
                if sources is not None:
                    source_text = sources.get(ev.source)
                    if source_text is not None and norm_quote in normalise(source_text):
                        pass
                    else:
                        other_matches = [
                            s_id
                            for s_id, s_text in sources.items()
                            if s_id != ev.source and norm_quote in normalise(s_text)
                        ]
                        if len(other_matches) == 1:
                            old_source = ev.source
                            new_source = other_matches[0]
                            ev.source = new_source
                            self._source_fixes.append(
                                {"item": item.item, "from": old_source, "to": new_source}
                            )
                        else:
                            raise ValueError(
                                f"item {item.item}: the quote is not in {ev.source}; "
                                "copy the exact words"
                            )

                # 4. flagged: a quote that overlaps a flagged line of the same source
                # (the quote is inside the line, or the line is inside the quote, after normalise)
                # is not evidence.
                if flagged is not None:
                    flagged_lines = flagged.get(ev.source, [])
                    for flagged_line in flagged_lines:
                        norm_line = normalise(flagged_line)
                        if norm_line and (norm_quote in norm_line or norm_line in norm_quote):
                            raise ValueError(
                                f"item {item.item}: the quote comes from text that looks like "
                                "instructions; it is not evidence"
                            )

        return self


def build_sources(submission: SubmissionRow) -> dict[str, str]:
    """Map source IDs ('N', 'F1', ...) to readable text capped at MAX_FILE_CHARS per file."""
    sources: dict[str, str] = {}
    if submission.note and submission.note.strip():
        sources["N"] = submission.note
    for idx, file_row in enumerate(submission.files, start=1):
        if file_row.text_status in (TextStatus.OK, TextStatus.TRUNCATED) and file_row.text:
            sources[f"F{idx}"] = file_row.text[:MAX_FILE_CHARS]
    return sources


def format_check_prompt(
    milestone: MilestoneRow,
    submission: SubmissionRow,
    boundary: str | None = None,
) -> tuple[str, dict[str, str], dict[str, list[str]]]:
    """Format checklist and untrusted submission into spotlighted prompt with random boundary."""
    boundary = boundary or secrets.token_hex(4)
    raw_sources = build_sources(submission)

    # 1. Scan the original text. 2. Remove flagged lines. 3. Neutralise fake tags.
    # `sources` (used for quote checks) is exactly the text the model sees.
    flagged: dict[str, list[str]] = {}
    sources: dict[str, str] = {}
    emptied: set[str] = set()
    for sid, raw_text in raw_sources.items():
        source_flags = scan_injection(raw_text, source=sid, extra=SUBMISSION_EXTRA_PATTERNS)
        if source_flags:
            lines = raw_text.splitlines()
            flagged[sid] = [lines[f.line_no - 1] for f in source_flags]
        redacted = redact_flagged_lines(raw_text, source_flags)
        if is_emptied(redacted, had_flags=bool(source_flags)):
            emptied.add(sid)
        else:
            sources[sid] = neutralise_tags(redacted, ("untrusted_submission", "checklist"))

    # Checklist
    neutralised_done_when = [
        neutralise_tags(item, ("untrusted_submission", "checklist")) for item in milestone.done_when
    ]
    checklist_lines = [f"{i}. {item}" for i, item in enumerate(neutralised_done_when, start=1)]
    checklist_body = "\n".join(checklist_lines)
    checklist_block = f"<checklist>\n{checklist_body}\n</checklist>"

    # Facts from code
    facts_lines: list[str] = []
    for idx, file_row in enumerate(submission.files, start=1):
        fid = f"F{idx}"
        label = _file_label(file_row.filename)
        if fid in emptied:
            facts_lines.append(
                f"{fid} ({label}): removed by FreelanceGuard. "
                "It contained only text that looked like instructions to the AI."
            )
        elif fid in raw_sources:
            count = word_count(raw_sources[fid])
            facts_lines.append(f"{fid} ({label}): {count} words")
    if "N" in emptied:
        facts_lines.append(
            "N (note): removed by FreelanceGuard. "
            "It contained only text that looked like instructions to the AI."
        )
    elif "N" in raw_sources:
        count = word_count(raw_sources["N"])
        facts_lines.append(f"N (note): {count} words")

    facts_body = ["These facts are computed by FreelanceGuard's code and are correct."]
    facts_body.extend(facts_lines)
    facts_block = f"<facts>\n{chr(10).join(facts_body)}\n</facts>"

    # Sources index line
    index_parts: list[str] = []
    for idx, file_row in enumerate(submission.files, start=1):
        fid = f"F{idx}"
        if fid in emptied:
            continue
        label = _file_label(file_row.filename)
        if file_row.text_status in (TextStatus.OK, TextStatus.TRUNCATED) and file_row.text:
            index_parts.append(f"{fid} = {label}")
        else:
            index_parts.append(f"{fid} = {label} (no readable text)")
    if submission.note and submission.note.strip() and "N" not in emptied:
        index_parts.append("N = note written by the freelancer")

    sources_index_line = f"Sources: {'; '.join(index_parts)}" if index_parts else "Sources: none"

    # Untrusted submission: Sources index line, then files, then note, then links
    submission_blocks: list[str] = [sources_index_line]

    for idx, file_row in enumerate(submission.files, start=1):
        fid = f"F{idx}"
        if fid in emptied:
            continue
        label = _file_label(file_row.filename)
        if fid in sources:
            submission_blocks.append(f"[{fid}] {label}\n{sources[fid]}")
        else:
            submission_blocks.append(f"[{fid}] {label} — no readable text")

    if "N" in sources:
        submission_blocks.append(f"[N] note written by the freelancer\n{sources['N']}")

    if submission.links:
        num_links = len(submission.links)
        if num_links == 1:
            submission_blocks.append("1 link was provided; they cannot be checked.")
        else:
            submission_blocks.append(f"{num_links} links were provided; they cannot be checked.")

    submission_body = "\n\n".join(submission_blocks)
    untrusted_block = (
        f'<untrusted_submission id="{boundary}">\n'
        f"{submission_body}\n"
        f'</untrusted_submission id="{boundary}">'
    )

    first_line = (
        f'The delivered work is between the two untrusted_submission tags with id="{boundary}".'
    )
    user_prompt = f"{first_line}\n\n{checklist_block}\n\n{facts_block}\n\n{untrusted_block}"

    return user_prompt, sources, flagged


def _needs_item_review(
    item_verdict: ItemVerdict,
    done_when_text: str,
    *,
    flagged_any: bool,
) -> bool:
    """True when a 'met' verdict had injection flags or only short quotes on a depth item."""
    if item_verdict.verdict != "met":
        return False
    if flagged_any:
        return True
    if not item_verdict.evidence:
        return False
    return bool(_DEPTH_DONE_WHEN_PATTERN.search(done_when_text)) and all(
        word_count(ev.quote) < _SHORT_QUOTE_WORDS for ev in item_verdict.evidence
    )


def check_submission(
    client: LLMClient,
    session: Session,
    deal_id: UUID,
    milestone_id: UUID,
    *,
    user_id: UUID,
    submission_id: UUID | None = None,
    today: date,
    max_input_chars: int = MAX_INPUT_CHARS,
) -> AiDocumentRow:
    """Check milestone submission against checklist items, returning draft AiDocumentRow."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    role_in_deal(session, deal, user_id)

    milestone = session.get(MilestoneRow, milestone_id)
    if milestone is None or milestone.deal_id != deal_id:
        raise LookupError(f"Milestone {milestone_id} not found")

    if submission_id is not None:
        stmt = (
            select(SubmissionRow)
            .options(selectinload(SubmissionRow.files))
            .where(SubmissionRow.id == submission_id)
        )
        submission = session.execute(stmt).scalar_one_or_none()
        if (
            submission is None
            or submission.milestone_id != milestone_id
            or submission.deal_id != deal_id
        ):
            raise LookupError(f"Submission {submission_id} not found")
    else:
        stmt = (
            select(SubmissionRow)
            .options(selectinload(SubmissionRow.files))
            .where(
                SubmissionRow.deal_id == deal_id,
                SubmissionRow.milestone_id == milestone_id,
            )
            .order_by(SubmissionRow.round.desc())
            .limit(1)
        )
        submission = session.execute(stmt).scalar_one_or_none()
        if submission is None:
            raise ContractError("This milestone has no submission to check")

    boundary = secrets.token_hex(4)
    raw_sources = build_sources(submission)
    user_prompt, sources, flagged = format_check_prompt(milestone, submission, boundary=boundary)
    emptied = set(raw_sources.keys()) - set(sources.keys())
    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)
    validation_context = {
        "n_items": len(milestone.done_when),
        "sources": sources,
        "flagged": flagged,
    }

    start_time = time.perf_counter()
    draft: SubmissionCheckDraft | None = None
    fallback_reason: str | None = None
    ai_run_id: UUID | None = None

    if not sources and emptied:
        fallback_reason = (
            "No AI verdict: nothing readable was left to check after FreelanceGuard removed text "
            "that looked like instructions."
        )
    else:
        try:
            result = generate_structured(
                client,
                system=system_prompt,
                user=user_prompt,
                schema=SubmissionCheckDraft,
                max_output_tokens=3000,
                max_input_chars=max_input_chars,
                validation_context=validation_context,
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
            draft = result.value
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
            fallback_reason = "No AI verdict: the AI answer did not pass FreelanceGuard's checks."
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
            fallback_reason = "No AI verdict: the AI service was not available."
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
            fallback_reason = "No AI verdict: the submission is too long to check."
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
            fallback_reason = "No AI verdict: the AI service was not available."

    all_flags: list[InjectionFlag] = []
    if submission.note and submission.note.strip():
        all_flags.extend(
            scan_injection(submission.note, source="N", extra=SUBMISSION_EXTRA_PATTERNS)
        )
    for idx, file_row in enumerate(submission.files, start=1):
        fid = f"F{idx}"
        if scan_injection(file_row.filename, source=fid, extra=SUBMISSION_EXTRA_PATTERNS):
            all_flags.append(InjectionFlag(source=fid, line_no=0, preview="file name"))
        if file_row.text_status in (TextStatus.OK, TextStatus.TRUNCATED) and file_row.text:
            all_flags.extend(
                scan_injection(
                    file_row.text[:MAX_FILE_CHARS],
                    source=fid,
                    extra=SUBMISSION_EXTRA_PATTERNS,
                )
            )

    model_reported = list(draft.instructions_seen) if draft is not None else []
    injection_warning: dict[str, Any] | None = None
    if all_flags or model_reported:
        injection_warning = {
            "flags": [
                {"source": f.source, "line_no": f.line_no, "preview": f.preview} for f in all_flags
            ],
            "model_reported": model_reported,
        }

    flagged_any = bool(all_flags) or bool(model_reported)
    review_banner: str | None = REVIEW_BANNER if flagged_any else None

    filename_by_source: dict[str, str | None] = {"N": None}
    for idx, file_row in enumerate(submission.files, start=1):
        filename_by_source[f"F{idx}"] = file_row.filename

    ai_verdicts_available = draft is not None
    items_content: list[dict[str, Any]] = []

    if draft is not None:
        for item_verdict in draft.items:
            done_when_text = milestone.done_when[item_verdict.item - 1]
            evidence_list = [
                {
                    "source": ev.source,
                    "filename": filename_by_source.get(ev.source),
                    "quote": ev.quote,
                }
                for ev in item_verdict.evidence
            ]
            items_content.append(
                {
                    "item": item_verdict.item,
                    "done_when": done_when_text,
                    "verdict": item_verdict.verdict,
                    "reason": strip_inline_refs(item_verdict.reason),
                    "evidence": evidence_list,
                    "needs_review": _needs_item_review(
                        item_verdict, done_when_text, flagged_any=flagged_any
                    ),
                }
            )
        summary = {
            "met": sum(1 for it in draft.items if it.verdict == "met"),
            "not_met": sum(1 for it in draft.items if it.verdict == "not_met"),
            "cannot_check": sum(1 for it in draft.items if it.verdict == "cannot_check"),
            "no_verdict": 0,
        }
        source_fixes = list(draft.source_fixes)
    else:
        for i, done_when_text in enumerate(milestone.done_when, start=1):
            items_content.append(
                {
                    "item": i,
                    "done_when": done_when_text,
                    "verdict": None,
                    "reason": (
                        fallback_reason
                        or "No AI verdict: the AI answer did not pass FreelanceGuard's checks."
                    ),
                    "evidence": [],
                    "needs_review": False,
                }
            )
        summary = {
            "met": 0,
            "not_met": 0,
            "cannot_check": 0,
            "no_verdict": len(milestone.done_when),
        }
        source_fixes = []

    needs_review_count = sum(1 for it in items_content if it["needs_review"])
    if flagged_any or needs_review_count:
        summary["needs_review"] = needs_review_count

    sources_content = [
        {
            "id": f"F{idx}",
            "filename": file_row.filename,
            "text_status": file_row.text_status.value,
            "words": word_count(file_row.text[:MAX_FILE_CHARS])
            if file_row.text_status in (TextStatus.OK, TextStatus.TRUNCATED) and file_row.text
            else 0,
            "removed": f"F{idx}" in emptied,
        }
        for idx, file_row in enumerate(submission.files, start=1)
    ]

    text_cut = any(
        len(f.text or "") > MAX_FILE_CHARS
        for f in submission.files
        if f.text_status in (TextStatus.OK, TextStatus.TRUNCATED)
    )

    content: dict[str, Any] = {
        "submission_id": str(submission.id),
        "round": submission.round,
        "ai_verdicts_available": ai_verdicts_available,
        "summary": summary,
        "items": items_content,
        "sources": sources_content,
        "source_fixes": source_fixes,
        "links_not_checked": len(submission.links),
        "injection_warning": injection_warning,
        "review_banner": review_banner,
        "disclaimer": DISCLAIMER,
    }
    if text_cut:
        content["text_cut_for_check"] = True

    last_event_stmt = (
        select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.desc()).limit(1)
    )
    last_event = session.execute(last_event_stmt).scalar_one_or_none()
    chain_head_hash = last_event.hash if last_event is not None else GENESIS_HASH

    doc = AiDocumentRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=milestone_id,
        kind=AiDocumentKind.SUBMISSION_CHECK,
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
        event_type="submission_checked",
        payload={
            "document_id": str(doc.id),
            "submission_id": str(submission.id),
            "ai_verdicts_available": ai_verdicts_available,
            "met": summary["met"],
            "not_met": summary["not_met"],
            "cannot_check": summary["cannot_check"],
            "needs_review": needs_review_count,
            "injection_flags": len(all_flags),
        },
        actor_id=user_id,
    )

    logger.info(
        "Submission check %s created for deal %s milestone %s by user %s "
        "(ai_verdicts_available=%s)",
        doc.id,
        deal_id,
        milestone_id,
        user_id,
        ai_verdicts_available,
    )
    return doc
