"""Integration tests for handover pack generation and privacy protection."""

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.features.handover_pack import create_handover_pack
from app.ai.llm_client import LLMUnavailable, RawCompletion
from app.ai.testing import FakeLLMClient
from app.ai.tools import Tool, ToolStep, ToolTurn
from app.db.models import AgentDraftRow, AiDocumentRow, AiRun, EventRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.hashing import ChainError
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import AccessDenied, ContractError, accept_version, create_deal
from app.services.evidence import CitedSentence, check_citations
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.submissions import create_submission

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def setup_3_milestone_deal(
    db_session: Session,
    m1_title: str = "Design and layout",
) -> tuple[DealRow, list[MilestoneRow]]:
    """Helper creating a locked JPY deal with:

    M1 paid with 2 files and a link;
    M2 submitted (unpaid) with 2 files;
    M3 funded and not started.
    """
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title=m1_title,
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(80_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Backend APIs",
                done_when=("API implemented", "Endpoints tested"),
                price=Money(100_000, Currency.JPY),
                due_date=date(2026, 12, 20),
            ),
            Milestone(
                title="Deployment and QA",
                done_when=("Production deploy", "Smoke tests pass"),
                price=Money(120_000, Currency.JPY),
                due_date=date(2026, 12, 25),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 300_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    m1, m2, m3 = milestones[0], milestones[1], milestones[2]

    # M1: fund -> submit with 2 files and a link -> approve (paid)
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="M1 deliverable submission",
        files=[("m1_file1.txt", b"M1 Content 1"), ("m1_file2.txt", b"M1 Content 2")],
        links=["https://example.com/design?token=secret#spec"],
        now=NOW,
    )
    perform_action(db_session, deal_row.id, m1.id, Action.APPROVE, CLIENT_ID, NOW)

    # M2: fund -> submit with 2 files (unpaid)
    perform_action(db_session, deal_row.id, m2.id, Action.FUND, CLIENT_ID, NOW)
    create_submission(
        db_session,
        deal_row.id,
        m2.id,
        user_id=FREELANCER_ID,
        note="M2 deliverable submission",
        files=[
            ("m2_secret_file1.txt", b"M2 Secret 1"),
            ("m2_secret_file2.txt", b"M2 Secret 2"),
        ],
        now=NOW,
    )

    # M3: fund and not started
    perform_action(db_session, deal_row.id, m3.id, Action.FUND, CLIENT_ID, NOW)

    return deal_row, [m1, m2, m3]


def valid_handover_summary() -> dict[str, Any]:
    """Return a valid HandoverSummary dictionary."""
    return {
        "lines": [
            {
                "text": "The client and previous freelancer agreed on three milestones.",
                "refs": ["C1"],
            },
            {
                "text": "Milestone 1 was completed and paid.",
                "refs": ["M1"],
            },
            {
                "text": "Milestone 2 was delivered but not paid.",
                "refs": ["M2"],
            },
            {
                "text": "Milestone 3 is funded and due on 2026-12-25.",
                "refs": ["M3"],
            },
        ]
    }


