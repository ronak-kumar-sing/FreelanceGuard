"""Integration tests for AI run persistence and database constraints."""

from datetime import date

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AiRun
from app.domain.ai_run import AiRunStatus
from app.services.ai_runs import record_ai_run


def test_record_ai_run_saves_row(db_session: Session) -> None:
    """Test recording an AI run persists row and correct cost in database."""
    run = record_ai_run(
        session=db_session,
        feature="chat_to_deal",
        prompt_version="v1",
        provider="gemini",
        model="gemini-3.5-flash-lite",
        status=AiRunStatus.OK,
        attempts=1,
        input_tokens=1000,
        output_tokens=500,
        thought_tokens=0,
        latency_ms=250,
        on=date(2026, 11, 23),
    )
    assert run.id is not None
    assert run.cost_micro_usd == 1550

    saved = db_session.get(AiRun, run.id)
    assert saved is not None
    assert saved.cost_micro_usd == 1550
    assert saved.feature == "chat_to_deal"
    assert saved.prompt_version == "v1"
    assert saved.provider == "gemini"
    assert saved.model == "gemini-3.5-flash-lite"
    assert saved.status == AiRunStatus.OK
    assert saved.attempts == 1
    assert saved.input_tokens == 1000
    assert saved.output_tokens == 500
    assert saved.thought_tokens == 0
    assert saved.latency_ms == 250
    assert saved.error is None


def test_error_is_truncated(db_session: Session) -> None:
    """Test that error messages exceeding 500 characters are truncated to 500 chars."""
    long_error = "E" * 600
    run = record_ai_run(
        session=db_session,
        feature="clarity_gate",
        prompt_version="v1",
        provider="gemini",
        model="gemini-3.5-flash-lite",
        status=AiRunStatus.INVALID_OUTPUT,
        attempts=1,
        input_tokens=100,
        output_tokens=50,
        thought_tokens=0,
        latency_ms=120,
        on=date(2026, 11, 23),
        error=long_error,
    )
    assert run.error is not None
    assert len(run.error) == 500
    assert run.error == "E" * 500

    saved = db_session.get(AiRun, run.id)
    assert saved is not None
    assert saved.error == "E" * 500


def test_negative_tokens_rejected_by_db(db_session: Session) -> None:
    """Test that inserting negative input tokens violates database check constraint."""
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                sa.insert(AiRun).values(
                    feature="chat_to_deal",
                    prompt_version="v1",
                    provider="gemini",
                    model="gemini-3.5-flash-lite",
                    status=AiRunStatus.OK,
                    input_tokens=-1,
                )
            )
