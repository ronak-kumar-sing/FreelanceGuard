"""Integration tests for FreelanceGuard MCP tool functions."""

import uuid
from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.testing import FakeEmbeddingClient
from app.db.models import (
    AgentDraftRow,
    ChangeRequestRow,
    EventRow,
    MilestoneRow,
    User,
)
from app.db.models import (
    Deal as DealRow,
)
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.mcp_server import tools
from app.services.contracts import accept_version, create_deal
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.rulebook_store import add_document

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
OTHER_USER_ID = UUID("00000000-0000-0000-0000-000000000009")


@pytest.fixture(autouse=True)
def setup_users(db_session: Session) -> None:
    """Ensure seed users and a third-party non-member user exist."""
    seed_users(db_session)
    if db_session.get(User, OTHER_USER_ID) is None:
        db_session.add(
            User(
                id=OTHER_USER_ID,
                email="other@example.test",
                display_name="Other User",
            )
        )
    db_session.commit()


def _create_locked_deal(
    db_session: Session,
    title: str = "Test Locked Deal",
    client_id: UUID = CLIENT_ID,
    freelancer_id: UUID = FREELANCER_ID,
) -> tuple[DealRow, MilestoneRow]:
    """Create a funded locked deal with one milestone due tomorrow (2026-12-02)."""
    deal = Deal(
        title=title,
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Deliverable One",
                done_when=("Checklist done",),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 2),
            ),
        ),
        terms=ContractTerms(check_in_every_days=30),
    )
    deal_row = create_deal(db_session, client_id, freelancer_id, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, freelancer_id, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, client_id, 50_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().one()
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, client_id, NOW)
    db_session.execute(
        update(EventRow).where(EventRow.deal_id == deal_row.id).values(created_at=NOW)
    )
    db_session.commit()
    return deal_row, m1


def test_list_my_deals_shows_only_my_deals(db_session: Session) -> None:
    """list_my_deals returns only deals where the caller is client or freelancer."""
    deal1, _ = _create_locked_deal(
        db_session, title="Client Deal 1", client_id=CLIENT_ID, freelancer_id=FREELANCER_ID
    )
    deal2, _ = _create_locked_deal(
        db_session, title="Other Deal 2", client_id=OTHER_USER_ID, freelancer_id=FREELANCER_ID
    )

    client_res = tools.list_my_deals(db_session, CLIENT_ID)
    client_deal_ids = [d["deal_id"] for d in client_res["deals"]]
    assert str(deal1.id) in client_deal_ids
    assert str(deal2.id) not in client_deal_ids

    # Check untrusted field names and note
    assert "note" in client_res
    assert "Fields ending in _untrusted" in client_res["note"]
    d_obj = next(d for d in client_res["deals"] if d["deal_id"] == str(deal1.id))
    assert "title_untrusted" in d_obj
    assert d_obj["title_untrusted"] == "Client Deal 1"
    assert d_obj["role"] == "client"


def test_get_deal_unauthorized_and_not_found(db_session: Session) -> None:
    """get_deal raises LookupError('Deal not found') for strangers and missing IDs."""
    deal, _ = _create_locked_deal(db_session, title="Confidential Deal")

    # Caller is not a member of the deal
    with pytest.raises(LookupError, match="^Deal not found$"):
        tools.get_deal(db_session, OTHER_USER_ID, deal.id)

    # Admin also gets LookupError('Deal not found') - no special access through MCP
    with pytest.raises(LookupError, match="^Deal not found$"):
        tools.get_deal(db_session, ADMIN_ID, deal.id)

    # Non-existent deal ID gives the exact same error text
    with pytest.raises(LookupError, match="^Deal not found$"):
        tools.get_deal(db_session, CLIENT_ID, uuid.uuid4())


