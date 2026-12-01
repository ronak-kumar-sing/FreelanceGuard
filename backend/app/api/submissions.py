"""Submission API endpoints for FreelanceGuard milestones."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile, status

from app.api.deps import CurrentUserId, DbSession, Now
from app.domain.submission import MAX_FILE_BYTES
from app.schemas.api import SubmissionOut
from app.services.file_text import FileRejected
from app.services.submissions import create_submission, list_submissions

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["submissions"])


@router.post(
    "/{deal_id}/milestones/{milestone_id}/submissions",
    status_code=status.HTTP_201_CREATED,
    response_model=SubmissionOut,
)
def create_milestone_submission(
    deal_id: UUID,
    milestone_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    note: Annotated[str | None, Form()] = None,
    links: Annotated[list[str] | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> SubmissionOut:
    """Submit delivered work for a funded or revision milestone."""
    raw_files: list[tuple[str, bytes]] = []
    if files:
        for f in files:
            chunk = f.file.read(MAX_FILE_BYTES + 1)
            if not f.filename and not chunk:
                continue
            if len(chunk) > MAX_FILE_BYTES:
                name = f.filename or "file"
                raise FileRejected(
                    f"File '{name}' exceeds maximum allowed size of {MAX_FILE_BYTES} bytes"
                )
            raw_files.append((f.filename or "file", chunk))

    submission = create_submission(
        session=session,
        deal_id=deal_id,
        milestone_id=milestone_id,
        user_id=current_user,
        note=note,
        links=links or [],
        files=raw_files,
        now=now,
    )
    logger.info(
        "Submission %s created for milestone %s in deal %s",
        submission.id,
        milestone_id,
        deal_id,
    )
    return SubmissionOut.from_row(submission)


@router.get(
    "/{deal_id}/milestones/{milestone_id}/submissions",
    response_model=list[SubmissionOut],
)
def list_milestone_submissions(
    deal_id: UUID,
    milestone_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> list[SubmissionOut]:
    """List submissions for a milestone, newest first (members and admins)."""
    subs = list_submissions(
        session=session,
        deal_id=deal_id,
        milestone_id=milestone_id,
        user_id=current_user,
    )
    return [SubmissionOut.from_row(s) for s in subs]
