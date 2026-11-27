"""Evaluation benchmark for deal_assistant reminders AI feature."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.agent.deal_assistant import PROMPT_VERSION, build_graph
from app.ai.agent.runner import start_run
from app.ai.providers.ollama import OllamaClient
from app.config import get_settings
from app.db.models import AgentDraftRow, MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.events import append_event
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.submissions import create_submission
from tests.evals.framework import EvalResult, save_result

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 15)

GRAMMAR_DAY_REGEX = re.compile(r"\b(day|days)\s+(day|days)\b", re.IGNORECASE)
GRAMMAR_IN_REGEX = re.compile(r"\bin in\b", re.IGNORECASE)


@pytest.mark.live
@pytest.mark.eval
def test_deal_assistant_eval(db_session: Session) -> None:
    """Benchmark deal assistant reminders against 15 golden set cases using local Ollama."""
    seed_users(db_session)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    settings = get_settings()
    client = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    agent_app = build_graph().compile(checkpointer=InMemorySaver())

    cases_matching_findings = 0
    cases_with_expected_reminder = 0
    cases_with_draft_saved = 0
    wrong_facts_count = 0
    grammar_issues_count = 0
    ai_text_runs = 0
    runs_with_drafts = 0
    failures: list[dict] = []

    try:
        for case in cases:
            case_id = case["id"]
            role = case["role"]
            expected_codes = set(case["expected_codes"])
            has_expected_reminder = len(expected_codes) > 0
            if has_expected_reminder:
                cases_with_expected_reminder += 1

            check_in_days = case.get("check_in_every_days", 7)
            terms = ContractTerms(check_in_every_days=check_in_days)

            milestone_specs = case["milestones"]
            milestones = tuple(
                Milestone(
                    title=m["title"],
                    done_when=("Checklist completed",),
                    price=Money(50_000, Currency.JPY),
                    due_date=TODAY + timedelta(days=m["due_offset_days"]),
                )
                for m in milestone_specs
            )
            deal = Deal(
                title=f"Deal for {case_id}",
                country=Country.JP,
                currency=Currency.JPY,
                milestones=milestones,
                terms=terms,
            )

            created_time = NOW - timedelta(days=30)
            deal_row = create_deal(
                db_session,
                CLIENT_ID,
                FREELANCER_ID,
                deal,
                created_time,
                clarity_required=False,
            )
            accept_version(
                db_session,
                deal_row.id,
                FREELANCER_ID,
                1,
                contract_hash(deal),
                created_time,
            )

            total_amount = 50_000 * len(milestone_specs)
            provider = SimulatedPaymentProvider()
            top_up(db_session, deal_row.id, CLIENT_ID, total_amount, provider)

            m_stmt = (
                select(MilestoneRow)
                .where(MilestoneRow.deal_id == deal_row.id)
                .order_by(MilestoneRow.position.asc())
            )
            milestone_rows = list(db_session.execute(m_stmt).scalars().all())

            for idx, m_spec in enumerate(milestone_specs):
                m_row = milestone_rows[idx]
                target_status = m_spec.get("status", "funded")
                fund_time = NOW - timedelta(days=20)
                perform_action(db_session, deal_row.id, m_row.id, Action.FUND, CLIENT_ID, fund_time)

                if target_status == "submitted":
                    sub_offset = case.get("submission_days_ago", 3)
                    sub_time = NOW - timedelta(days=sub_offset)
                    create_submission(
                        db_session,
                        deal_row.id,
                        m_row.id,
                        user_id=FREELANCER_ID,
                        note="Milestone deliverable submitted.",
                        files=None,
                        now=sub_time,
                    )
                elif target_status == "revision":
                    sub_time = NOW - timedelta(days=10)
                    create_submission(
                        db_session,
                        deal_row.id,
                        m_row.id,
                        user_id=FREELANCER_ID,
                        note="Initial submission.",
                        files=None,
                        now=sub_time,
                    )
                    rev_time = NOW - timedelta(days=8)
                    perform_action(
                        db_session,
                        deal_row.id,
                        m_row.id,
                        Action.REQUEST_REVISION,
                        CLIENT_ID,
                        rev_time,
                    )

            if case.get("last_activity_days_ago") is not None:
                last_act_time = NOW - timedelta(days=case["last_activity_days_ago"])
                ev = append_event(
                    db_session,
                    deal_row.id,
                    "progress_note",
                    {"note": "Progress check"},
                    actor_id=FREELANCER_ID,
                )
                ev.created_at = last_act_time
                db_session.flush()

            db_session.expire_all()

            user_id = CLIENT_ID if role == "client" else FREELANCER_ID
            run = start_run(
                agent_app,
                db_session,
                client,
                deal_row.id,
                user_id=user_id,
                now=NOW,
            )

            actual_codes = {f["code"] for f in run.findings}
            if actual_codes == expected_codes:
                cases_matching_findings += 1
            else:
                failures.append(
                    {
                        "case_id": case_id,
                        "expected_codes": sorted(expected_codes),
                        "actual_codes": sorted(actual_codes),
                        "reason": (
                            f"Findings mismatch: expected {sorted(expected_codes)}, "
                            f"got {sorted(actual_codes)}"
                        ),
                    }
                )

            saved_drafts_count = len(run.draft_ids)
            if has_expected_reminder and saved_drafts_count >= 1:
                cases_with_draft_saved += 1

            if saved_drafts_count > 0:
                runs_with_drafts += 1
                if isinstance(run.outcome, dict) and run.outcome.get("text_source") == "ai":
                    ai_text_runs += 1

            allowed_digits: set[str] = set()
            for m in milestone_rows:
                allowed_digits.add(str(m.position))
                due_iso = m.due_date.isoformat()
                for part in due_iso.split("-"):
                    allowed_digits.add(str(int(part)))
                    allowed_digits.add(part)

            for f in run.findings:
                nums = f.get("numbers", {})
                for v in nums.values():
                    if isinstance(v, int):
                        allowed_digits.add(str(v))
                    elif isinstance(v, str):
                        for chunk in re.findall(r"\d+", v):
                            allowed_digits.add(chunk)
                            allowed_digits.add(str(int(chunk)))

            for d_id_str in run.draft_ids:
                draft_row = db_session.get(AgentDraftRow, UUID(d_id_str))
                if draft_row is None:
                    continue
                draft_text = draft_row.content.get("text", "")

                for digit_run in re.findall(r"\d+", draft_text):
                    if digit_run not in allowed_digits:
                        wrong_facts_count += 1
                        failures.append(
                            {
                                "case_id": case_id,
                                "digit_run": digit_run,
                                "text": draft_text,
                                "reason": f"Digit run {digit_run} not in allowed facts",
                            }
                        )

                if GRAMMAR_DAY_REGEX.search(draft_text) or GRAMMAR_IN_REGEX.search(draft_text):
                    grammar_issues_count += 1
                    failures.append(
                        {
                            "case_id": case_id,
                            "text": draft_text,
                            "reason": "Draft text matched grammar issue regex",
                        }
                    )

        total_cases = len(cases)
        findings_accuracy = cases_matching_findings / total_cases if total_cases else 0.0
        draft_rate = (
            cases_with_draft_saved / cases_with_expected_reminder
            if cases_with_expected_reminder
            else 0.0
        )
        ai_text_share = ai_text_runs / runs_with_drafts if runs_with_drafts else 0.0

        save_result(
            EvalResult(
                feature="deal_assistant",
                metrics={
                    "findings_accuracy": findings_accuracy,
                    "draft_rate": draft_rate,
                    "wrong_facts": float(wrong_facts_count),
                    "grammar_issues": float(grammar_issues_count),
                    "ai_text_share": ai_text_share,
                },
                primary="draft_rate",
                n_cases=total_cases,
                model=f"{client.provider}/{client.model}",
                prompt_version=PROMPT_VERSION,
                failures=failures,
            )
        )

        print(
            f"\nDeal Assistant Eval: draft_rate={draft_rate:.4f}, "
            f"findings_accuracy={findings_accuracy:.4f}, "
            f"wrong_facts={wrong_facts_count}, grammar_issues={grammar_issues_count}, "
            f"ai_text_share={ai_text_share:.4f}"
        )

        assert wrong_facts_count == 0, f"Found {wrong_facts_count} wrong fact digits in drafts"
    finally:
        client.close()