def test_get_deal_fields_and_untrusted_names(db_session: Session) -> None:
    """get_deal returns expected deal fields, milestones, untrusted keys, and note."""
    deal, m1 = _create_locked_deal(db_session, title="Web Redesign")

    res = tools.get_deal(db_session, CLIENT_ID, deal.id)
    assert res["deal_id"] == str(deal.id)
    assert res["title_untrusted"] == "Web Redesign"
    assert res["role"] == "client"
    assert res["country"] == "JP"
    assert res["currency"] == "JPY"
    assert "note" in res
    assert "Fields ending in _untrusted" in res["note"]

    assert len(res["milestones"]) == 1
    m_info = res["milestones"][0]
    assert m_info["milestone_id"] == str(m1.id)
    assert m_info["position"] == 1
    assert m_info["title_untrusted"] == "Deliverable One"
    assert m_info["done_when_untrusted"] == ["Checklist done"]
    assert m_info["price"] == 50_000
    assert m_info["due_date"] == "2026-12-02"


def test_get_findings_returns_code_findings(db_session: Session) -> None:
    """get_findings returns actionable findings for the deal milestone."""
    deal, m1 = _create_locked_deal(db_session, title="Findings Deal")

    # Due tomorrow (2026-12-02) from NOW (2026-12-01) -> due_soon finding
    res = tools.get_findings(db_session, CLIENT_ID, deal.id, now=NOW)
    assert "findings" in res
    assert "note" in res
    assert "Fields ending in _untrusted" in res["note"]

    codes = [f["code"] for f in res["findings"]]
    assert "due_soon" in codes

    finding = next(f for f in res["findings"] if f["code"] == "due_soon")
    assert finding["milestone_id"] == str(m1.id)
    assert "title_untrusted" in finding
    assert finding["title_untrusted"] == "Deliverable One"


