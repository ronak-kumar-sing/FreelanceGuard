"""Milestone deliverable submission lifecycle service."""

import hashlib
import uuid
from collections.abc import Sequence
from datetime import datetime
from urllib.parse import urlparse
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow, SubmissionFileRow, SubmissionRow
from app.domain.state_machine import Action, Actor
from app.domain.submission import (
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_LINK_CHARS,
    MAX_LINKS,
    MAX_NOTE_CHARS,
    MAX_TOTAL_BYTES,
)
from app.services.contracts import AccessDenied, role_in_deal
from app.services.events import append_event
from app.services.file_text import ExtractResult, FileRejected, extract_text, safe_filename
from app.services.milestones import perform_action


def create_submission(
    session: Session,
    deal_id: UUID,
    milestone_id: UUID,
    *,
    user_id: UUID,
    note: str | None = None,
    links: Sequence[str] | None = None,
    files: Sequence[tuple[str, bytes]] | None = None,
    now: datetime,
) -> SubmissionRow:
    """Create a deliverable submission for a deal milestone."""
    # 1. Lock deal first, then milestone
    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(deal_stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.id == milestone_id, MilestoneRow.deal_id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    milestone_row = session.execute(m_stmt).scalar_one_or_none()
    if milestone_row is None:
        raise LookupError("Milestone not found")

    # 2. Only the deal's freelancer may submit
    role = role_in_deal(session, deal_row, user_id)
    if role is not Actor.FREELANCER:
        raise AccessDenied("Only the freelancer can submit work")

    # 3. Validate note, links, and files before writing anything
    note_cleaned: str | None = None
    if note is not None:
        if len(note) > MAX_NOTE_CHARS:
            raise ValueError(f"Note exceeds maximum length of {MAX_NOTE_CHARS} characters")
        if note.strip():
            note_cleaned = note

    raw_links = list(links) if links is not None else []
    if len(raw_links) > MAX_LINKS:
        raise ValueError(f"Maximum of {MAX_LINKS} links allowed")

    validated_links: list[str] = []
    for link_str in raw_links:
        link_str = link_str.strip()
        if not link_str:
            continue
        if len(link_str) > MAX_LINK_CHARS:
            raise ValueError(f"Link exceeds maximum length of {MAX_LINK_CHARS} characters")
        parsed = urlparse(link_str)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(
                f"Invalid link '{link_str}': must start with http:// or https:// and have a host"
            )
        validated_links.append(link_str)

    raw_files = list(files) if files is not None else []
    if len(raw_files) > MAX_FILES:
        raise FileRejected(f"Maximum of {MAX_FILES} files allowed")

    total_bytes = sum(len(data) for _, data in raw_files)
    if total_bytes > MAX_TOTAL_BYTES:
        raise FileRejected(f"Total file size exceeds {MAX_TOTAL_BYTES} bytes")

    prepared_files: list[tuple[str, bytes, ExtractResult]] = []
    for fname, data in raw_files:
        s_fname = safe_filename(fname)
        if len(data) > MAX_FILE_BYTES:
            raise FileRejected(f"File '{s_fname}' exceeds maximum size of {MAX_FILE_BYTES} bytes")
        if len(data) == 0:
            raise FileRejected(f"File '{s_fname}' is empty")
        extract_res = extract_text(s_fname, data)
        prepared_files.append((s_fname, data, extract_res))

    # 4. Check for completely empty submission
    if note_cleaned is None and not validated_links and not prepared_files:
        raise ValueError("Send a note, a link or a file")

    # 5. Round = highest round + 1
    round_stmt = select(sa.func.coalesce(sa.func.max(SubmissionRow.round), 0)).where(
        SubmissionRow.milestone_id == milestone_id
    )
    highest_round = session.execute(round_stmt).scalar_one()
    current_round = highest_round + 1

    # 6. Insert rows
    submission = SubmissionRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=milestone_id,
        submitted_by_id=user_id,
        round=current_round,
        note=note_cleaned,
        links=validated_links,
        created_at=now,
    )
    session.add(submission)
    session.flush()

    for s_fname, data, extract_res in prepared_files:
        sha256 = hashlib.sha256(data).hexdigest()
        content_type = (
            "application/pdf"
            if extract_res.kind == "pdf"
            else ("text/markdown" if s_fname.lower().endswith(".md") else "text/plain")
        )
        file_row = SubmissionFileRow(
            id=uuid.uuid4(),
            submission_id=submission.id,
            filename=s_fname,
            content_type=content_type,
            size_bytes=len(data),
            sha256=sha256,
            data=data,
            text=extract_res.text,
            text_status=extract_res.status,
            page_count=extract_res.page_count,
        )
        session.add(file_row)
    session.flush()

    # 7. Call perform_action in the same transaction
    perform_action(
        session=session,
        deal_id=deal_id,
        milestone_id=milestone_id,
        action=Action.SUBMIT,
        user_id=user_id,
        now=now,
    )

    # 8. Append audit event
    event_files = [
        {
            "filename": f[0],
            "sha256": hashlib.sha256(f[1]).hexdigest(),
            "size_bytes": len(f[1]),
            "text_status": f[2].status.value,
        }
        for f in prepared_files
    ]
    append_event(
        session,
        deal_id,
        "submission_created",
        {
            "submission_id": str(submission.id),
            "milestone_id": str(milestone_id),
            "round": current_round,
            "files": event_files,
            "links": len(validated_links),
        },
        actor_id=user_id,
    )

    session.refresh(submission, ["files"])
    return submission


def list_submissions(
    session: Session,
    deal_id: UUID,
    milestone_id: UUID,
    user_id: UUID,
) -> list[SubmissionRow]:
    """List submissions for a milestone, newest first (members and admins)."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")
    role_in_deal(session, deal, user_id)

    milestone = session.get(MilestoneRow, milestone_id)
    if milestone is None or milestone.deal_id != deal_id:
        raise LookupError("Milestone not found")

    stmt = (
        select(SubmissionRow)
        .options(selectinload(SubmissionRow.files))
        .where(
            SubmissionRow.deal_id == deal_id,
            SubmissionRow.milestone_id == milestone_id,
        )
        .order_by(SubmissionRow.round.desc(), SubmissionRow.created_at.desc())
    )
    return list(session.execute(stmt).scalars().all())


def get_submission(
    session: Session,
    deal_id: UUID,
    submission_id: UUID,
    user_id: UUID,
) -> SubmissionRow:
    """Retrieve a single submission by ID (members and admins)."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")
    role_in_deal(session, deal, user_id)

    stmt = (
        select(SubmissionRow)
        .options(selectinload(SubmissionRow.files))
        .where(
            SubmissionRow.deal_id == deal_id,
            SubmissionRow.id == submission_id,
        )
    )
    submission = session.execute(stmt).scalar_one_or_none()
    if submission is None:
        raise LookupError("Submission not found")
    return submission
