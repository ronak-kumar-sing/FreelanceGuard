"""Integration tests verifying per-currency wallet isolation."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.ledger import AccountKind, AccountRef, InsufficientFundsError
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.ledger_service import account_balance
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
INR_PRICE = 5_000_000
JPY_PRICE = 60_000


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the test session."""
    seed_users(db_session)


def _create_locked_deal(
    db_session: Session,
    *,
    title: str,
    country: Country,
    currency: Currency,
    price: int,
) -> tuple[DealRow, MilestoneRow]:
    """Create and lock a single-milestone deal, returning the deal and milestone rows."""
    deal = Deal(
        title=title,
        country=country,
        currency=currency,
        milestones=(
            Milestone(
                title="Main deliverable",
                done_when=("Work completed", "Approved by client"),
                price=Money(price, currency),
                due_date=date(2026, 12, 15),
            ),
        ),
    )
    deal_row = create_deal(
        db_session,
        CLIENT_ID,
        FREELANCER_ID,
        deal,
        NOW,
        clarity_required=False,
    )
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)
    milestone = db_session.execute(
        select(MilestoneRow).where(MilestoneRow.deal_id == deal_row.id)
    ).scalar_one()
    return deal_row, milestone


def _deal_payload(
    *,
    title: str,
    country: str,
    currency: str,
    price: int,
) -> dict[str, object]:
    """Build a fake deal creation payload for API tests."""
    return {
        "title": title,
        "country": country,
        "currency": currency,
        "freelancer_id": str(FREELANCER_ID),
        "milestones": [
            {
                "title": "Main deliverable",
                "done_when": ["Work completed", "Approved by client"],
                "price": price,
                "due_date": "2026-12-15",
            },
        ],
    }


def test_top_up_in_two_currencies_keeps_separate_balances(db_session: Session) -> None:
    """Topping up INR and JPY deals keeps each currency balance separate."""
    inr_deal, _ = _create_locked_deal(
        db_session,
        title="Brand kit in India",
        country=Country.IN,
        currency=Currency.INR,
        price=INR_PRICE,
    )
    jpy_deal, _ = _create_locked_deal(
        db_session,
        title="Website in Japan",
        country=Country.JP,
        currency=Currency.JPY,
        price=JPY_PRICE,
    )

    provider = SimulatedPaymentProvider()
    top_up(db_session, inr_deal.id, CLIENT_ID, INR_PRICE, provider)
    top_up(db_session, jpy_deal.id, CLIENT_ID, JPY_PRICE, provider)

    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    assert account_balance(db_session, client_wallet, Currency.INR) == INR_PRICE
    assert account_balance(db_session, client_wallet, Currency.JPY) == JPY_PRICE


def test_inr_balance_cannot_fund_jpy_milestone(db_session: Session) -> None:
    """Client with only INR balance cannot fund a JPY milestone."""
    inr_deal, _ = _create_locked_deal(
        db_session,
        title="Brand kit in India",
        country=Country.IN,
        currency=Currency.INR,
        price=INR_PRICE,
    )
    jpy_deal, jpy_milestone = _create_locked_deal(
        db_session,
        title="Website in Japan",
        country=Country.JP,
        currency=Currency.JPY,
        price=JPY_PRICE,
    )

    provider = SimulatedPaymentProvider()
    top_up(db_session, inr_deal.id, CLIENT_ID, INR_PRICE, provider)

    with pytest.raises(InsufficientFundsError, match="Not enough JPY in your wallet"):
        perform_action(db_session, jpy_deal.id, jpy_milestone.id, Action.FUND, CLIENT_ID, NOW)

    db_session.refresh(jpy_milestone)
    assert jpy_milestone.status == MilestoneStatus.DRAFT
    escrow_account = AccountRef(AccountKind.ESCROW, milestone_id=jpy_milestone.id)
    assert account_balance(db_session, escrow_account, Currency.JPY) == 0


