"""Deal API endpoints for DealGuard."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.domain.deal import Deal
from app.schemas.deal import ClauseOut, DealIn, DealOut
from app.services.deal_repository import DealRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["deals"])


def get_repository(request: Request) -> DealRepository:
    """Return the deal repository from application state."""
    return request.app.state.deal_repository


def _get_deal_or_404(deal_id: UUID, repo: DealRepository) -> Deal:
    """Look up a deal by UUID or raise a 404 HTTPException."""
    deal = repo.get(deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="Deal not found")
    return deal


@router.post("", status_code=201, response_model=DealOut)
def create_deal(
    body: DealIn,
    repo: Annotated[DealRepository, Depends(get_repository)],
) -> DealOut:
    """Create a new deal from request body."""
    try:
        deal = body.to_domain()
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    deal_id = repo.add(deal)
    logger.info("Deal created: %s", deal_id)
    return DealOut.from_domain(deal_id, deal)


@router.get("", response_model=list[DealOut])
def list_deals(
    repo: Annotated[DealRepository, Depends(get_repository)],
) -> list[DealOut]:
    """List all stored deals in insertion order."""
    return [DealOut.from_domain(deal_id, deal) for deal_id, deal in repo.list_all()]


@router.get("/{deal_id}", response_model=DealOut)
def get_deal(
    deal_id: UUID,
    repo: Annotated[DealRepository, Depends(get_repository)],
) -> DealOut:
    """Retrieve a single deal by its UUID."""
    deal = _get_deal_or_404(deal_id, repo)
    return DealOut.from_domain(deal_id, deal)


@router.get("/{deal_id}/clauses", response_model=list[ClauseOut])
def get_deal_clauses(
    deal_id: UUID,
    repo: Annotated[DealRepository, Depends(get_repository)],
) -> list[ClauseOut]:
    """Retrieve contract clauses for a deal by its UUID."""
    deal = _get_deal_or_404(deal_id, repo)
    return [ClauseOut.from_domain(clause) for clause in deal.clauses()]
