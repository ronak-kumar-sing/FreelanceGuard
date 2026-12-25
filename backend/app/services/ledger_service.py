"""Ledger service for balance queries and transaction posting."""

import uuid
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LedgerPostingRow, LedgerTransactionRow, MilestoneRow, User
from app.domain.ledger import AccountRef, LedgerTransaction, apply
from app.domain.money import Currency


def account_balance(session: Session, account: AccountRef, currency: Currency) -> int:
    """Calculate the current balance for an account in one currency by summing its postings.

    Postings are joined to their transaction and filtered by currency, account kind,
    owner ID, and milestone ID (treating None as IS NULL). Returns 0 if no postings exist.
    """
    conditions = [
        LedgerTransactionRow.currency == currency,
        LedgerPostingRow.account_kind == account.kind,
    ]
    if account.owner_id is None:
        conditions.append(LedgerPostingRow.owner_id.is_(None))
    else:
        conditions.append(LedgerPostingRow.owner_id == account.owner_id)

    if account.milestone_id is None:
        conditions.append(LedgerPostingRow.milestone_id.is_(None))
    else:
        conditions.append(LedgerPostingRow.milestone_id == account.milestone_id)

    stmt = (
        select(sa.func.sum(LedgerPostingRow.amount))
        .join(
            LedgerTransactionRow,
            LedgerPostingRow.transaction_id == LedgerTransactionRow.id,
        )
        .where(*conditions)
    )
    result = session.execute(stmt).scalar_one_or_none()
    return int(result) if result is not None else 0


def post_transaction(session: Session, deal_id: UUID, transaction: LedgerTransaction) -> UUID:
    """Post a balanced ledger transaction touching user wallets and milestone escrows.

    Why each lock exists:
    - User rows are locked FOR UPDATE in order of user ID to serialize balance updates on
      each user's wallet across all deals in the transaction's currency, preventing concurrent
      spend race conditions.
    - Milestone rows are locked FOR UPDATE in order of milestone ID to serialize balance updates
      on each milestone escrow, preventing concurrent release or refund race conditions.
    - Sorting IDs before locking guarantees a fixed acquisition order across all transactions,
      preventing deadlocks between concurrent requests touching multiple accounts.
    """
    user_ids = sorted(
        {
            posting.account.owner_id
            for posting in transaction.postings
            if posting.account.owner_id is not None
        }
    )
    milestone_ids = sorted(
        {
            posting.account.milestone_id
            for posting in transaction.postings
            if posting.account.milestone_id is not None
        }
    )

    for user_id in user_ids:
        session.execute(
            select(User).where(User.id == user_id).with_for_update()
        ).scalar_one_or_none()

    for milestone_id in milestone_ids:
        session.execute(
            select(MilestoneRow).where(MilestoneRow.id == milestone_id).with_for_update()
        ).scalar_one_or_none()

    touched_accounts = {p.account for p in transaction.postings}
    current_balances = {
        acc: account_balance(session, acc, transaction.currency) for acc in touched_accounts
    }

    apply(current_balances, transaction)

    tx_id = uuid.uuid4()
    tx_row = LedgerTransactionRow(
        id=tx_id,
        deal_id=deal_id,
        kind=transaction.kind,
        currency=transaction.currency,
    )
    session.add(tx_row)

    for posting in transaction.postings:
        posting_row = LedgerPostingRow(
            id=uuid.uuid4(),
            transaction_id=tx_id,
            account_kind=posting.account.kind,
            owner_id=posting.account.owner_id,
            milestone_id=posting.account.milestone_id,
            amount=posting.amount,
        )
        session.add(posting_row)

    session.flush()
    return tx_id
