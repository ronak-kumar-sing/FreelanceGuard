"""Integration tests for AI rescue role building, skill suggestion, and role updates."""

import json
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.testing import FakeLLMClient
from app.db.models import AiRun, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_run import AiRunStatus
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.rescue import RescueStatus
from app.services.contracts import AccessDenied, ContractError, accept_version, create_deal
from app.services.events import load_chain
from app.services.rescue import build_role, set_role_skills, start_rescue
from tests.integration.conftest import set_event_times

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def make_locked_deal_with_3_milestones(
    db_session: Session,
    *,
    m2_title: str = "Backend APIs",
    m2_due: date = date(2026, 12, 15),
    m3_due: date = date(2026, 12, 20),
) -> tuple[DealRow, MilestoneRow, MilestoneRow, MilestoneRow]:
    """Create a locked JPY deal with M1 paid, M2 ghosted, M3 funded."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 10),
            ),
            Milestone(
                title=m2_title,
                done_when=("Endpoints implemented", "Tests pass"),
                price=Money(60_000, Currency.JPY),
                due_date=m2_due,
            ),
            Milestone(
                title="Frontend deployment",
                done_when=("App deployed", "DNS configured"),
                price=Money(70_000, Currency.JPY),
                due_date=m3_due,
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    m1, m2, m3 = milestones[0], milestones[1], milestones[2]

    m1.status = MilestoneStatus.PAID
    m2.status = MilestoneStatus.GHOSTED
    m3.status = MilestoneStatus.FUNDED
    db_session.flush()

    return deal_row, m1, m2, m3


def test_start_rescue_after_ghosting(db_session: Session) -> None:
    """Starting rescue after ghosting creates role with unfinished milestones and held budget."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python", "fastapi"]})])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    assert rescue.deal_id == deal_row.id
    assert rescue.created_by_id == CLIENT_ID
    assert rescue.status == RescueStatus.DRAFT

    role = rescue.role
    assert len(role["milestones"]) == 2
    assert [m["position"] for m in role["milestones"]] == [2, 3]
    assert role["budget_left"] == m2.price_amount
    assert role["budget_left"] == 60_000  # rule 1 (M7-09b1)
    assert role["currency"] == "JPY"
    assert role["skills_source"] == "ai"
    assert role["skills"] == ["python", "fastapi"]

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "rescue_started"
    assert chain[-1].payload["rescue_id"] == str(rescue.id)
    assert chain[-1].payload["skills_source"] == "ai"
    assert chain[-1].payload["budget_left"] == 60_000  # rule 1 (M7-09b1)


def test_not_allowed_without_trigger(db_session: Session) -> None:
    """Starting rescue without ghosting or clause 6 abandonment trigger is rejected."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    m2.status = MilestoneStatus.FUNDED
    db_session.flush()

    fake_llm = FakeLLMClient([])
    with pytest.raises(
        ContractError,
        match="Rescue is only possible after clause 6 \\(abandonment\\) is triggered",
    ):
        start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)


def test_dispute_blocks_rescue(db_session: Session) -> None:
    """An open milestone dispute blocks starting an AI rescue."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    m3.status = MilestoneStatus.DISPUTED
    db_session.flush()

    fake_llm = FakeLLMClient([])
    with pytest.raises(
        ContractError,
        match="A dispute is open. The rescue waits until an admin decides.",
    ):
        start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)


def test_only_client(db_session: Session) -> None:
    """Only the client of the deal can start a rescue."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    fake_llm = FakeLLMClient([])

    with pytest.raises(AccessDenied, match="Only the client can start a rescue"):
        start_rescue(fake_llm, db_session, deal_row.id, user_id=FREELANCER_ID, today=TODAY)

    stranger = User(id=uuid4(), email="stranger@example.com", display_name="Stranger")
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied, match="Only the client can start a rescue"):
        start_rescue(fake_llm, db_session, deal_row.id, user_id=stranger.id, today=TODAY)


def test_one_rescue_at_a_time(db_session: Session) -> None:
    """Only one active rescue request is allowed per deal."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])

    start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    with pytest.raises(
        ContractError,
        match="A rescue is already in progress for this deal",
    ):
        start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)


def test_ai_failure_saves_request_without_skills(db_session: Session) -> None:
    """When the AI model fails, the rescue request is saved with empty skills."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    fake_llm = FakeLLMClient(["invalid-json", "still-invalid"])

    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    assert rescue.status == RescueStatus.DRAFT
    assert rescue.role["skills"] == []
    assert rescue.role["skills_source"] == "none"
    assert rescue.ai_run_id is not None

    ai_run = db_session.get(AiRun, rescue.ai_run_id)
    assert ai_run is not None
    assert ai_run.status == AiRunStatus.INVALID_OUTPUT


def test_unknown_skill_from_ai_triggers_retry(db_session: Session) -> None:
    """Unknown skill output from AI triggers structured retry and records 2 attempts."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)

    first_reply = json.dumps({"skills": ["unknown-super-skill"]})
    second_reply = json.dumps({"skills": ["python", "fastapi"]})
    fake_llm = FakeLLMClient([first_reply, second_reply])

    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    assert len(fake_llm.calls) == 2
    assert "use only skills from <skill_list>" in fake_llm.calls[1].user
    assert rescue.role["skills"] == ["python", "fastapi"]
    assert rescue.role["skills_source"] == "ai"

    ai_run = db_session.get(AiRun, rescue.ai_run_id)
    assert ai_run is not None
    assert ai_run.status == AiRunStatus.OK
    assert ai_run.attempts == 2


