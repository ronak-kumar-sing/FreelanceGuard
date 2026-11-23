"""Unit tests for AI model pricing and token cost estimation."""

from datetime import date

from app.ai.pricing import estimate_cost_micro_usd


def test_ollama_is_free() -> None:
    """Verify that ollama and fake providers have zero cost."""
    cost_ollama = estimate_cost_micro_usd(
        provider="ollama",
        model="llama3",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        thought_tokens=100_000,
        on=date(2026, 11, 23),
    )
    cost_fake = estimate_cost_micro_usd(
        provider="fake",
        model="any-model",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        thought_tokens=100_000,
        on=date(2026, 11, 23),
    )
    assert cost_ollama == 0
    assert cost_fake == 0


def test_flash_lite_cost() -> None:
    """Verify flash-lite cost calculation for 1M input and 1M output tokens."""
    cost = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        thought_tokens=0,
        on=date(2026, 11, 23),
    )
    assert cost == 2_800_000


def test_thinking_tokens_use_output_price() -> None:
    """Verify thinking tokens are billed at the output token rate."""
    output_only = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        input_tokens=0,
        output_tokens=1_000_000,
        thought_tokens=0,
        on=date(2026, 11, 23),
    )
    thinking_only = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        input_tokens=0,
        output_tokens=0,
        thought_tokens=1_000_000,
        on=date(2026, 11, 23),
    )
    split_tokens = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        input_tokens=0,
        output_tokens=400_000,
        thought_tokens=600_000,
        on=date(2026, 11, 23),
    )
    assert output_only == 2_500_000
    assert thinking_only == 2_500_000
    assert split_tokens == 2_500_000


def test_price_changes_on_2027_01_01() -> None:
    """Verify gemini-3.8-flash price doubles on 2027-01-01 compared to 2026-12-31."""
    cost_2026 = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.8-flash",
        input_tokens=100_000,
        output_tokens=50_000,
        thought_tokens=10_000,
        on=date(2026, 12, 31),
    )
    cost_2027 = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.8-flash",
        input_tokens=100_000,
        output_tokens=50_000,
        thought_tokens=10_000,
        on=date(2027, 1, 1),
    )
    assert cost_2026 == 300_000
    assert cost_2027 == 600_000
    assert cost_2027 == cost_2026 * 2


def test_rounds_up_small_amounts() -> None:
    """Verify ceiling math rounds up fractional micro-USD amounts."""
    cost = estimate_cost_micro_usd(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        input_tokens=1,
        output_tokens=0,
        thought_tokens=0,
        on=date(2026, 11, 23),
    )
    assert cost == 1


def test_unknown_model_is_zero() -> None:
    """Verify unknown models return cost of 0 and do not raise errors."""
    cost = estimate_cost_micro_usd(
        provider="gemini",
        model="unknown-future-model",
        input_tokens=10_000,
        output_tokens=5_000,
        thought_tokens=1_000,
        on=date(2026, 11, 23),
    )
    assert cost == 0