def test_search_rulebook_bilingual_and_short_query(db_session: Session) -> None:
    """search_rulebook retrieves matching hits; too-short queries raise ValueError."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    add_document(
        db_session,
        embedder,
        slug="rules-jp-bilingual",
        title="Japan Freelance Protection Act",
        jurisdiction=Country.JP,
        source_url="https://example.com/jp",
        source_note="Official ministry notice for Japan.",
        file_sha256="a" * 64,
        sections=[("Notice Period", "Advance cancellation notice is mandatory in Japan.")],
    )
    add_document(
        db_session,
        embedder,
        slug="rules-in-bilingual",
        title="India Contract Guidelines",
        jurisdiction=Country.IN,
        source_url="https://example.com/in",
        source_note="Official council guidelines for India.",
        file_sha256="b" * 64,
        sections=[("Notice Period", "Advance cancellation notice is mandatory in India.")],
    )
    db_session.commit()

    # Search Japan jurisdiction
    jp_res = tools.search_rulebook(db_session, embedder, "cancellation", jurisdiction="JP")
    assert "hits" in jp_res
    assert "note" in jp_res
    assert len(jp_res["hits"]) > 0
    hit = jp_res["hits"][0]
    assert hit["citation_id"] == "rules-jp-bilingual#1"
    assert hit["document_title"] == "Japan Freelance Protection Act"
    assert hit["heading"] == "Notice Period"
    assert "mandatory in Japan" in hit["text"]
    assert hit["source_note"] == "Official ministry notice for Japan."

    # Too short query raises ValueError
    with pytest.raises(ValueError, match="between 3 and 300 characters"):
        tools.search_rulebook(db_session, embedder, "ab")


def test_draft_reminder_success_and_addressed_to_counterparty(db_session: Session) -> None:
    """draft_reminder creates a pending draft with source=mcp addressed to other member."""
    deal, m1 = _create_locked_deal(db_session, title="Reminder Deal")

    res = tools.draft_reminder(
        db_session,
        user_id=CLIENT_ID,
        deal_id=deal.id,
        milestone_id=m1.id,
        text="Please note that the milestone is due tomorrow.",
    )
    assert res["status"] == "pending"
    assert res["message"] == "Draft saved. Approve it in FreelanceGuard to send it."
    assert "draft_id" in res
    assert "note" in res

    draft = db_session.get(AgentDraftRow, UUID(res["draft_id"]))
    assert draft is not None
    assert draft.status == DraftStatus.PENDING
    assert draft.source == DraftSource.MCP
    assert draft.for_user_id == CLIENT_ID
    assert draft.deal_id == deal.id
    assert draft.milestone_id == m1.id
    assert draft.kind == DraftKind.REMINDER
    assert draft.content["to_user_id"] == str(FREELANCER_ID)
    assert draft.content["text"] == "Please note that the milestone is due tomorrow."

    # Verify no reminder_sent event exists
    events_stmt = select(EventRow).where(
        EventRow.deal_id == deal.id, EventRow.event_type == "reminder_sent"
    )
    assert len(list(db_session.execute(events_stmt).scalars().all())) == 0


def test_draft_text_disallowed_patterns_no_draft(db_session: Session) -> None:
    """Draft text containing links, emails, or phone numbers raises ValueError without saving."""
    deal, m1 = _create_locked_deal(db_session, title="Disallowed Patterns Deal")

    initial_drafts_count = len(
        list(
            db_session.execute(select(AgentDraftRow).where(AgentDraftRow.deal_id == deal.id))
            .scalars()
            .all()
        )
    )

    with pytest.raises(ValueError, match="cannot contain links"):
        tools.draft_reminder(db_session, CLIENT_ID, deal.id, m1.id, "Check out https://mysite.com")

    with pytest.raises(ValueError, match="cannot contain links"):
        tools.draft_reminder(db_session, CLIENT_ID, deal.id, m1.id, "See www.mysite.com")

    with pytest.raises(ValueError, match="cannot contain '@'"):
        tools.draft_reminder(db_session, CLIENT_ID, deal.id, m1.id, "Email me at direct@work.com")

    with pytest.raises(ValueError, match="run of 8 or more digits"):
        tools.draft_reminder(db_session, CLIENT_ID, deal.id, m1.id, "Call me on 9876543210")

    # Verify no drafts were created in the database
    current_drafts_count = len(
        list(
            db_session.execute(select(AgentDraftRow).where(AgentDraftRow.deal_id == deal.id))
            .scalars()
            .all()
        )
    )
    assert current_drafts_count == initial_drafts_count


def test_draft_milestone_from_another_deal_raises(db_session: Session) -> None:
    """Passing a milestone belonging to another deal raises ValueError."""
    deal1, m1 = _create_locked_deal(db_session, title="First Deal")
    deal2, m2 = _create_locked_deal(db_session, title="Second Deal")

    with pytest.raises(ValueError, match="milestone is not part of this deal"):
        tools.draft_reminder(db_session, CLIENT_ID, deal1.id, m2.id, "Valid reminder message.")


def test_draft_change_request_works_and_no_change_request_row(db_session: Session) -> None:
    """draft_change_request creates a pending draft and does not create a live change request."""
    deal, m1 = _create_locked_deal(db_session, title="Change Request Deal")

    res = tools.draft_change_request(
        db_session,
        user_id=CLIENT_ID,
        deal_id=deal.id,
        milestone_id=m1.id,
        text="Need to extend the deliverable due date by three days.",
    )
    assert res["status"] == "pending"
    assert res["message"] == "Draft saved. Approve it in FreelanceGuard to send it."
    assert "draft_id" in res

    draft = db_session.get(AgentDraftRow, UUID(res["draft_id"]))
    assert draft is not None
    assert draft.status == DraftStatus.PENDING
    assert draft.source == DraftSource.MCP
    assert draft.kind == DraftKind.CHANGE_REQUEST
    assert draft.content["milestone_id"] == str(m1.id)
    assert draft.content["text"] == "Need to extend the deliverable due date by three days."

    # Verify no live ChangeRequestRow was created (drafts only)
    cr_stmt = select(ChangeRequestRow).where(ChangeRequestRow.deal_id == deal.id)
    assert len(list(db_session.execute(cr_stmt).scalars().all())) == 0
