"""AI endpoints for FreelanceGuard chat conversion and Clarity Gate checks."""

import logging

from fastapi import APIRouter, Response, status
from fastapi.responses import JSONResponse

from app.ai.features.chat_to_deal import chat_to_deal
from app.ai.features.clarity_gate import Goal, check_goals
from app.ai.llm_client import LLMInputTooLong, LLMOutputInvalid, LLMUnavailable
from app.api.deps import LLM, AiAllowed, CurrentUserId, DbSession, Now
from app.schemas.api import (
    ChatDraftMilestoneOut,
    ChatDraftOut,
    ChatToDealIn,
    ClarityCheckIn,
    ClarityOut,
)
from app.services.clarity import goal_hash, save_results

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post(
    "/chat-to-deal",
    response_model=ChatDraftOut,
    responses={
        413: {"description": "The text is too long"},
        502: {"description": "The AI answer was not valid. Try again."},
        503: {"description": "The AI model is not available right now"},
    },
)
def draft_deal_from_chat(
    body: ChatToDealIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> ChatDraftOut | Response:
    """Generate a draft contract deal from freelance chat export text."""
    try:
        result = chat_to_deal(
            client=llm,
            session=session,
            chat_text=body.chat_text,
            today=now.date(),
            user_id=current_user,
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

    milestones = [
        ChatDraftMilestoneOut(
            title=m.title,
            done_when=list(m.done_when),
            price=m.price,
            due_date=m.due_date,
            evidence=list(m.evidence),
        )
        for m in result.milestones
    ]
    draft = ChatDraftOut(
        title=result.title,
        country=result.country,
        currency=result.currency,
        milestones=milestones,
        missing_info=list(result.missing_info),
        model=result.model,
        ai_run_id=result.ai_run_id,
    )
    logger.info("Chat draft generated for user %s", current_user)
    return draft


@router.post(
    "/clarity-check",
    response_model=list[ClarityOut],
    responses={
        413: {"description": "The text is too long"},
        502: {"description": "The AI answer was not valid. Try again."},
        503: {"description": "The AI model is not available right now"},
    },
)
def run_clarity_check(
    body: ClarityCheckIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    _ai: AiAllowed,
    llm: LLM,
) -> list[ClarityOut] | Response:
    """Evaluate checkability for a list of contract milestone goals."""
    goals = [Goal(title=g.title, done_when=tuple(g.done_when)) for g in body.goals]
    try:
        results = check_goals(
            client=llm,
            session=session,
            goals=goals,
            today=now.date(),
            user_id=current_user,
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

    save_results(session=session, results=results, user_id=current_user)
    logger.info("Clarity check evaluated %d goals for user %s", len(goals), current_user)
    return [
        ClarityOut(
            title=r.goal.title,
            score=r.score,
            passed=r.passed,
            problems=list(r.problems),
            suggested_done_when=list(r.suggested_done_when),
            goal_hash=goal_hash(r.goal.title, r.goal.done_when),
        )
        for r in results
    ]
