"""Integration tests for AI usage, percentile latency, and reference cost aggregation."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from app.db.models import AiRun, Deal
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_run import AiRunStatus
from app.domain.country import Country
from app.domain.money import Currency
from app.services.ai_usage import usage_summary

SINCE = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
UNTIL = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
IN_WINDOW = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
BEFORE_WINDOW = datetime(2026, 10, 31, 23, 59, tzinfo=UTC)
AFTER_WINDOW = datetime(2026, 12, 1, 0, 1, tzinfo=UTC)


def _make_deal(session: Session, title: str) -> Deal:
    deal = Deal(
        id=uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title=title,
        country=Country.IN,
        currency=Currency.INR,
    )
    session.add(deal)
    session.flush()
    return deal


def _add_run(
    session: Session,
    *,
    feature: str,
    status: AiRunStatus,
    latency_ms: int,
    input_tokens: int,
    output_tokens: int,
    thought_tokens: int,
    created_at: datetime,
    deal_id: UUID | None = None,
    provider: str = "ollama",
    model: str = "qwen3:4b",
    cost_micro_usd: int = 0,
) -> AiRun:
    run = AiRun(
        id=uuid4(),
        feature=feature,
        prompt_version="v1",
        provider=provider,
        model=model,
        status=status,
        attempts=1,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thought_tokens=thought_tokens,
        cost_micro_usd=cost_micro_usd,
        latency_ms=latency_ms,
        deal_id=deal_id,
        created_at=created_at,
    )
    session.add(run)
    session.flush()
    return run


def test_usage_summary_aggregates_features_percentiles_and_deals(db_session: Session) -> None:
    """Verify counts, ok_rate, p50/p95, reference costs, deal median, and window filtering."""
    seed_users(db_session)
    deal_a = _make_deal(db_session, "Deal A")
    deal_b = _make_deal(db_session, "Deal B")
    deal_c = _make_deal(db_session, "Deal C")
    deal_outside = _make_deal(db_session, "Deal Outside")

    # Feature 1: clarity_gate (5 runs -> sorted first)
    # Latencies [100, 200, 300, 400, 1000] -> p50 = 300, p95 = 880
    # Per-run ref cost: 1000*0.3 + (400+100)*2.5 = 300 + 1250 = 1550
    clarity_specs = [
        (100, AiRunStatus.OK, deal_a.id),
        (200, AiRunStatus.OK, deal_a.id),
        (300, AiRunStatus.OK, deal_b.id),
        (400, AiRunStatus.OK, None),
        (1000, AiRunStatus.INVALID_OUTPUT, None),
    ]
    for latency_ms, status, deal_id in clarity_specs:
        _add_run(
            db_session,
            feature="clarity_gate",
            status=status,
            latency_ms=latency_ms,
            input_tokens=1_000,
            output_tokens=400,
            thought_tokens=100,
            created_at=IN_WINDOW,
            deal_id=deal_id,
        )

    # Feature 2: evidence_pack (3 runs -> sorted second)
    # Latencies [500, 1500, 2500] -> p50 = 1500, p95 = 2400
    evidence_specs = [
        (500, AiRunStatus.OK, 2_000, 800, 200, deal_b.id, "ollama", 0),
        (1500, AiRunStatus.OK, 4_000, 1_600, 400, deal_c.id, "ollama", 0),
        (2500, AiRunStatus.UNAVAILABLE, 3_000, 1_200, 300, deal_c.id, "gemini", 4_650),
    ]
    for latency_ms, status, inp, out, thought, deal_id, provider, cost in evidence_specs:
        _add_run(
            db_session,
            feature="evidence_pack",
            status=status,
            latency_ms=latency_ms,
            input_tokens=inp,
            output_tokens=out,
            thought_tokens=thought,
            created_at=IN_WINDOW,
            deal_id=deal_id,
            provider=provider,
            cost_micro_usd=cost,
        )

    # Out-of-window rows must be ignored
    _add_run(
        db_session,
        feature="clarity_gate",
        status=AiRunStatus.OK,
        latency_ms=99_999,
        input_tokens=50_000,
        output_tokens=50_000,
        thought_tokens=0,
        created_at=BEFORE_WINDOW,
        deal_id=deal_outside.id,
    )
    _add_run(
        db_session,
        feature="chat_to_deal",
        status=AiRunStatus.OK,
        latency_ms=99_999,
        input_tokens=50_000,
        output_tokens=50_000,
        thought_tokens=0,
        created_at=AFTER_WINDOW,
        deal_id=deal_outside.id,
    )

    summary = usage_summary(db_session, since=SINCE, until=UNTIL)

    assert summary.since == SINCE
    assert summary.until == UNTIL
    assert [f.feature for f in summary.features] == ["clarity_gate", "evidence_pack"]

    clarity = summary.features[0]
    assert clarity.runs == 5
    assert clarity.ok == 4
    assert clarity.by_status == {"invalid_output": 1, "ok": 4}
    assert clarity.ok_rate == pytest.approx(0.8)
    assert clarity.latency_p50_ms == 300
    assert clarity.latency_p95_ms == 880
    assert clarity.avg_input_tokens == 1_000
    assert clarity.avg_output_tokens == 400
    assert clarity.cost_micro_usd == 0
    assert clarity.reference_cost_micro_usd == 7_750

    evidence = summary.features[1]
    assert evidence.runs == 3
    assert evidence.ok == 2
    assert evidence.by_status == {"ok": 2, "unavailable": 1}
    assert evidence.ok_rate == pytest.approx(2 / 3)
    assert evidence.latency_p50_ms == 1_500
    assert evidence.latency_p95_ms == 2_400
    assert evidence.avg_input_tokens == 3_000
    assert evidence.avg_output_tokens == 1_200
    assert evidence.cost_micro_usd == 4_650
    assert evidence.reference_cost_micro_usd == 13_950

    assert summary.total_runs == 8
    assert summary.total_cost_micro_usd == 4_650
    assert summary.total_reference_cost_micro_usd == 21_700

    # Deal ref costs: deal_a=3100, deal_b=1550+3100=4650, deal_c=6200+4650=10850
    assert summary.deals_with_ai == 3
    assert summary.reference_cost_per_deal_micro_usd == 4_650


def test_usage_summary_runs_without_deal_do_not_count_in_per_deal(db_session: Session) -> None:
    """Runs with deal_id=None contribute to feature totals but leave deals_with_ai at 0."""
    _add_run(
        db_session,
        feature="chat_to_deal",
        status=AiRunStatus.OK,
        latency_ms=250,
        input_tokens=1_000,
        output_tokens=400,
        thought_tokens=100,
        created_at=IN_WINDOW,
        deal_id=None,
    )

    summary = usage_summary(db_session, since=SINCE, until=UNTIL)

    assert summary.total_runs == 1
    assert summary.total_reference_cost_micro_usd == 1_550
    assert summary.deals_with_ai == 0
    assert summary.reference_cost_per_deal_micro_usd == 0


def test_usage_summary_empty_window_returns_zeros(db_session: Session) -> None:
    """An empty window returns zeroed totals and an empty feature list."""
    _add_run(
        db_session,
        feature="clarity_gate",
        status=AiRunStatus.OK,
        latency_ms=100,
        input_tokens=1_000,
        output_tokens=500,
        thought_tokens=0,
        created_at=IN_WINDOW,
    )

    empty_since = datetime(2020, 1, 1, 0, 0, tzinfo=UTC)
    empty_until = datetime(2020, 1, 2, 0, 0, tzinfo=UTC)
    summary = usage_summary(db_session, since=empty_since, until=empty_until)

    assert summary.since == empty_since
    assert summary.until == empty_until
    assert summary.features == []
    assert summary.total_runs == 0
    assert summary.total_cost_micro_usd == 0
    assert summary.total_reference_cost_micro_usd == 0
    assert summary.deals_with_ai == 0
    assert summary.reference_cost_per_deal_micro_usd == 0
