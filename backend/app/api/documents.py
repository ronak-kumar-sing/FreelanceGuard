"""AI document endpoints for FreelanceGuard (evidence packs and breach notices)."""

import logging
from uuid import UUID

from fastapi import APIRouter, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.ai.features.breach_notice import create_breach_notice
from app.ai.features.evidence_pack import create_evidence_pack
from app.ai.features.handover_pack import create_handover_pack
from app.ai.features.rulebook_check import create_rulebook_check
from app.ai.features.submission_checker import check_submission
from app.ai.llm_client import (
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
)
from app.api.deps import LLM, AiAllowed, CurrentUserId, DbSession, Embedder, Now
from app.db.models import AiDocumentRow
from app.db.models import Deal as DealRow
from app.schemas.api import AiDocumentOut, EvidencePackIn, SubmissionCheckIn
from app.services.breach import send_document
from app.services.contracts import role_in_deal

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["documents"])


@router.post(
    "/{deal_id}/rulebook-check",
    status_code=status.HTTP_201_CREATED,
    response_model=AiDocumentOut,
    responses={
        403: {"description": "Access denied"},
        404: {"description": "Deal not found"},
    },
)
def run_rulebook_check(
    deal_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
    embedder: Embedder,
) -> AiDocumentOut:
    """Run rulebook compliance check on a deal."""
    doc = create_rulebook_check(
        client=llm,
        embedder=embedder,
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        today=now.date(),
    )
    logger.info("Rulebook check %s returned for deal %s", doc.id, deal_id)
    return AiDocumentOut.from_row(doc)


@router.post(
    "/{deal_id}/evidence-pack",
    status_code=status.HTTP_201_CREATED,
    response_model=AiDocumentOut,
    responses={
        413: {"description": "The text is too long"},
        502: {"description": "The AI answer was not valid. Try again."},
        503: {"description": "The AI model is not available right now"},
    },
)
def generate_evidence_pack(
    deal_id: UUID,
    body: EvidencePackIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> AiDocumentOut | Response:
    """Generate an evidence pack for a deal dispute."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    role_in_deal(session, deal, current_user)

    try:
        doc = create_evidence_pack(
            client=llm,
            session=session,
            deal_id=deal_id,
            user_id=current_user,
            milestone_id=body.milestone_id,
            focus=body.focus,
            today=now.date(),
        )
    except LLMUnavailable:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "The AI model is not available right now"},
        )
    except LLMOutputInvalid:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": "The AI answer was not valid. Try again."},
        )
    except LLMInputTooLong:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"detail": "The text is too long"},
        )
    except LLMError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "The AI model is not available right now"},
        )

    logger.info("Evidence pack %s returned for deal %s", doc.id, deal_id)
    return AiDocumentOut.from_row(doc)


@router.post(
    "/{deal_id}/milestones/{milestone_id}/submission-check",
    status_code=status.HTTP_201_CREATED,
    response_model=AiDocumentOut,
    responses={
        403: {"description": "Access denied"},
        404: {"description": "Deal, milestone or submission not found"},
        409: {"description": "Milestone has no submission to check"},
    },
)
def run_submission_check(
    deal_id: UUID,
    milestone_id: UUID,
    body: SubmissionCheckIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> AiDocumentOut:
    """Check delivered work for a milestone against its checklist."""
    doc = check_submission(
        client=llm,
        session=session,
        deal_id=deal_id,
        milestone_id=milestone_id,
        user_id=current_user,
        submission_id=body.submission_id,
        today=now.date(),
    )
    logger.info(
        "Submission check %s returned for deal %s milestone %s", doc.id, deal_id, milestone_id
    )
    return AiDocumentOut.from_row(doc)


@router.get(
    "/{deal_id}/documents",
    response_model=list[AiDocumentOut],
)
def list_documents(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> list[AiDocumentOut]:
    """List AI documents for a deal, newest first (members and admins)."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    role_in_deal(session, deal, current_user)

    stmt = (
        select(AiDocumentRow)
        .where(AiDocumentRow.deal_id == deal_id)
        .order_by(AiDocumentRow.created_at.desc())
    )
    docs = session.execute(stmt).scalars().all()
    return [AiDocumentOut.from_row(doc) for doc in docs]


@router.post(
    "/{deal_id}/milestones/{milestone_id}/breach-notice",
    status_code=status.HTTP_201_CREATED,
    response_model=AiDocumentOut,
    responses={
        403: {"description": "Only the client can start a Breach Notice"},
        409: {"description": "Clause 6 is not triggered for this milestone"},
        413: {"description": "The text is too long"},
        502: {"description": "The AI answer was not valid. Try again."},
        503: {"description": "The AI model is not available right now"},
    },
)
def generate_breach_notice(
    deal_id: UUID,
    milestone_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> AiDocumentOut | Response:
    """Draft a breach notice for an abandoned milestone."""
    try:
        doc = create_breach_notice(
            client=llm,
            session=session,
            deal_id=deal_id,
            milestone_id=milestone_id,
            user_id=current_user,
            now=now,
        )
    except LLMUnavailable:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "The AI model is not available right now"},
        )
    except LLMOutputInvalid:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": "The AI answer was not valid. Try again."},
        )
    except LLMInputTooLong:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"detail": "The text is too long"},
        )
    except LLMError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "The AI model is not available right now"},
        )

    logger.info("Breach notice %s returned for deal %s", doc.id, deal_id)
    return AiDocumentOut.from_row(doc)


@router.post(
    "/{deal_id}/documents/{document_id}/send",
    response_model=AiDocumentOut,
    responses={
        403: {"description": "Only the client can send a Breach Notice"},
        404: {"description": "Document not found"},
        409: {"description": "Document cannot be sent"},
    },
)
def send_breach_notice_document(
    deal_id: UUID,
    document_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
) -> AiDocumentOut:
    """Send a drafted breach notice document (client click)."""
    doc = send_document(
        session=session,
        deal_id=deal_id,
        document_id=document_id,
        user_id=current_user,
        now=now,
    )
    logger.info("Breach notice %s sent for deal %s", doc.id, deal_id)
    return AiDocumentOut.from_row(doc)


@router.post(
    "/{deal_id}/handover-pack",
    status_code=status.HTTP_201_CREATED,
    response_model=AiDocumentOut,
    responses={
        403: {"description": "Only the client can create a Handover Pack"},
        404: {"description": "Deal not found"},
        409: {"description": "There is no unfinished work to hand over"},
    },
)
def generate_handover_pack(
    deal_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> AiDocumentOut:
    """Generate a handover pack for unfinished work in a deal."""
    doc = create_handover_pack(
        client=llm,
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        today=now.date(),
    )
    logger.info("Handover pack %s created for deal %s", doc.id, deal_id)
    return AiDocumentOut.from_row(doc)