class FailingLLMClient(FakeLLMClient):
    """Fake LLM client simulating provider downtime."""

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        raise LLMUnavailable("AI service unavailable")

    def chat_with_tools(
        self,
        system: str,
        history: list[ToolTurn],
        tools: list[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        raise LLMUnavailable("AI service unavailable")


def test_paid_files_shared_unpaid_withheld(db_session: Session) -> None:
    """M1's 2 files are shared, M2 shows only file_count 2, and M2's file names are withheld."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert doc.kind == AiDocumentKind.HANDOVER_PACK
    assert doc.status == AiDocumentStatus.DRAFT

    content = doc.content
    assert content["summary_available"] is True
    assert content["summary_removed_for_privacy"] is False
    assert len(content["files_shared"]) == 2
    assert {f["filename"] for f in content["files_shared"]} == {"m1_file1.txt", "m1_file2.txt"}
    assert all(f["position"] == 1 for f in content["files_shared"])

    assert content["links_shared"] == ["https://example.com/design"]

    assert len(content["files_withheld"]) == 1
    withheld_m2 = content["files_withheld"][0]
    assert withheld_m2["position"] == 2
    assert withheld_m2["file_count"] == 2
    assert "clause 7" in withheld_m2["note"]

    # Verify none of M2's file names appear anywhere in the stored content
    dumped = json.dumps(content)
    assert "m2_secret_file1.txt" not in dumped
    assert "m2_secret_file2.txt" not in dumped


def test_left_and_held_total(db_session: Session) -> None:
    """Milestones in left are unfinished, held_total sums funded unfinished amounts."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    left = doc.content["left"]
    assert len(left) == 2

    # M2 is submitted, price 100_000
    m2_left = next(item for item in left if item["position"] == 2)
    assert m2_left["status"] == "submitted"
    assert m2_left["held_amount"] == 100_000

    # M3 is funded, price 120_000
    m3_left = next(item for item in left if item["position"] == 3)
    assert m3_left["status"] == "funded"
    assert m3_left["held_amount"] == 120_000

    # Total held is 100_000 + 120_000 = 220_000
    assert doc.content["held_total"] == 220_000
    assert doc.content["currency"] == "JPY"


def test_summary_lines_cite_real_refs(db_session: Session) -> None:
    """An unknown ref triggers validation retry, and invalid refs after check are dropped."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    bad_resp = {
        "lines": [
            {
                "text": "The client and previous freelancer agreed on terms.",
                "refs": ["E999"],
            }
        ]
    }
    good_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(bad_resp), json.dumps(good_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert len(fake_llm.calls) == 2
    assert "unknown refs: E999" in fake_llm.calls[1].user
    assert doc.content["summary_available"] is True
    assert len(doc.content["summary"]) == 4
    assert doc.content["dropped"] == []

    # Verify check_citations safety net routes invalid refs to dropped
    test_sentences = [
        CitedSentence(text="Valid claim", refs=("C1",)),
        CitedSentence(text="Invalid claim", refs=("E999",)),
    ]
    kept, dropped = check_citations(test_sentences, frozenset({"C1"}))
    assert len(kept) == 1
    assert len(dropped) == 1
    assert dropped[0].text == "Invalid claim"


def test_ai_failure_saves_pack_without_summary(db_session: Session) -> None:
    """When LLM is unavailable, pack is saved as draft without summary (summary_available false)."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    failing_llm = FailingLLMClient([])

    doc = create_handover_pack(
        client=failing_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert doc.kind == AiDocumentKind.HANDOVER_PACK
    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.content["summary"] == []
    assert doc.content["summary_available"] is False
    assert doc.content["summary_removed_for_privacy"] is False
    assert doc.content["dropped"] == []

    # Verify ai_runs record is kept with UNAVAILABLE
    runs = (
        db_session.execute(
            select(AiRun).where(
                AiRun.deal_id == deal_row.id,
                AiRun.feature == "handover_pack",
            )
        )
        .scalars()
        .all()
    )
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.UNAVAILABLE


def test_title_with_email_is_redacted(db_session: Session) -> None:
    """Milestone title containing an email address is redacted with redact_contacts."""
    deal_row, _ = setup_3_milestone_deal(
        db_session,
        m1_title="Website design for client@example.com",
    )

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    agreed_m1 = next(m for m in doc.content["agreed"] if m["position"] == 1)
    assert agreed_m1["title"] == "Website design for [email]"
    assert "client@example.com" not in json.dumps(doc.content)


def test_display_name_in_ai_summary_removed(db_session: Session) -> None:
    """If AI output contains freelancer display name, pack is saved with summary removed."""
    deal_row, _ = setup_3_milestone_deal(db_session)
    freelancer = db_session.get(User, FREELANCER_ID)
    assert freelancer is not None

    bad_summary = {
        "lines": [
            {
                "text": f"The work was done by {freelancer.display_name}.",
                "refs": ["C1"],
            }
        ]
    }
    fake_llm = FakeLLMClient([json.dumps(bad_summary)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert doc.content["summary"] == []
    assert doc.content["summary_available"] is False
    assert doc.content["summary_removed_for_privacy"] is True

    # Check that the name appears nowhere in the stored content
    dumped = json.dumps(doc.content)
    assert freelancer.display_name not in dumped


def test_pack_has_no_user_ids_emails_or_names(db_session: Session) -> None:
    """The stored pack content contains no user IDs, emails, or display names."""
    deal_row, _ = setup_3_milestone_deal(db_session)
    client_user = db_session.get(User, CLIENT_ID)
    freelancer_user = db_session.get(User, FREELANCER_ID)
    assert client_user is not None
    assert freelancer_user is not None

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    dumped = json.dumps(doc.content)
    assert str(CLIENT_ID) not in dumped
    assert str(FREELANCER_ID) not in dumped
    assert client_user.email not in dumped
    assert freelancer_user.email not in dumped
    assert client_user.display_name not in dumped
    assert freelancer_user.display_name not in dumped


def test_invalid_ai_output_saves_pack_without_summary(db_session: Session) -> None:
    """Invalid LLM answers on all attempts save pack without summary and log INVALID_OUTPUT."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    fake_llm = FakeLLMClient(["not json", "not json"])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert doc.kind == AiDocumentKind.HANDOVER_PACK
    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.content["summary"] == []
    assert doc.content["summary_available"] is False

    runs = (
        db_session.execute(
            select(AiRun).where(
                AiRun.deal_id == deal_row.id,
                AiRun.feature == "handover_pack",
            )
        )
        .scalars()
        .all()
    )
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.INVALID_OUTPUT


def test_draft_created_for_client(db_session: Session) -> None:
    """Creating a handover pack also creates a pending AgentDraftRow for the client."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    drafts = (
        db_session.execute(
            select(AgentDraftRow).where(
                AgentDraftRow.deal_id == deal_row.id,
                AgentDraftRow.kind == DraftKind.HANDOVER_PACK,
            )
        )
        .scalars()
        .all()
    )
    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.for_user_id == deal_row.client_id
    assert draft.status == DraftStatus.PENDING
    assert draft.source == DraftSource.AGENT
    assert draft.content == {"document_id": str(doc.id), "to_user_id": None}


def test_only_client_or_admin(db_session: Session) -> None:
    """Only client or admin can create a handover pack; freelancer and stranger get AccessDenied."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    # Freelancer is denied
    with pytest.raises(AccessDenied, match="Only the client can create a Handover Pack"):
        create_handover_pack(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            user_id=FREELANCER_ID,
            today=TODAY,
        )

    # Stranger is denied
    stranger = User(
        id=uuid.uuid4(),
        email="stranger_handover@example.test",
        display_name="Stranger User",
    )
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied, match="Only the client can create a Handover Pack"):
        create_handover_pack(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            user_id=stranger.id,
            today=TODAY,
        )

    # Admin succeeds
    admin_doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=ADMIN_ID,
        today=TODAY,
    )
    assert admin_doc is not None
    assert admin_doc.kind == AiDocumentKind.HANDOVER_PACK


def test_no_unfinished_work_raises_without_ai_call(db_session: Session) -> None:
    """When all milestones are paid, ContractError is raised with no AI call made."""
    deal_row, milestones = setup_3_milestone_deal(db_session)
    m2, m3 = milestones[1], milestones[2]

    # Approve M2 and M3 so all are paid
    perform_action(db_session, deal_row.id, m2.id, Action.APPROVE, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m3.id, Action.SUBMIT, FREELANCER_ID, NOW)
    perform_action(db_session, deal_row.id, m3.id, Action.APPROVE, CLIENT_ID, NOW)

    fake_llm = FakeLLMClient([])

    with pytest.raises(ContractError, match="There is no unfinished work to hand over"):
        create_handover_pack(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            user_id=CLIENT_ID,
            today=TODAY,
        )

    assert len(fake_llm.calls) == 0


def test_broken_chain_makes_no_pack(db_session: Session) -> None:
    """Tampering with an event in the chain raises ChainError without making a pack or AI call."""
    deal_row, _ = setup_3_milestone_deal(db_session)

    db_session.execute(
        update(EventRow)
        .where(EventRow.deal_id == deal_row.id, EventRow.seq == 1)
        .values(payload={"title": "Tampered Event Title"})
    )
    db_session.expire_all()

    fake_llm = FakeLLMClient([])

    with pytest.raises(ChainError):
        create_handover_pack(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            user_id=CLIENT_ID,
            today=TODAY,
        )

    assert len(fake_llm.calls) == 0
    docs = db_session.query(AiDocumentRow).filter_by(deal_id=deal_row.id).all()
    assert len(docs) == 0


def test_prompt_contains_no_display_names(db_session: Session) -> None:
    """Neither display name appears in the user prompt sent to the model; role label does."""
    deal_row, _ = setup_3_milestone_deal(db_session)
    client_user = db_session.get(User, CLIENT_ID)
    freelancer_user = db_session.get(User, FREELANCER_ID)
    assert client_user is not None
    assert freelancer_user is not None

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert len(fake_llm.calls) == 1
    prompt = fake_llm.calls[0].user
    assert client_user.display_name not in prompt
    assert freelancer_user.display_name not in prompt
    assert "the previous freelancer" in prompt


def test_name_in_title_replaced_by_role(db_session: Session) -> None:
    """A display name inside a milestone title is replaced by the corresponding role label."""
    freelancer_user = db_session.get(User, FREELANCER_ID)
    assert freelancer_user is not None

    deal_row, _ = setup_3_milestone_deal(
        db_session,
        m1_title=f"Design for {freelancer_user.display_name}",
    )

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    agreed_m1 = next(m for m in doc.content["agreed"] if m["position"] == 1)
    assert agreed_m1["title"] == "Design for the previous freelancer"
    assert freelancer_user.display_name not in json.dumps(doc.content)


def test_ai_names_person_saves_pack_without_summary(db_session: Session) -> None:
    """When fake model writes a display name, pack is saved without summary and privacy flag set."""
    deal_row, _ = setup_3_milestone_deal(db_session)
    freelancer = db_session.get(User, FREELANCER_ID)
    assert freelancer is not None

    bad_summary = {
        "lines": [
            {
                "text": f"The work was done by {freelancer.display_name}.",
                "refs": ["M1"],
            }
        ]
    }
    fake_llm = FakeLLMClient([json.dumps(bad_summary)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert doc.kind == AiDocumentKind.HANDOVER_PACK
    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.content["summary"] == []
    assert doc.content["summary_available"] is False
    assert doc.content["summary_removed_for_privacy"] is True

    # Code sections are present
    assert len(doc.content["agreed"]) == 3
    assert len(doc.content["delivered"]) == 3
    assert len(doc.content["left"]) == 2
    assert len(doc.content["files_shared"]) == 2
    assert len(doc.content["files_withheld"]) == 1

    # Freelancer display name appears nowhere in the stored content
    assert freelancer.display_name not in json.dumps(doc.content)

    # ai_runs record is kept as OK
    runs = (
        db_session.execute(
            select(AiRun).where(
                AiRun.deal_id == deal_row.id,
                AiRun.feature == "handover_pack",
            )
        )
        .scalars()
        .all()
    )
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.OK


def test_first_name_in_title_replaced(db_session: Session) -> None:
    """Milestone title 'Logo for Ravi' replaces first name with role label."""
    freelancer = db_session.get(User, FREELANCER_ID)
    assert freelancer is not None
    freelancer.display_name = "Ravi Okafor"
    db_session.flush()

    deal_row, _ = setup_3_milestone_deal(
        db_session,
        m1_title="Logo for Ravi",
    )

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    agreed_m1 = next(m for m in doc.content["agreed"] if m["position"] == 1)
    assert agreed_m1["title"] == "Logo for the previous freelancer"
    assert "Ravi" not in json.dumps(doc.content)


def test_shared_first_name_gets_neutral_label(db_session: Session) -> None:
    """When both client and freelancer share a first name, it maps to neutral label."""
    client = db_session.get(User, CLIENT_ID)
    freelancer = db_session.get(User, FREELANCER_ID)
    assert client is not None
    assert freelancer is not None
    client.display_name = "Kenji Sato"
    freelancer.display_name = "Kenji Tanaka"
    db_session.flush()

    deal_row, _ = setup_3_milestone_deal(
        db_session,
        m1_title="Design for Kenji",
    )

    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient([json.dumps(fake_resp)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    agreed_m1 = next(m for m in doc.content["agreed"] if m["position"] == 1)
    assert agreed_m1["title"] == "Design for a person in this deal"


def test_ai_first_name_in_summary_removed(db_session: Session) -> None:
    """When fake model writes a first name alone, summary is removed for privacy."""
    freelancer = db_session.get(User, FREELANCER_ID)
    assert freelancer is not None
    freelancer.display_name = "Ravi Okafor"
    db_session.flush()

    deal_row, _ = setup_3_milestone_deal(db_session)

    bad_summary = {
        "lines": [
            {
                "text": "Milestone 1 was completed by Ravi on schedule.",
                "refs": ["M1"],
            }
        ]
    }
    fake_llm = FakeLLMClient([json.dumps(bad_summary)])

    doc = create_handover_pack(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert doc.kind == AiDocumentKind.HANDOVER_PACK
    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.content["summary"] == []
    assert doc.content["summary_available"] is False
    assert doc.content["summary_removed_for_privacy"] is True

    # "Ravi" appears nowhere in the stored content
    dumped = json.dumps(doc.content)
    assert "Ravi" not in dumped
    assert "Okafor" not in dumped
