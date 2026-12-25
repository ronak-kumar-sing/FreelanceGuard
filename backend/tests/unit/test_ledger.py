"""Unit tests for the FreelanceGuard double-entry ledger domain models."""

from uuid import UUID

import pytest

from app.domain.ledger import (
    WORLD,
    AccountKind,
    AccountRef,
    InsufficientFundsError,
    LedgerError,
    LedgerTransaction,
    Posting,
    TransactionKind,
    apply,
    fund,
    refund,
    release,
    replay,
    top_up,
)
from app.domain.money import Currency, Money

CLIENT_ID = UUID(int=1)
FREELANCER_ID = UUID(int=2)
MILESTONE_ID = UUID(int=3)
FAKE_MONEY = Money(1_500_000, Currency.INR)


def test_world_account_has_no_ids() -> None:
    """Test that the world account rejects owner and milestone identifiers."""
    with pytest.raises(LedgerError, match="The world account has no owner or milestone"):
        AccountRef(AccountKind.WORLD, owner_id=CLIENT_ID)
    with pytest.raises(LedgerError, match="The world account has no owner or milestone"):
        AccountRef(AccountKind.WORLD, milestone_id=MILESTONE_ID)
    assert WORLD.kind is AccountKind.WORLD
    assert WORLD.owner_id is None
    assert WORLD.milestone_id is None


def test_wallet_needs_owner() -> None:
    """Test that client and freelancer wallets require an owner and reject milestone ids."""
    with pytest.raises(LedgerError, match="A client_wallet needs an owner_id and no milestone_id"):
        AccountRef(AccountKind.CLIENT_WALLET)
    with pytest.raises(LedgerError, match="A client_wallet needs an owner_id and no milestone_id"):
        AccountRef(AccountKind.CLIENT_WALLET, milestone_id=MILESTONE_ID)
    with pytest.raises(LedgerError, match="A client_wallet needs an owner_id and no milestone_id"):
        AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID, milestone_id=MILESTONE_ID)
    with pytest.raises(
        LedgerError, match="A freelancer_wallet needs an owner_id and no milestone_id"
    ):
        AccountRef(AccountKind.FREELANCER_WALLET)
    with pytest.raises(
        LedgerError, match="A freelancer_wallet needs an owner_id and no milestone_id"
    ):
        AccountRef(AccountKind.FREELANCER_WALLET, milestone_id=MILESTONE_ID)
    with pytest.raises(
        LedgerError, match="A freelancer_wallet needs an owner_id and no milestone_id"
    ):
        AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID, milestone_id=MILESTONE_ID)
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    assert client_wallet.owner_id == CLIENT_ID
    assert client_wallet.milestone_id is None
    freelancer_wallet = AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID)
    assert freelancer_wallet.owner_id == FREELANCER_ID
    assert freelancer_wallet.milestone_id is None


def test_escrow_needs_milestone() -> None:
    """Test that escrow accounts require a milestone id and reject an owner id."""
    with pytest.raises(LedgerError, match="An escrow account needs a milestone_id and no owner_id"):
        AccountRef(AccountKind.ESCROW)
    with pytest.raises(LedgerError, match="An escrow account needs a milestone_id and no owner_id"):
        AccountRef(AccountKind.ESCROW, owner_id=CLIENT_ID)
    with pytest.raises(LedgerError, match="An escrow account needs a milestone_id and no owner_id"):
        AccountRef(AccountKind.ESCROW, milestone_id=MILESTONE_ID, owner_id=CLIENT_ID)
    escrow = AccountRef(AccountKind.ESCROW, milestone_id=MILESTONE_ID)
    assert escrow.milestone_id == MILESTONE_ID
    assert escrow.owner_id is None


def test_posting_rejects_zero() -> None:
    """Test that creating a posting with an amount of zero raises LedgerError."""
    with pytest.raises(LedgerError, match="A posting amount must be a non-zero int"):
        Posting(WORLD, 0, Currency.INR)


def test_posting_rejects_float() -> None:
    """Test that creating a posting with a float amount raises LedgerError."""
    with pytest.raises(LedgerError, match="A posting amount must be a non-zero int"):
        Posting(WORLD, 10.5, Currency.INR)


def test_transaction_must_balance() -> None:
    """Test that transactions whose posting amounts do not sum to zero raise LedgerError."""
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    postings = (
        Posting(client_wallet, 100, Currency.INR),
        Posting(WORLD, -50, Currency.INR),
    )
    with pytest.raises(LedgerError, match="50"):
        LedgerTransaction(TransactionKind.TOP_UP, postings)


def test_transaction_needs_two_postings() -> None:
    """Test that a transaction with fewer than two postings raises LedgerError."""
    with pytest.raises(LedgerError, match="A transaction needs at least two postings"):
        LedgerTransaction(TransactionKind.TOP_UP, (Posting(WORLD, 100, Currency.INR),))


def test_transaction_one_currency() -> None:
    """Test that a transaction with mismatched currencies raises LedgerError."""
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    postings = (
        Posting(WORLD, -100, Currency.INR),
        Posting(client_wallet, 100, Currency.JPY),
    )
    with pytest.raises(LedgerError, match="All postings in a transaction must use one currency"):
        LedgerTransaction(TransactionKind.TOP_UP, postings)


