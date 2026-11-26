"""Integration tests for AI document API endpoints."""

import json
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMUnavailable, LLMUsage, RawCompletion
from app.ai.rag.ingest import ingest_law
from app.ai.rag.sources import LawSource, file_sha256
from app.ai.testing import FakeCall, FakeEmbeddingClient, FakeLLMClient
from app.ai.tools import Tool, ToolStep, ToolTurn
from app.api.deps import get_llm_client, get_now
from app.db.models import AiDocumentRow, AiRun, EventRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.submissions import create_submission
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def setup_disputed_ramen_deal(db_session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper creating a locked JPY deal with a funded, submitted, and disputed milestone."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(80_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Implementation and deployment",
                done_when=("Site deployed", "Contact form tested"),
                price=Money(120_000, Currency.JPY),
                due_date=date(2026, 12, 25),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 200_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    m1 = milestones[0]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.OPEN_DISPUTE, CLIENT_ID, NOW)

    return deal_row, m1


class FailingLLMClient(FakeLLMClient):
    """Fake client simulating an unavailable AI provider."""

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        raise LLMUnavailable("Ollama service unavailable")

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        raise LLMUnavailable("Ollama service unavailable")


def test_create_evidence_pack_endpoint_201(client: TestClient, db_session: Session) -> None:
    """Creating an evidence pack returns 201 with AiDocumentOut structure and persists draft."""
    deal_row, m1 = setup_disputed_ramen_deal(db_session)

    fake_pack = {
        "summary": [
            {
                "text": "Asha Client and Kenji Freelancer contracted for ramen website design.",
                "refs": ["C1", "M1"],
            }
        ],
        "timeline": [
            {
                "text": "Milestone 1 was disputed after submission.",
                "refs": ["E6", "E7"],
            }
        ],
        "open_questions": ["Were the Figma assets provided?"],
    }
    fake_llm = FakeLLMClient(responses=[json.dumps(fake_pack)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/evidence-pack",
            json={"milestone_id": str(m1.id), "focus": "Freelancer did not provide design files."},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.EVIDENCE_PACK
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["milestone_id"] == str(m1.id)
    assert data["created_by_id"] == str(CLIENT_ID)
    assert data["sent_at"] is None
    assert data["chain_head_hash"] is not None
    assert len(data["content"]["summary"]) == 1
    assert len(data["content"]["timeline"]) == 1
    assert len(data["content"]["open_questions"]) == 1

    doc_id = uuid.UUID(data["id"])
    saved_doc = db_session.get(AiDocumentRow, doc_id)
    assert saved_doc is not None
    assert saved_doc.status == AiDocumentStatus.DRAFT


def test_create_evidence_pack_ai_down_503(client: TestClient, db_session: Session) -> None:
    """When AI is unavailable, endpoint returns 503 and the ai_runs row is kept."""
    deal_row, m1 = setup_disputed_ramen_deal(db_session)

    failing_llm = FailingLLMClient([])
    client.app.dependency_overrides[get_llm_client] = lambda: failing_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/evidence-pack",
            json={"milestone_id": str(m1.id), "focus": "Scope dispute"},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 503
    assert response.json() == {"detail": "The AI model is not available right now"}

    # No document was created
    docs = db_session.query(AiDocumentRow).filter_by(deal_id=deal_row.id).all()
    assert len(docs) == 0

    # ai_runs row is kept with status unavailable
    stmt = (
        select(AiRun)
        .where(AiRun.deal_id == deal_row.id, AiRun.feature == "evidence_pack")
        .order_by(AiRun.created_at.desc())
    )
    runs = db_session.execute(stmt).scalars().all()
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.UNAVAILABLE


def test_list_documents_newest_first(client: TestClient, db_session: Session) -> None:
    """Members and admins can list documents for a deal, newest first."""
    deal_row, m1 = setup_disputed_ramen_deal(db_session)

    pack_1 = {
        "summary": [{"text": "Pack 1 summary", "refs": ["C1"]}],
        "timeline": [{"text": "Pack 1 timeline", "refs": ["E1"]}],
        "open_questions": [],
    }
    pack_2 = {
        "summary": [{"text": "Pack 2 summary", "refs": ["C1"]}],
        "timeline": [{"text": "Pack 2 timeline", "refs": ["E1"]}],
        "open_questions": [],
    }
    fake_llm = FakeLLMClient(responses=[json.dumps(pack_1), json.dumps(pack_2)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        resp1 = client.post(
            f"/deals/{deal_row.id}/evidence-pack",
            json={"milestone_id": str(m1.id), "focus": "First dispute claim"},
            headers=as_user(CLIENT_ID),
        )
        assert resp1.status_code == 201

        resp2 = client.post(
            f"/deals/{deal_row.id}/evidence-pack",
            json={"milestone_id": str(m1.id), "focus": "Second dispute claim"},
            headers=as_user(FREELANCER_ID),
        )
        assert resp2.status_code == 201
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    first_id = resp1.json()["id"]
    second_id = resp2.json()["id"]

    first_doc = db_session.get(AiDocumentRow, uuid.UUID(first_id))
    assert first_doc is not None
    earlier_dt = first_doc.created_at - timedelta(hours=1)
    db_session.execute(
        update(AiDocumentRow)
        .where(AiDocumentRow.id == uuid.UUID(first_id))
        .values(created_at=earlier_dt)
    )
    db_session.expire_all()

    # Client lists documents
    resp_client = client.get(f"/deals/{deal_row.id}/documents", headers=as_user(CLIENT_ID))
    assert resp_client.status_code == 200
    docs_client = resp_client.json()
    assert [d["id"] for d in docs_client] == [second_id, first_id]

    # Freelancer lists documents
    resp_fl = client.get(f"/deals/{deal_row.id}/documents", headers=as_user(FREELANCER_ID))
    assert resp_fl.status_code == 200
    assert [d["id"] for d in resp_fl.json()] == [second_id, first_id]

    # Admin lists documents
    resp_admin = client.get(f"/deals/{deal_row.id}/documents", headers=as_user(ADMIN_ID))
    assert resp_admin.status_code == 200
    assert [d["id"] for d in resp_admin.json()] == [second_id, first_id]


def test_stranger_cannot_access_documents(client: TestClient, db_session: Session) -> None:
    """Strangers are forbidden (403) from creating or listing documents."""
    deal_row, m1 = setup_disputed_ramen_deal(db_session)

    stranger = User(
        id=uuid.uuid4(),
        email="stranger_doc@example.test",
        display_name="Stranger Doc",
    )
    db_session.add(stranger)
    db_session.commit()

    # Stranger cannot create evidence pack
    create_resp = client.post(
        f"/deals/{deal_row.id}/evidence-pack",
        json={"milestone_id": str(m1.id), "focus": "Unauthorized claim"},
        headers=as_user(stranger.id),
    )
    assert create_resp.status_code == 403

    # Stranger cannot list documents
    list_resp = client.get(
        f"/deals/{deal_row.id}/documents",
        headers=as_user(stranger.id),
    )
    assert list_resp.status_code == 403


def setup_abandoned_ramen_deal(db_session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper creating a locked JPY deal with a funded milestone due 2026-12-15."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(80_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
        ),
        terms=ContractTerms(abandonment_grace_days=3),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 80_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().one()
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    db_session.execute(
        update(EventRow).where(EventRow.deal_id == deal_row.id).values(created_at=NOW)
    )
    db_session.expire_all()
    return deal_row, m1


def test_create_breach_notice_endpoint_201(client: TestClient, db_session: Session) -> None:
    """Creating a breach notice for an abandoned milestone returns 201 AiDocumentOut."""
    deal_row, m1 = setup_abandoned_ramen_deal(db_session)

    fake_notice = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [
            {
                "text": "Under Clause 6, milestone 1 has been abandoned.",
                "refs": ["C6"],
            },
            {
                "text": "The due date was 2026-12-15 with a 3-day grace period.",
                "refs": ["M1"],
            },
        ],
    }
    fake_llm = FakeLLMClient(responses=[json.dumps(fake_notice)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    client.app.dependency_overrides[get_now] = lambda: datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    try:
        response = client.post(
            f"/deals/{deal_row.id}/milestones/{m1.id}/breach-notice",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
        client.app.dependency_overrides.pop(get_now, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.BREACH_NOTICE
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["milestone_id"] == str(m1.id)
    assert data["created_by_id"] == str(CLIENT_ID)
    assert data["sent_at"] is None
    assert data["content"]["subject"] == fake_notice["subject"]
    assert len(data["content"]["paragraphs"]) == 2
    assert len(data["content"]["remedies"]) == 3
    assert data["content"]["facts"]["milestone_id"] == str(m1.id)


def test_create_breach_notice_not_triggered_409(client: TestClient, db_session: Session) -> None:
    """Creating a breach notice when Clause 6 is not triggered returns 409."""
    deal_row, m1 = setup_abandoned_ramen_deal(db_session)
    response = client.post(
        f"/deals/{deal_row.id}/milestones/{m1.id}/breach-notice",
        headers=as_user(CLIENT_ID),
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Clause 6 is not triggered for this milestone"


def test_send_breach_notice_endpoint_200(client: TestClient, db_session: Session) -> None:
    """Client sending a drafted breach notice returns 200 with status sent."""
    deal_row, m1 = setup_abandoned_ramen_deal(db_session)

    fake_notice = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [{"text": "Clause 6 applies.", "refs": ["C6"]}],
    }
    fake_llm = FakeLLMClient(responses=[json.dumps(fake_notice)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    client.app.dependency_overrides[get_now] = lambda: datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    try:
        create_resp = client.post(
            f"/deals/{deal_row.id}/milestones/{m1.id}/breach-notice",
            headers=as_user(CLIENT_ID),
        )
        assert create_resp.status_code == 201
        doc_id = create_resp.json()["id"]

        send_resp = client.post(
            f"/deals/{deal_row.id}/documents/{doc_id}/send",
            headers=as_user(CLIENT_ID),
        )
        assert send_resp.status_code == 200
        data = send_resp.json()
        assert data["status"] == AiDocumentStatus.SENT
        assert data["sent_at"] is not None
        assert data["sent_at"].startswith("2026-12-18")
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
        client.app.dependency_overrides.pop(get_now, None)


def test_send_breach_notice_freelancer_403(client: TestClient, db_session: Session) -> None:
    """Freelancer sending a breach notice returns 403 forbidden."""
    deal_row, m1 = setup_abandoned_ramen_deal(db_session)

    fake_notice = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [{"text": "Clause 6 applies.", "refs": ["C6"]}],
    }
    fake_llm = FakeLLMClient(responses=[json.dumps(fake_notice)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    client.app.dependency_overrides[get_now] = lambda: datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    try:
        create_resp = client.post(
            f"/deals/{deal_row.id}/milestones/{m1.id}/breach-notice",
            headers=as_user(CLIENT_ID),
        )
        assert create_resp.status_code == 201
        doc_id = create_resp.json()["id"]

        send_resp = client.post(
            f"/deals/{deal_row.id}/documents/{doc_id}/send",
            headers=as_user(FREELANCER_ID),
        )
        assert send_resp.status_code == 403
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
        client.app.dependency_overrides.pop(get_now, None)


def _ingest_fake_jp_law(db_session: Session, tmp_path: Path) -> None:
    fake_law_path = Path(__file__).parents[1] / "fixtures" / "rulebook" / "fake_bilingual_law.md"
    pdf_path = tmp_path / "mock_fake_jp_law_api.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 Mock PDF")
    source = LawSource(
        key="jp-freelance-act",
        title_en="Act on Ensuring Proper Transactions",
        title_ja="特定受託事業者に係る取引の適正化等に関する法律",
        jurisdiction=Country.JP,
        source_url="https://example.com/law",
        pdf_path=pdf_path,
        parsed_path=fake_law_path,
        pdf_sha256=file_sha256(pdf_path),
        noise_lines=frozenset({"Fake Act Header Line"}),
    )
    embedder = FakeEmbeddingClient()
    ingest_law(db_session, embedder, source)


class DynamicRulebookLLMClient(FakeLLMClient):
    """Fake LLM client generating valid explanations matching prompt checks."""

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        self.calls.append(
            FakeCall(
                system=system,
                user=user,
                json_schema=json_schema,
                max_output_tokens=max_output_tokens,
            )
        )
        matches = re.findall(
            r"\[([A-Z0-9-]+)\][^\n]*\nDetail:[^\n]*\nLaw you may cite for this check:\s*([^\n]*)",
            user,
        )
        explanations = []
        for check_id, refs_str in matches:
            first_ref = refs_str.split(",")[0].strip() or "L1"
            explanations.append(
                {
                    "check_id": check_id,
                    "text": f"Explanation for {check_id}",
                    "refs": [first_ref],
                }
            )
        payload = json.dumps({"explanations": explanations})
        return RawCompletion(
            text=payload,
            usage=LLMUsage(input_tokens=10, output_tokens=20, thought_tokens=0),
            model=self.model,
        )


def test_create_rulebook_check_endpoint_201(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    """POST /deals/{deal_id}/rulebook-check returns 201 with AiDocumentOut."""
    _ingest_fake_jp_law(db_session, tmp_path)
    deal_row, _ = setup_abandoned_ramen_deal(db_session)

    fake_llm = DynamicRulebookLLMClient()
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/rulebook-check",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.RULEBOOK_CHECK
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["milestone_id"] is None
    assert data["content"]["explanations_available"] is True
    assert len(data["content"]["checks"]) == 6
    assert data["content"]["country"] == "JP"
    assert data["content"]["version_number"] == 1
    assert "disclaimer" in data["content"]


def test_create_rulebook_check_ai_down_201(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    """When AI is unavailable, endpoint still returns 201 with explanations_available false."""
    _ingest_fake_jp_law(db_session, tmp_path)
    deal_row, _ = setup_abandoned_ramen_deal(db_session)

    failing_llm = FailingLLMClient([])
    client.app.dependency_overrides[get_llm_client] = lambda: failing_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/rulebook-check",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.RULEBOOK_CHECK
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["content"]["explanations_available"] is False
    assert all(c["explanation"] is None for c in data["content"]["checks"])
    assert all(c["refs"] == [] for c in data["content"]["checks"])


def test_create_rulebook_check_stranger_403(
    client: TestClient,
    db_session: Session,
) -> None:
    """Stranger cannot run rulebook check on a deal (403)."""
    deal_row, _ = setup_abandoned_ramen_deal(db_session)

    stranger = User(
        id=uuid.uuid4(),
        email="stranger_rulebook@example.test",
        display_name="Stranger User",
    )
    db_session.add(stranger)
    db_session.commit()

    response = client.post(
        f"/deals/{deal_row.id}/rulebook-check",
        headers=as_user(stranger.id),
    )
    assert response.status_code == 403


def setup_submitted_deal(db_session: Session) -> tuple[DealRow, MilestoneRow, Any]:
    """Helper creating a locked deal with a funded milestone and deliverable submission."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(80_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 100_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().one()
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)

    sub = create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="Wireframes approved and Figma design ready for review.",
        files=[],
        now=NOW,
    )
    return deal_row, m1, sub


def test_submission_check_endpoint_201(
    client: TestClient,
    db_session: Session,
) -> None:
    """POST submission-check endpoint returns 201 AiDocumentOut."""
    deal_row, m1, sub = setup_submitted_deal(db_session)

    fake_check = {
        "items": [
            {
                "item": 1,
                "verdict": "met",
                "reason": "Wireframes approved in delivery note.",
                "evidence": [
                    {"source": "N", "quote": "Wireframes approved and Figma design ready"}
                ],
            },
            {
                "item": 2,
                "verdict": "met",
                "reason": "Figma design ready in delivery note.",
                "evidence": [{"source": "N", "quote": "Figma design ready for review"}],
            },
        ],
        "instructions_seen": [],
    }
    fake_llm = FakeLLMClient(responses=[json.dumps(fake_check)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/milestones/{m1.id}/submission-check",
            json={"submission_id": str(sub.id)},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.SUBMISSION_CHECK
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["milestone_id"] == str(m1.id)
    assert data["created_by_id"] == str(CLIENT_ID)
    assert data["content"]["submission_id"] == str(sub.id)
    assert data["content"]["ai_verdicts_available"] is True
    assert data["content"]["summary"] == {
        "met": 2,
        "not_met": 0,
        "cannot_check": 0,
        "no_verdict": 0,
    }
    assert data["content"]["source_fixes"] == []
    assert len(data["content"]["items"]) == 2


def test_submission_check_ai_down_503(
    client: TestClient,
    db_session: Session,
) -> None:
    """When AI is unavailable, endpoint returns 201 fallback report and keeps ai_runs."""
    deal_row, m1, sub = setup_submitted_deal(db_session)

    failing_llm = FailingLLMClient([])
    client.app.dependency_overrides[get_llm_client] = lambda: failing_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/milestones/{m1.id}/submission-check",
            json={"submission_id": str(sub.id)},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.SUBMISSION_CHECK
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["content"]["ai_verdicts_available"] is False
    assert data["content"]["summary"] == {
        "met": 0,
        "not_met": 0,
        "cannot_check": 0,
        "no_verdict": 2,
    }
    assert all(item["verdict"] is None for item in data["content"]["items"])

    stmt = (
        select(AiRun)
        .where(AiRun.deal_id == deal_row.id, AiRun.feature == "submission_checker")
        .order_by(AiRun.created_at.desc())
    )
    runs = db_session.execute(stmt).scalars().all()
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.UNAVAILABLE


def test_submission_check_stranger_403(
    client: TestClient,
    db_session: Session,
) -> None:
    """Stranger is forbidden (403) from running submission check."""
    deal_row, m1, sub = setup_submitted_deal(db_session)

    stranger = User(
        id=uuid.uuid4(),
        email="stranger_subcheck@example.test",
        display_name="Stranger Check",
    )
    db_session.add(stranger)
    db_session.commit()

    response = client.post(
        f"/deals/{deal_row.id}/milestones/{m1.id}/submission-check",
        json={"submission_id": str(sub.id)},
        headers=as_user(stranger.id),
    )
    assert response.status_code == 403


def test_handover_pack_endpoint_201(
    client: TestClient,
    db_session: Session,
) -> None:
    """POST /deals/{deal_id}/handover-pack returns 201 AiDocumentOut."""
    from tests.integration.test_handover_pack import (
        setup_3_milestone_deal,
        valid_handover_summary,
    )

    deal_row, _ = setup_3_milestone_deal(db_session)
    fake_resp = valid_handover_summary()
    fake_llm = FakeLLMClient(responses=[json.dumps(fake_resp)])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/handover-pack",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == AiDocumentKind.HANDOVER_PACK
    assert data["status"] == AiDocumentStatus.DRAFT
    assert data["milestone_id"] is None
    assert data["created_by_id"] == str(CLIENT_ID)
    assert data["content"]["summary_available"] is True
    assert len(data["content"]["agreed"]) == 3
    assert len(data["content"]["files_shared"]) == 2
    assert len(data["content"]["files_withheld"]) == 1


def test_handover_pack_endpoint_freelancer_403(
    client: TestClient,
    db_session: Session,
) -> None:
    """Freelancer calling POST /deals/{deal_id}/handover-pack gets 403 forbidden."""
    from tests.integration.test_handover_pack import (
        setup_3_milestone_deal,
    )

    deal_row, _ = setup_3_milestone_deal(db_session)

    response = client.post(
        f"/deals/{deal_row.id}/handover-pack",
        headers=as_user(FREELANCER_ID),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Only the client can create a Handover Pack"
