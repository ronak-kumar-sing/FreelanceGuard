"""Deal repository protocol and in-memory implementation for DealGuard."""

from typing import Protocol
from uuid import UUID, uuid4

from app.domain.deal import Deal


class DealRepository(Protocol):
    """Storage protocol for DealGuard deals."""

    def add(self, deal: Deal) -> UUID:
        """Store a deal and return its assigned UUID."""
        ...

    def get(self, deal_id: UUID) -> Deal | None:
        """Retrieve a deal by its UUID, or return None if not found."""
        ...

    def list_all(self) -> list[tuple[UUID, Deal]]:
        """Return all deals with their UUIDs in insertion order."""
        ...


class InMemoryDealRepository:
    """In-memory deal storage using a dictionary."""

    def __init__(self) -> None:
        """Initialize empty deal storage."""
        self._deals: dict[UUID, Deal] = {}

    def add(self, deal: Deal) -> UUID:
        """Store a deal and return its assigned UUID."""
        deal_id = uuid4()
        self._deals[deal_id] = deal
        return deal_id

    def get(self, deal_id: UUID) -> Deal | None:
        """Retrieve a deal by its UUID, or return None if not found."""
        return self._deals.get(deal_id)

    def list_all(self) -> list[tuple[UUID, Deal]]:
        """Return all deals with their UUIDs in insertion order."""
        return list(self._deals.items())
