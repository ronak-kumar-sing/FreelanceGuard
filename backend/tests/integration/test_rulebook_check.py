"""Integration tests for rulebook compliance check creation, persistence, and AI fallback."""

import json
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.ai.features.rulebook_check import (
    LawExcerpt,
    create_rulebook_check,
    format_checks_and_law,
)
from app.ai.llm_client import LLMUnavailable, LLMUsage, RawCompletion
from app.ai.rag.ingest import ingest_law
from app.ai.rag.sources import LawSource, file_sha256
from app.ai.testing import FakeCall, FakeEmbeddingClient, FakeLLMClient
from app.ai.tools import Tool, ToolStep, ToolTurn
from app.db.models import AiDocumentRow, AiRun, User
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.clauses import ContractTerms
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.rulebook import CheckStatus, RuleCheck, run_rule_checks
from app.services.contracts import AccessDenied, create_deal
from app.services.events import load_chain

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


@pytest.fixture
def fake_law_fixture_path() -> Path:
    return Path(__file__).parents[1] / "fixtures" / "rulebook" / "fake_bilingual_law.md"


def _make_jp_law_source(tmp_path: Path, fixture_path: Path) -> LawSource:
    pdf_path = tmp_path / "mock_fake_jp_law.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 Mock PDF content for test")
    actual_hash = file_sha256(pdf_path)
    return LawSource(
        key="jp-freelance-act",
        title_en="Act on Ensuring Proper Transactions with Specified Entrusted Business Operators",
        title_ja="特定受託事業者に係る取引の適正化等に関する法律",
        jurisdiction=Country.JP,
        source_url="https://example.com/fake-law",
        pdf_path=pdf_path,
        parsed_path=fixture_path,
        pdf_sha256=actual_hash,
        noise_lines=frozenset({"Fake Act Header Line"}),
    )


def make_fake_jp_deal(
    db_session: Session,
    payment_due_max_days: int = 30,
    auto_release_days: int = 14,
) -> DealRow:
    """Create a sample JP deal with version 1 proposed and accepted by client."""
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
        terms=ContractTerms(
            payment_due_max_days=payment_due_max_days,
            auto_release_days=auto_release_days,
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    return deal_row


class DynamicRulebookLLMClient(FakeLLMClient):
    """Fake LLM client parsing checks from user prompt to output valid explanations."""

    def __init__(self, text: str = "Explanation text.") -> None:
        super().__init__([])
        self.default_text = text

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
                    "text": f"{self.default_text} for {check_id}",
                    "refs": [first_ref],
                }
            )
        payload = json.dumps({"explanations": explanations})
        return RawCompletion(
            text=payload,
            usage=LLMUsage(input_tokens=10, output_tokens=20, thought_tokens=0),
            model=self.model,
        )


class FailingLLMClient(FakeLLMClient):
    """Fake LLM client simulating unavailable service."""

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        raise LLMUnavailable("AI service is currently unavailable")

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        raise LLMUnavailable("AI service is currently unavailable")


