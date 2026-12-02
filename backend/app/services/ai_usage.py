"""AI run usage, latency, and reference cost aggregation service."""

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.pricing import reference_cost_micro_usd
from app.db.models import AiRun
from app.domain.ai_run import AiRunStatus


@dataclass(frozen=True)
class FeatureUsage:
    """Aggregated AI run metrics for a single feature."""

    feature: str
    runs: int
    ok: int
    by_status: dict[str, int]
    ok_rate: float
    latency_p50_ms: int
    latency_p95_ms: int
    avg_input_tokens: int
    avg_output_tokens: int
    cost_micro_usd: int
    reference_cost_micro_usd: int


@dataclass(frozen=True)
class UsageSummary:
    """Aggregated AI run summary across all features and deals in a window."""

    since: datetime
    until: datetime
    features: list[FeatureUsage]
    total_runs: int
    total_cost_micro_usd: int
    total_reference_cost_micro_usd: int
    deals_with_ai: int
    reference_cost_per_deal_micro_usd: int


def format_micro_usd(micro_usd: int) -> str:
    """Format an integer micro-USD amount as a USD display string."""
    return f"${Decimal(micro_usd) / Decimal(1_000_000):.4f}"


def usage_summary(session: Session, *, since: datetime, until: datetime) -> UsageSummary:
    """Summarize AI run counts, status, latency percentiles, and costs over [since, until]."""
    feature_stmt = (
        sa.select(
            AiRun.feature,
            sa.func.count().label("runs"),
            sa.func.coalesce(sa.func.sum(AiRun.cost_micro_usd), 0).label("cost_micro_usd"),
            sa.func.avg(AiRun.input_tokens).label("avg_input_tokens"),
            sa.func.avg(AiRun.output_tokens).label("avg_output_tokens"),
            sa.func.percentile_cont(0.5).within_group(AiRun.latency_ms).label("latency_p50_ms"),
            sa.func.percentile_cont(0.95).within_group(AiRun.latency_ms).label("latency_p95_ms"),
        )
        .where(AiRun.created_at >= since, AiRun.created_at <= until)
        .group_by(AiRun.feature)
    )
    feature_rows = session.execute(feature_stmt).all()

    rows_stmt = sa.select(
        AiRun.feature,
        AiRun.status,
        AiRun.input_tokens,
        AiRun.output_tokens,
        AiRun.thought_tokens,
        AiRun.created_at,
        AiRun.deal_id,
    ).where(AiRun.created_at >= since, AiRun.created_at <= until)

    status_counts: dict[str, Counter[str]] = defaultdict(Counter)
    ref_cost_by_feature: dict[str, int] = defaultdict(int)
    ref_cost_by_deal: dict[UUID, int] = defaultdict(int)

    for row in session.execute(rows_stmt):
        status_key = row.status.value if isinstance(row.status, AiRunStatus) else str(row.status)
        status_counts[row.feature][status_key] += 1
        row_date = (
            row.created_at.astimezone(UTC).date()
            if row.created_at.tzinfo is not None
            else row.created_at.date()
        )
        ref_cost = reference_cost_micro_usd(
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            thought_tokens=row.thought_tokens,
            on=row_date,
        )
        ref_cost_by_feature[row.feature] += ref_cost
        if row.deal_id is not None:
            ref_cost_by_deal[row.deal_id] += ref_cost

    features: list[FeatureUsage] = []
    for agg in feature_rows:
        runs = int(agg.runs)
        by_status = dict(sorted(status_counts[agg.feature].items()))
        ok = by_status.get(AiRunStatus.OK.value, 0)
        ok_rate = ok / runs if runs > 0 else 0.0
        features.append(
            FeatureUsage(
                feature=agg.feature,
                runs=runs,
                ok=ok,
                by_status=by_status,
                ok_rate=ok_rate,
                latency_p50_ms=int(round(agg.latency_p50_ms or 0)),
                latency_p95_ms=int(round(agg.latency_p95_ms or 0)),
                avg_input_tokens=int(round(agg.avg_input_tokens or 0)),
                avg_output_tokens=int(round(agg.avg_output_tokens or 0)),
                cost_micro_usd=int(agg.cost_micro_usd),
                reference_cost_micro_usd=ref_cost_by_feature[agg.feature],
            )
        )
    features.sort(key=lambda item: (-item.runs, item.feature))

    total_runs = sum(item.runs for item in features)
    total_cost_micro_usd = sum(item.cost_micro_usd for item in features)
    total_reference_cost_micro_usd = sum(item.reference_cost_micro_usd for item in features)
    deals_with_ai = len(ref_cost_by_deal)
    reference_cost_per_deal_micro_usd = (
        int(round(statistics.median(ref_cost_by_deal.values()))) if ref_cost_by_deal else 0
    )

    return UsageSummary(
        since=since,
        until=until,
        features=features,
        total_runs=total_runs,
        total_cost_micro_usd=total_cost_micro_usd,
        total_reference_cost_micro_usd=total_reference_cost_micro_usd,
        deals_with_ai=deals_with_ai,
        reference_cost_per_deal_micro_usd=reference_cost_per_deal_micro_usd,
    )