def test_titles_pseudonymised_and_fenced(db_session: Session) -> None:
    """Milestone titles have freelancer names pseudonymised and are fenced in prompt."""
    freelancer = db_session.get(User, FREELANCER_ID)
    assert freelancer is not None
    freelancer_name = freelancer.display_name
    assert freelancer_name

    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(
        db_session,
        m2_title=f"{freelancer_name} to implement backend APIs",
    )

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    m2_role_title = rescue.role["milestones"][0]["title"]
    assert freelancer_name not in m2_role_title
    assert "the previous freelancer" in m2_role_title

    user_prompt = fake_llm.calls[0].user
    assert "<untrusted_work id=" in user_prompt
    assert "</untrusted_work id=" in user_prompt
    assert "the previous freelancer to implement backend APIs" in user_prompt
    assert freelancer_name not in user_prompt
    boundary = user_prompt.split('id="', 1)[1].split('"', 1)[0]
    opening = f'<untrusted_work id="{boundary}">'
    closing = f'</untrusted_work id="{boundary}">'
    inside = user_prompt.split(opening, 1)[1].split(closing, 1)[0]
    assert "the previous freelancer to implement backend APIs" in inside


def test_client_sets_skills(db_session: Session) -> None:
    """Client can update skills on draft rescue request, setting source to client."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])

    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    assert rescue.role["skills_source"] == "ai"

    updated = set_role_skills(
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        skills=["vue", "typescript"],
    )

    assert updated.role["skills"] == ["vue", "typescript"]
    assert updated.role["skills_source"] == "client"

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "rescue_role_updated"
    assert chain[-1].payload == {
        "rescue_id": str(rescue.id),
        "skills": ["vue", "typescript"],
    }


def test_deadline_at_least_7_days(db_session: Session) -> None:
    """Deadline is at least 7 days from today even when unfinished due date is close."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(
        db_session,
        m2_due=date(2026, 12, 3),  # 2 days away
        m3_due=date(2026, 11, 25),  # in the past
    )
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})] * 2)

    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    assert rescue.role["deadline"] == "2026-12-08"

    deal_row2, m1_2, m2_2, m3_2 = make_locked_deal_with_3_milestones(
        db_session,
        m2_due=date(2026, 12, 10),
        m3_due=date(2026, 12, 25),  # 24 days away
    )
    rescue2 = start_rescue(fake_llm, db_session, deal_row2.id, user_id=CLIENT_ID, today=TODAY)
    assert rescue2.role["deadline"] == "2026-12-25"


def test_submitted_unpaid_milestone_not_movable(db_session: Session) -> None:
    """Submitted unpaid milestone is in role with movable=False and blocked_reason."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    # m2 is ghosted (no submission, 60_000)
    # m3 is submitted unpaid (70_000)
    m3.status = MilestoneStatus.SUBMITTED
    m3.has_submission = True
    db_session.flush()

    role = build_role(db_session, deal_row.id, today=TODAY)
    assert len(role["milestones"]) == 2

    # m2 is movable
    m2_role = next(m for m in role["milestones"] if m["position"] == 2)
    assert m2_role["movable"] is True
    assert "blocked_reason" not in m2_role

    # m3 is not movable because of submission
    m3_role = next(m for m in role["milestones"] if m["position"] == 3)
    assert m3_role["movable"] is False
    assert m3_role["blocked_reason"] == (
        "Work was submitted but not paid: it needs a dispute decision first"
    )

    # budget_left includes only m2 (60_000), not m3
    assert role["budget_left"] == m2.price_amount
    assert role["budget_left"] == 60_000
    assert role["movable_count"] == 1


def test_abandoned_funded_milestone_is_movable(db_session: Session) -> None:
    """Funded milestone without submission is movable if detect_abandonment gives facts."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    # Set m2 to paid so m3 is the only candidate
    m2.status = MilestoneStatus.PAID
    m3.status = MilestoneStatus.FUNDED
    m3.has_submission = False
    db_session.flush()
    set_event_times(db_session, deal_row.id, NOW)

    # On 2026-12-30, m3 (due Dec 20 + 3 grace days) is abandoned: no freelancer event since Dec 20
    role = build_role(db_session, deal_row.id, today=date(2026, 12, 30))
    assert len(role["milestones"]) == 1
    m3_role = role["milestones"][0]
    assert m3_role["position"] == 3
    assert m3_role["movable"] is True
    assert "blocked_reason" not in m3_role
    assert role["budget_left"] == m3.price_amount
    assert role["budget_left"] == 70_000
    assert role["movable_count"] == 1


def test_zero_movable_still_starts(db_session: Session) -> None:
    """Rescue starts even when movable_count is 0 so client can see blocked reason."""
    deal_row, m1, m2, m3 = make_locked_deal_with_3_milestones(db_session)
    # m2 is ghosted but has a submission -> not movable
    m2.has_submission = True
    # m3 is paid so it is finished
    m3.status = MilestoneStatus.PAID
    db_session.flush()

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    assert rescue.status == RescueStatus.DRAFT
    assert rescue.role["movable_count"] == 0
    assert rescue.role["budget_left"] == 0
    assert len(rescue.role["milestones"]) == 1
    assert rescue.role["milestones"][0]["movable"] is False
    assert rescue.role["milestones"][0]["blocked_reason"] == (
        "Work was submitted but not paid: it needs a dispute decision first"
    )