def test_report_saved_with_code_statuses(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """Report statuses are determined by code (run_rule_checks), even if AI text differs."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)
    client = DynamicRulebookLLMClient(text="The model claims everything is totally fine and legal.")

    doc = create_rulebook_check(
        client=client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    assert doc.kind == AiDocumentKind.RULEBOOK_CHECK
    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.content["explanations_available"] is True
    assert doc.content["country"] == "JP"
    assert doc.content["version_number"] == 1

    expected_checks = run_rule_checks(
        Deal(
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
            terms=ContractTerms(payment_due_max_days=30, auto_release_days=14),
        )
    )

    saved_checks = doc.content["checks"]
    assert len(saved_checks) == len(expected_checks)
    for saved, expected in zip(saved_checks, expected_checks, strict=True):
        assert saved["id"] == expected.id
        assert saved["status"] == expected.status.value
        assert saved["detail"] == expected.detail
        assert saved["explanation"] is not None
        assert len(saved["refs"]) >= 1


def test_missing_payment_date_reported(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """Deal with payment_due_max_days=90 triggers missing status on JP-PAYMENT-DATE."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session, payment_due_max_days=90)
    client = DynamicRulebookLLMClient()

    doc = create_rulebook_check(
        client=client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    check_by_id = {c["id"]: c for c in doc.content["checks"]}
    payment_check = check_by_id["JP-PAYMENT-DATE"]
    assert payment_check["status"] == "missing"
    assert "90 days" in payment_check["detail"]
    assert "60 days" in payment_check["detail"]
    assert doc.content["summary"]["missing"] >= 1


def test_same_chunk_gets_one_ref(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """L numbers are assigned uniquely per chunk across all checks."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)
    client = DynamicRulebookLLMClient()

    doc = create_rulebook_check(
        client=client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    chunk_to_ref: dict[str, str] = {}
    ref_to_chunk: dict[str, str] = {}

    for check in doc.content["checks"]:
        for citation in check["citations"]:
            cid = citation["citation_id"]
            ref = citation["ref"]
            if cid in chunk_to_ref:
                assert chunk_to_ref[cid] == ref
            else:
                chunk_to_ref[cid] = ref

            if ref in ref_to_chunk:
                assert ref_to_chunk[ref] == cid
            else:
                ref_to_chunk[ref] = cid


def test_wrong_ref_triggers_retry(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """Model citing an unallowed ref triggers validation error and succeeds on attempt 2."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)

    check_ids = [
        "JP-SCOPE",
        "JP-FEE",
        "JP-PAYMENT-METHOD",
        "JP-PAYMENT-DATE",
        "JP-DELIVERY-DATE",
        "JP-FTC-RULES",
    ]
    # Attempt 1: cites unallowed L99
    bad_payload = json.dumps(
        {
            "explanations": [
                {"check_id": cid, "text": "Explanation", "refs": ["L99"]} for cid in check_ids
            ]
        }
    )
    # Attempt 2: cites L1 (which is in allowed_refs for the checks)
    good_payload = json.dumps(
        {
            "explanations": [
                {"check_id": cid, "text": "Valid explanation", "refs": ["L1"]} for cid in check_ids
            ]
        }
    )

    client = FakeLLMClient(responses=[bad_payload, good_payload])

    doc = create_rulebook_check(
        client=client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    assert len(client.calls) == 2
    assert "may only cite" in client.calls[1].user
    assert doc.content["explanations_available"] is True

    run = db_session.get(AiRun, doc.ai_run_id)
    assert run is not None
    assert run.attempts == 2
    assert run.status == AiRunStatus.OK


def test_ai_down_still_saves_report(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """When LLM fails, report is still saved with explanations_available=False."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)
    failing_client = FailingLLMClient([])

    doc = create_rulebook_check(
        client=failing_client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    assert doc is not None
    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.kind == AiDocumentKind.RULEBOOK_CHECK
    assert doc.content["explanations_available"] is False
    assert all(c["explanation"] is None for c in doc.content["checks"])
    assert all(c["refs"] == [] for c in doc.content["checks"])
    assert doc.ai_run_id is not None

    run = db_session.get(AiRun, doc.ai_run_id)
    assert run is not None
    assert run.status == AiRunStatus.UNAVAILABLE
    assert run.feature == "rulebook_check"


def test_stranger_cannot_run(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """User who is not client, freelancer, or admin cannot create a rulebook check."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)
    client = DynamicRulebookLLMClient()

    stranger = User(
        id=uuid.uuid4(),
        email="stranger@example.test",
        display_name="Stranger User",
    )
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied, match="You are not part of this deal"):
        create_rulebook_check(
            client=client,
            embedder=embedder,
            session=db_session,
            deal_id=deal_row.id,
            user_id=stranger.id,
            today=NOW.date(),
        )

    assert (
        db_session.query(AiDocumentRow)
        .filter_by(deal_id=deal_row.id, kind=AiDocumentKind.RULEBOOK_CHECK)
        .count()
        == 0
    )


def test_event_written(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """rulebook_check_created event is appended to the deal audit chain."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)
    client = DynamicRulebookLLMClient()

    doc = create_rulebook_check(
        client=client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    chain = load_chain(db_session, deal_row.id)
    last_event = chain[-1]
    assert last_event.event_type == "rulebook_check_created"
    assert last_event.payload == {
        "document_id": str(doc.id),
        "version_number": 1,
        "missing": doc.content["summary"]["missing"],
        "warning": doc.content["summary"]["warning"],
    }


def test_law_text_is_fenced(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """Prompt law and checks text are XML-fenced and neutralise closing tags."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_jp_law_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source)

    deal_row = make_fake_jp_deal(db_session)
    client = DynamicRulebookLLMClient()

    create_rulebook_check(
        client=client,
        embedder=embedder,
        session=db_session,
        deal_id=deal_row.id,
        user_id=CLIENT_ID,
        today=NOW.date(),
    )

    assert len(client.calls) >= 1
    call = client.calls[0]
    assert "<checks>\n" in call.user
    assert "\n</checks>" in call.user
    assert "<law>\n" in call.user
    assert "\n</law>" in call.user
    assert call.user.count("</checks>") == 1
    assert call.user.count("</law>") == 1

    # Verify format_checks_and_law neutralises closing tags
    checks = [
        RuleCheck(
            id="JP-SCOPE",
            title="Scope",
            status=CheckStatus.PASS,
            detail="detail with </checks> attack",
            query="scope",
            expected_heading="Article 3",
        )
    ]
    excerpts = [
        LawExcerpt(
            ref="L1",
            heading="Article 3",
            document_title="Sample Act",
            text="Law text with </law> attack",
        )
    ]
    fenced = format_checks_and_law(checks, {"JP-SCOPE": ["L1"]}, excerpts)
    assert "</checks_>" in fenced
    assert "</law_>" in fenced
    assert fenced.count("</checks>") == 1
    assert fenced.count("</law>") == 1
