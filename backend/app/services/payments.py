"""Payment provider protocol and simulated provider implementation."""

from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.domain import ledger
from app.domain.money import Money
from app.services.ledger_service import post_transaction


class PaymentProvider(Protocol):
    """Protocol for payment providers that can top up client funds."""

    def top_up(self, session: Session, deal_id: UUID, client_id: UUID, money: Money) -> UUID:
        """Top up a client wallet for a deal and return the ledger transaction ID."""
        ...


class SimulatedPaymentProvider:
    """Simulated money only. No real payment ever happens (golden rule 2)."""

    def top_up(self, session: Session, deal_id: UUID, client_id: UUID, money: Money) -> UUID:
        """Top up client wallet by posting a simulated ledger transaction."""
        return post_transaction(session, deal_id, ledger.top_up(client_id, money))