def test_topping_up_jpy_allows_funding_without_touching_inr_wallet(
    db_session: Session,
) -> None:
    """Topping up the JPY deal lets the client fund it while INR wallet stays intact."""
    inr_deal, _ = _create_locked_deal(
        db_session,
        title="Brand kit in India",
        country=Country.IN,
        currency=Currency.INR,
        price=INR_PRICE,
    )
    jpy_deal, jpy_milestone = _create_locked_deal(
        db_session,
        title="Website in Japan",
        country=Country.JP,
        currency=Currency.JPY,
        price=JPY_PRICE,
    )

    provider = SimulatedPaymentProvider()
    top_up(db_session, inr_deal.id, CLIENT_ID, INR_PRICE, provider)
    top_up(db_session, jpy_deal.id, CLIENT_ID, 80_000, provider)

    perform_action(db_session, jpy_deal.id, jpy_milestone.id, Action.FUND, CLIENT_ID, NOW)

    db_session.refresh(jpy_milestone)
    assert jpy_milestone.status == MilestoneStatus.FUNDED
    escrow_account = AccountRef(AccountKind.ESCROW, milestone_id=jpy_milestone.id)
    assert account_balance(db_session, escrow_account, Currency.JPY) == JPY_PRICE
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    assert account_balance(db_session, client_wallet, Currency.JPY) == 20_000
    assert account_balance(db_session, client_wallet, Currency.INR) == INR_PRICE


def test_freelancer_paid_in_both_currencies_has_separate_balances(
    db_session: Session,
) -> None:
    """Freelancer paid in INR and JPY has exact per-currency wallet balances."""
    inr_deal, inr_milestone = _create_locked_deal(
        db_session,
        title="Brand kit in India",
        country=Country.IN,
        currency=Currency.INR,
        price=INR_PRICE,
    )
    jpy_deal, jpy_milestone = _create_locked_deal(
        db_session,
        title="Website in Japan",
        country=Country.JP,
        currency=Currency.JPY,
        price=JPY_PRICE,
    )

    provider = SimulatedPaymentProvider()
    top_up(db_session, inr_deal.id, CLIENT_ID, INR_PRICE, provider)
    top_up(db_session, jpy_deal.id, CLIENT_ID, JPY_PRICE, provider)

    for deal_id, milestone_id in (
        (inr_deal.id, inr_milestone.id),
        (jpy_deal.id, jpy_milestone.id),
    ):
        perform_action(db_session, deal_id, milestone_id, Action.FUND, CLIENT_ID, NOW)
        perform_action(db_session, deal_id, milestone_id, Action.SUBMIT, FREELANCER_ID, NOW)
        perform_action(db_session, deal_id, milestone_id, Action.APPROVE, CLIENT_ID, NOW)

    freelancer_wallet = AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID)
    assert account_balance(db_session, freelancer_wallet, Currency.INR) == INR_PRICE
    assert account_balance(db_session, freelancer_wallet, Currency.JPY) == JPY_PRICE


def test_balances_endpoint_returns_only_that_deals_currency(client: TestClient) -> None:
    """GET /deals/{id}/balances shows only that deal's currency balance."""
    inr_created = client.post(
        "/deals",
        json=_deal_payload(
            title="Brand kit in India",
            country="IN",
            currency="INR",
            price=INR_PRICE,
        ),
        headers=as_user(CLIENT_ID),
    )
    assert inr_created.status_code == 201
    inr_deal = inr_created.json()

    jpy_created = client.post(
        "/deals",
        json=_deal_payload(
            title="Website in Japan",
            country="JP",
            currency="JPY",
            price=JPY_PRICE,
        ),
        headers=as_user(CLIENT_ID),
    )
    assert jpy_created.status_code == 201
    jpy_deal = jpy_created.json()

    for deal_json, amount in ((inr_deal, INR_PRICE), (jpy_deal, JPY_PRICE)):
        deal_id = deal_json["id"]
        content_hash = deal_json["latest_version"]["content_hash"]
        accept_res = client.post(
            f"/deals/{deal_id}/versions/1/accept",
            json={"content_hash": content_hash},
            headers=as_user(FREELANCER_ID),
        )
        assert accept_res.status_code == 200

        topup_res = client.post(
            f"/deals/{deal_id}/top-up",
            json={"amount": amount},
            headers=as_user(CLIENT_ID),
        )
        assert topup_res.status_code == 200

    inr_bal_res = client.get(
        f"/deals/{inr_deal['id']}/balances",
        headers=as_user(CLIENT_ID),
    )
    assert inr_bal_res.status_code == 200
    inr_bal = inr_bal_res.json()
    assert inr_bal["currency"] == "INR"
    assert inr_bal["client_wallet"] == INR_PRICE
    assert inr_bal["freelancer_wallet"] is None

    jpy_bal_res = client.get(
        f"/deals/{jpy_deal['id']}/balances",
        headers=as_user(CLIENT_ID),
    )
    assert jpy_bal_res.status_code == 200
    jpy_bal = jpy_bal_res.json()
    assert jpy_bal["currency"] == "JPY"
    assert jpy_bal["client_wallet"] == JPY_PRICE
    assert jpy_bal["freelancer_wallet"] is None
