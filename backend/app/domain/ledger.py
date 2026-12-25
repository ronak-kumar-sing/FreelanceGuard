"""Double-entry ledger simulating FreelanceGuard escrow operations.

Postings in one transaction always add up to zero. Balances are tracked across
wallets, escrow milestones, and the external world.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from uuid import UUID

from app.domain.money import Currency, Money


class AccountKind(StrEnum):
    """Kinds of accounts supported by the ledger."""

    WORLD = "world"
    CLIENT_WALLET = "client_wallet"
    ESCROW = "escrow"
    FREELANCER_WALLET = "freelancer_wallet"


class TransactionKind(StrEnum):
    """Kinds of transactions recorded in the ledger."""

    TOP_UP = "top_up"
    FUND = "fund"
    RELEASE = "release"
    REFUND = "refund"
    TRANSFER = "transfer"


class LedgerError(ValueError):
    """Base error for invalid ledger operations or invariants."""


class InsufficientFundsError(LedgerError):
    """Raised when an account balance would drop below zero."""


@dataclass(frozen=True, slots=True)
class AccountRef:
    """Reference to a ledger account."""

    kind: AccountKind
    owner_id: UUID | None = None
    milestone_id: UUID | None = None

    def __post_init__(self) -> None:
        """Validate account identifiers according to account kind."""
        match self.kind:
            case AccountKind.WORLD:
                if self.owner_id is not None or self.milestone_id is not None:
                    raise LedgerError("The world account has no owner or milestone")
            case AccountKind.CLIENT_WALLET | AccountKind.FREELANCER_WALLET:
                if self.owner_id is None or self.milestone_id is not None:
                    raise LedgerError(f"A {self.kind} needs an owner_id and no milestone_id")
            case AccountKind.ESCROW:
                if self.milestone_id is None or self.owner_id is not None:
                    raise LedgerError("An escrow account needs a milestone_id and no owner_id")


WORLD: Final = AccountRef(AccountKind.WORLD)


@dataclass(frozen=True, slots=True)
class Posting:
    """A signed monetary change to a single account balance."""

    account: AccountRef
    amount: int
    currency: Currency

    def __post_init__(self) -> None:
        """Validate that posting amount is a non-zero integer."""
        if type(self.amount) is not int or self.amount == 0:
            raise LedgerError("A posting amount must be a non-zero int")


@dataclass(frozen=True, slots=True)
class LedgerTransaction:
    """An atomic set of balanced postings representing a money movement."""

    kind: TransactionKind
    postings: tuple[Posting, ...]

    def __post_init__(self) -> None:
        """Validate posting count, single currency, and zero-sum balance."""
        if len(self.postings) < 2:
            raise LedgerError("A transaction needs at least two postings")
        currencies = {posting.currency for posting in self.postings}
        if len(currencies) > 1:
            raise LedgerError("All postings in a transaction must use one currency")
        total = sum(posting.amount for posting in self.postings)
        if total != 0:
            raise LedgerError(f"Postings must add up to zero, not {total}")

    @property
    def currency(self) -> Currency:
        """The currency used by all postings in this transaction."""
        return self.postings[0].currency


def top_up(client_id: UUID, money: Money) -> LedgerTransaction:
    """Create a transaction moving funds from the world into a client wallet."""
    if money.amount == 0:
        raise LedgerError("Amount must be more than zero")
    return LedgerTransaction(
        kind=TransactionKind.TOP_UP,
        postings=(
            Posting(account=WORLD, amount=-money.amount, currency=money.currency),
            Posting(
                account=AccountRef(kind=AccountKind.CLIENT_WALLET, owner_id=client_id),
                amount=money.amount,
                currency=money.currency,
            ),
        ),
    )


def fund(client_id: UUID, milestone_id: UUID, money: Money) -> LedgerTransaction:
    """Create a transaction moving funds from a client wallet into escrow."""
    if money.amount == 0:
        raise LedgerError("Amount must be more than zero")
    return LedgerTransaction(
        kind=TransactionKind.FUND,
        postings=(
            Posting(
                account=AccountRef(kind=AccountKind.CLIENT_WALLET, owner_id=client_id),
                amount=-money.amount,
                currency=money.currency,
            ),
            Posting(
                account=AccountRef(kind=AccountKind.ESCROW, milestone_id=milestone_id),
                amount=money.amount,
                currency=money.currency,
            ),
        ),
    )


def release(milestone_id: UUID, freelancer_id: UUID, money: Money) -> LedgerTransaction:
    """Create a transaction releasing funds from escrow to a freelancer wallet."""
    if money.amount == 0:
        raise LedgerError("Amount must be more than zero")
    return LedgerTransaction(
        kind=TransactionKind.RELEASE,
        postings=(
            Posting(
                account=AccountRef(kind=AccountKind.ESCROW, milestone_id=milestone_id),
                amount=-money.amount,
                currency=money.currency,
            ),
            Posting(
                account=AccountRef(kind=AccountKind.FREELANCER_WALLET, owner_id=freelancer_id),
                amount=money.amount,
                currency=money.currency,
            ),
        ),
    )


def refund(milestone_id: UUID, client_id: UUID, money: Money) -> LedgerTransaction:
    """Create a transaction refunding funds from escrow back to a client wallet."""
    if money.amount == 0:
        raise LedgerError("Amount must be more than zero")
    return LedgerTransaction(
        kind=TransactionKind.REFUND,
        postings=(
            Posting(
                account=AccountRef(kind=AccountKind.ESCROW, milestone_id=milestone_id),
                amount=-money.amount,
                currency=money.currency,
            ),
            Posting(
                account=AccountRef(kind=AccountKind.CLIENT_WALLET, owner_id=client_id),
                amount=money.amount,
                currency=money.currency,
            ),
        ),
    )


def transfer(from_milestone_id: UUID, to_milestone_id: UUID, money: Money) -> LedgerTransaction:
    """Create a transaction moving funds from one milestone escrow to another."""
    if money.amount == 0:
        raise LedgerError("Amount must be more than zero")
    if from_milestone_id == to_milestone_id:
        raise LedgerError("Cannot transfer between the same milestone")
    return LedgerTransaction(
        kind=TransactionKind.TRANSFER,
        postings=(
            Posting(
                account=AccountRef(kind=AccountKind.ESCROW, milestone_id=from_milestone_id),
                amount=-money.amount,
                currency=money.currency,
            ),
            Posting(
                account=AccountRef(kind=AccountKind.ESCROW, milestone_id=to_milestone_id),
                amount=money.amount,
                currency=money.currency,
            ),
        ),
    )


def apply(
    balances: Mapping[AccountRef, int], transaction: LedgerTransaction
) -> dict[AccountRef, int]:
    """Apply a transaction to balances, returning a new dict without mutating input."""
    new_balances = dict(balances)
    for posting in transaction.postings:
        new_balances[posting.account] = new_balances.get(posting.account, 0) + posting.amount

    for posting in transaction.postings:
        account = posting.account
        if account.kind is not AccountKind.WORLD and new_balances[account] < 0:
            raise InsufficientFundsError(f"{account.kind} would go below zero")

    return new_balances


def replay(transactions: Iterable[LedgerTransaction]) -> dict[AccountRef, int]:
    """Replay same-currency transactions in order starting from empty balances."""
    balances: dict[AccountRef, int] = {}
    currency: Currency | None = None
    for transaction in transactions:
        if currency is None:
            currency = transaction.currency
        elif transaction.currency != currency:
            raise LedgerError("Replay one currency at a time")
        balances = apply(balances, transaction)
    return balances
