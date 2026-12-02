"""Unit tests for hypothetical paid-tier reference cost calculation."""

from datetime import date

from app.ai.pricing import (
    REFERENCE_MODEL,
    estimate_cost_micro_usd,
    reference_cost_micro_usd,
)


def test_reference_model_constant() -> None:
    """REFERENCE_MODEL points to gemini-3.5-flash-lite."""
    assert REFERENCE_MODEL == "gemini-3.5-flash-lite"


def test_reference_cost_zero_tokens() -> None:
    """Zero tokens cost 0 micro-USD."""
    assert reference_cost_micro_usd(0, 0, 0, date(2026, 12, 1)) == 0


def test_reference_cost_hand_worked_totals() -> None:
    """Hand-worked cost from PRICES: 300k/M input, 2.5M/M output+thought."""
    # 1M input (300_000) + 1M output (2_500_000) = 2_800_000
    assert reference_cost_micro_usd(1_000_000, 1_000_000, 0, date(2026, 12, 1)) == 2_800_000

    # 1000 input -> 300; (500 + 200) output+thought -> 700 * 2.5 = 1750; total = 2050
    assert reference_cost_micro_usd(1_000, 500, 200, date(2026, 12, 1)) == 2_050


def test_reference_cost_thought_tokens_billed_as_output() -> None:
    """Thought tokens are summed with output tokens at the output rate."""
    split = reference_cost_micro_usd(0, 400, 600, date(2026, 12, 1))
    output_only = reference_cost_micro_usd(0, 1_000, 0, date(2026, 12, 1))
    thought_only = reference_cost_micro_usd(0, 0, 1_000, date(2026, 12, 1))
    assert split == 2_500
    assert output_only == 2_500
    assert thought_only == 2_500


def test_reference_cost_ceiling_rounding() -> None:
    """Fractional micro-USD amounts round up via ceiling division."""
    # 1 * 300_000 / 1_000_000 = 0.3 -> ceil = 1
    assert reference_cost_micro_usd(1, 0, 0, date(2026, 12, 1)) == 1
    # 1 * 2_500_000 / 1_000_000 = 2.5 -> ceil = 3
    assert reference_cost_micro_usd(0, 1, 0, date(2026, 12, 1)) == 3
    # 1 input (ceil 0.3 = 1) + (1 + 1) output+thought (5.0 = 5) -> 6
    assert reference_cost_micro_usd(1, 1, 1, date(2026, 12, 1)) == 6


def test_reference_cost_matches_estimate_across_dates() -> None:
    """reference_cost_micro_usd delegates to estimate_cost_micro_usd for any date."""
    for d in (date(2026, 12, 1), date(2027, 1, 15)):
        expected = estimate_cost_micro_usd("gemini", REFERENCE_MODEL, 2_500, 800, 400, d)
        assert reference_cost_micro_usd(2_500, 800, 400, d) == expected
