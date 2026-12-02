"""Unit tests for the AI cost Markdown report generator."""

from datetime import UTC, date, datetime
from pathlib import Path

from app.services.ai_usage import FeatureUsage, UsageSummary
from app.services.ai_usage_report import write_cost_report


def test_write_cost_report_contains_feature_rows_totals_and_measured_line(
    tmp_path: Path,
) -> None:
    """Generated markdown includes a row per feature, totals, per-deal cost, and measured line."""
    summary = UsageSummary(
        since=datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
        until=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        features=[
            FeatureUsage(
                feature="clarity_gate",
                runs=10,
                ok=9,
                by_status={"ok": 9, "invalid_output": 1},
                ok_rate=0.9,
                latency_p50_ms=320,
                latency_p95_ms=890,
                avg_input_tokens=1_200,
                avg_output_tokens=450,
                cost_micro_usd=0,
                reference_cost_micro_usd=15_000,
            ),
            FeatureUsage(
                feature="chat_to_deal",
                runs=4,
                ok=4,
                by_status={"ok": 4},
                ok_rate=1.0,
                latency_p50_ms=1_100,
                latency_p95_ms=2_400,
                avg_input_tokens=3_000,
                avg_output_tokens=900,
                cost_micro_usd=0,
                reference_cost_micro_usd=12_800,
            ),
        ],
        total_runs=14,
        total_cost_micro_usd=0,
        total_reference_cost_micro_usd=27_800,
        deals_with_ai=3,
        reference_cost_per_deal_micro_usd=9_200,
    )

    out_path = tmp_path / "COSTS.md"
    written = write_cost_report(summary, out_path=out_path, measured_on=date(2026, 12, 1))
    assert written == out_path
    text = out_path.read_text(encoding="utf-8")

    expected_measured_line = (
        "Measured from ai_runs on 2026-12-01. Actual cost is ₹0 (local Ollama); "
        '"reference" is what the same tokens would cost on gemini-3.5-flash-lite.'
    )
    assert expected_measured_line in text

    assert "| clarity_gate | 10 | 90.0% | 320 | 890 | 1200 / 450 | $0.0015 |" in text
    assert "| chat_to_deal | 4 | 100.0% | 1100 | 2400 | 3000 / 900 | $0.0032 |" in text
    assert "Total runs: 14" in text
    assert "$0.0278 (27800 micro-USD)" in text
    assert "Deals with AI: 3" in text
    assert "$0.0092 (9200 micro-USD)" in text


def test_write_cost_report_handles_empty_summary(tmp_path: Path) -> None:
    """Empty UsageSummary writes zero totals and the measured line without error."""
    summary = UsageSummary(
        since=datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
        until=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        features=[],
        total_runs=0,
        total_cost_micro_usd=0,
        total_reference_cost_micro_usd=0,
        deals_with_ai=0,
        reference_cost_per_deal_micro_usd=0,
    )

    out_path = tmp_path / "nested" / "COSTS.md"
    write_cost_report(summary, out_path=out_path, measured_on=date(2026, 12, 1))
    text = out_path.read_text(encoding="utf-8")

    assert (
        "Measured from ai_runs on 2026-12-01. Actual cost is ₹0 (local Ollama); "
        '"reference" is what the same tokens would cost on gemini-3.5-flash-lite.'
    ) in text
    assert "Total runs: 0" in text
    assert "Deals with AI: 0" in text