def test_builders_balance() -> None:
    """Test that all four transaction builders balance to zero with negative first postings."""
    tx_top_up = top_up(CLIENT_ID, FAKE_MONEY)
    tx_fund = fund(CLIENT_ID, MILESTONE_ID, FAKE_MONEY)
    tx_release = release(MILESTONE_ID, FREELANCER_ID, FAKE_MONEY)
    tx_refund = refund(MILESTONE_ID, CLIENT_ID, FAKE_MONEY)

    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    escrow = AccountRef(AccountKind.ESCROW, milestone_id=MILESTONE_ID)
    freelancer_wallet = AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID)

    builders = [tx_top_up, tx_fund, tx_release, tx_refund]
    for tx in builders:
        assert len(tx.postings) == 2
        assert tx.postings[0].amount < 0
        assert tx.postings[1].amount > 0
        assert tx.postings[0].amount + tx.postings[1].amount == 0
        assert tx.currency is Currency.INR

    assert tx_top_up.kind is TransactionKind.TOP_UP
    assert tx_top_up.postings[0].account == WORLD
    assert tx_top_up.postings[1].account == client_wallet

    assert tx_fund.kind is TransactionKind.FUND
    assert tx_fund.postings[0].account == client_wallet
    assert tx_fund.postings[1].account == escrow

    assert tx_release.kind is TransactionKind.RELEASE
    assert tx_release.postings[0].account == escrow
    assert tx_release.postings[1].account == freelancer_wallet

    assert tx_refund.kind is TransactionKind.REFUND
    assert tx_refund.postings[0].account == escrow
    assert tx_refund.postings[1].account == client_wallet


def test_builder_rejects_zero_amount() -> None:
    """Test that transaction builders reject money with an amount of zero."""
    zero_money = Money.zero(Currency.INR)
    with pytest.raises(LedgerError, match="Amount must be more than zero"):
        top_up(CLIENT_ID, zero_money)
    with pytest.raises(LedgerError, match="Amount must be more than zero"):
        fund(CLIENT_ID, MILESTONE_ID, zero_money)
    with pytest.raises(LedgerError, match="Amount must be more than zero"):
        release(MILESTONE_ID, FREELANCER_ID, zero_money)
    with pytest.raises(LedgerError, match="Amount must be more than zero"):
        refund(MILESTONE_ID, CLIENT_ID, zero_money)


def test_full_deal_flow() -> None:
    """Test the complete deal lifecycle from top-up to fund and release via replay."""
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    escrow = AccountRef(AccountKind.ESCROW, milestone_id=MILESTONE_ID)
    freelancer_wallet = AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID)

    txs = [
        top_up(CLIENT_ID, FAKE_MONEY),
        fund(CLIENT_ID, MILESTONE_ID, FAKE_MONEY),
        release(MILESTONE_ID, FREELANCER_ID, FAKE_MONEY),
    ]
    balances = replay(txs)
    assert balances[client_wallet] == 0
    assert balances[escrow] == 0
    assert balances[freelancer_wallet] == 1_500_000
    assert balances[WORLD] == -1_500_000
    assert sum(balances.values()) == 0


def test_refund_flow() -> None:
    """Test the refund flow restoring funds from escrow to the client wallet."""
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    escrow = AccountRef(AccountKind.ESCROW, milestone_id=MILESTONE_ID)

    txs = [
        top_up(CLIENT_ID, FAKE_MONEY),
        fund(CLIENT_ID, MILESTONE_ID, FAKE_MONEY),
        refund(MILESTONE_ID, CLIENT_ID, FAKE_MONEY),
    ]
    balances = replay(txs)
    assert balances[client_wallet] == 1_500_000
    assert balances[escrow] == 0
    assert balances[WORLD] == -1_500_000
    assert sum(balances.values()) == 0


def test_cannot_fund_without_money() -> None:
    """Test funding an escrow without sufficient balance raises InsufficientFundsError."""
    tx = fund(CLIENT_ID, MILESTONE_ID, FAKE_MONEY)
    with pytest.raises(InsufficientFundsError, match="client_wallet would go below zero"):
        apply({}, tx)


def test_cannot_release_twice() -> None:
    """Test that releasing funds from escrow a second time raises InsufficientFundsError."""
    tx_release = release(MILESTONE_ID, FREELANCER_ID, FAKE_MONEY)
    txs = [
        top_up(CLIENT_ID, FAKE_MONEY),
        fund(CLIENT_ID, MILESTONE_ID, FAKE_MONEY),
        tx_release,
    ]
    balances = replay(txs)
    with pytest.raises(InsufficientFundsError, match="escrow would go below zero"):
        apply(balances, tx_release)


def test_apply_does_not_change_input() -> None:
    """Test that apply does not mutate the balances dictionary on success or failure."""
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    initial_balances = {client_wallet: 1_500_000}
    tx_fund = fund(CLIENT_ID, MILESTONE_ID, FAKE_MONEY)

    result = apply(initial_balances, tx_fund)
    assert initial_balances == {client_wallet: 1_500_000}
    assert result is not initial_balances

    broke_balances = {client_wallet: 100}
    with pytest.raises(InsufficientFundsError):
        apply(broke_balances, tx_fund)
    assert broke_balances == {client_wallet: 100}


def test_replay_rejects_mixed_currencies() -> None:
    """Test that replaying transactions in different currencies raises LedgerError."""
    txs = [
        top_up(CLIENT_ID, Money(1_500_000, Currency.INR)),
        top_up(CLIENT_ID, Money(50_000, Currency.JPY)),
    ]
    with pytest.raises(LedgerError, match="Replay one currency at a time"):
        replay(txs)
