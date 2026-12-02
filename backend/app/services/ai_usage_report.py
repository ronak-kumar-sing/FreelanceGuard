"""CLI and helpers to build docs/COSTS.md from the ai_runs table."""

import argparse
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Final

from app.ai.pricing import REFERENCE_MODEL
from app.config import get_settings
from app.db.session import make_engine, make_session_factory
from app.services.ai_usage import UsageSummary, format_micro_usd, usage_summary

logger = logging.getLogger(__name__)

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[3]
DEFAULT_OUT_PATH: Final[Path] = REPO_ROOT / "docs" / "COSTS.md"


def generate_cost_report(
    summary: UsageSummary,
    *,
    measured_on: date | None = None,
) -> str:
    """Render a Markdown cost and latency report from a UsageSummary."""
    measured_date = measured_on or summary.until.date()
    measured_line = (
        f"Measured from ai_runs on {measured_date.isoformat()}. "
        "Actual cost is ₹0 (local Ollama); "
        f'"reference" is what the same tokens would cost on {REFERENCE_MODEL}.'
    )

    lines: list[str] = [
        "# FreelanceGuard AI Costs",
        "",
        measured_line,
        "",
        f"Window: {summary.since.date().isoformat()} to {summary.until.date().isoformat()} (UTC).",
        "",
        (
            "| Feature | Runs | OK rate | p50 (ms) | p95 (ms) | "
            "Avg tokens (in / out) | Ref cost / run |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    if summary.features:
        for feat in summary.features:
            per_run_micro = round(feat.reference_cost_micro_usd / feat.runs) if feat.runs else 0
            ok_pct = f"{feat.ok_rate * 100:.1f}%"
            avg_tokens = f"{feat.avg_input_tokens} / {feat.avg_output_tokens}"
            per_run_str = format_micro_usd(per_run_micro)
            lines.append(
                f"| {feat.feature} | {feat.runs} | {ok_pct} | {feat.latency_p50_ms} | "
                f"{feat.latency_p95_ms} | {avg_tokens} | {per_run_str} |"
            )
    else:
        lines.append("| — | 0 | — | — | — | — | — |")

    lines.extend(
        [
            "",
            "## Totals",
            "",
            f"- Total runs: {summary.total_runs}",
            (
                f"- Actual total cost: {format_micro_usd(summary.total_cost_micro_usd)} "
                f"({summary.total_cost_micro_usd} micro-USD)"
            ),
            (
                f"- Reference total cost: "
                f"{format_micro_usd(summary.total_reference_cost_micro_usd)} "
                f"({summary.total_reference_cost_micro_usd} micro-USD)"
            ),
            "",
            "## Per-Deal Cost",
            "",
            f"- Deals with AI: {summary.deals_with_ai}",
            (
                "- Reference cost per deal (median): "
                f"{format_micro_usd(summary.reference_cost_per_deal_micro_usd)} "
                f"({summary.reference_cost_per_deal_micro_usd} micro-USD)"
            ),
        ]
    )

    return "\n".join(lines) + "\n"


def write_cost_report(
    summary: UsageSummary,
    out_path: Path = DEFAULT_OUT_PATH,
    *,
    measured_on: date | None = None,
) -> Path:
    """Write the Markdown cost report for summary to out_path."""
    report_text = generate_cost_report(summary, measured_on=measured_on)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report_text, encoding="utf-8")
    return out_path


def build_report_from_db(
    *,
    days: int = 30,
    out_path: Path = DEFAULT_OUT_PATH,
) -> Path:
    """Query the database for the past `days` days and write the cost report."""
    settings = get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    try:
        until = datetime.now(UTC)
        since = until - timedelta(days=days)
        with session_factory() as session:
            summary = usage_summary(session, since=since, until=until)
    finally:
        engine.dispose()
    return write_cost_report(summary, out_path=out_path, measured_on=until.date())


def _parse_days(value: str) -> int:
    days = int(value)
    if not 1 <= days <= 365:
        raise argparse.ArgumentTypeError("days must be between 1 and 365")
    return days


def main(argv: Sequence[str] | None = None) -> Path:
    """CLI entry point for generating docs/COSTS.md."""
    parser = argparse.ArgumentParser(description="Build FreelanceGuard AI cost report.")
    parser.add_argument(
        "--days",
        type=_parse_days,
        default=30,
        help="Lookback window in days (1-365, default: 30).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_PATH,
        help="Output Markdown path (default: docs/COSTS.md).",
    )
    args = parser.parse_args(argv)
    written_path = build_report_from_db(days=args.days, out_path=args.out)
    logger.info("AI cost report written to %s", written_path)
    return written_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    main()
