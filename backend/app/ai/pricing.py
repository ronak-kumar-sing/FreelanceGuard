"""Model pricing catalog and token cost estimation for AI runs."""

import logging
from dataclasses import dataclass
from datetime import date
from typing import Final

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Price:
    """Pricing rates in micro-USD per million tokens for a specific model."""

    model: str
    input_micro_usd_per_million: int
    output_micro_usd_per_million: int
    valid_from: date | None
    valid_until: date | None


REFERENCE_MODEL: Final = "gemini-3.5-flash-lite"


# Source: docs/references/llm-apis.md (verified 2026-11-23)
PRICES: Final[tuple[Price, ...]] = (
    Price(
        model="gemini-3.8-flash",
        input_micro_usd_per_million=750_000,
        output_micro_usd_per_million=3_750_000,
        valid_from=None,
        valid_until=date(2026, 12, 31),
    ),
    Price(
        model="gemini-3.8-flash",
        input_micro_usd_per_million=1_500_000,
        output_micro_usd_per_million=7_500_000,
        valid_from=date(2027, 1, 1),
        valid_until=None,
    ),
    Price(
        model="gemini-3.6-flash",
        input_micro_usd_per_million=750_000,
        output_micro_usd_per_million=3_750_000,
        valid_from=None,
        valid_until=date(2026, 12, 31),
    ),
    Price(
        model="gemini-3.6-flash",
        input_micro_usd_per_million=1_500_000,
        output_micro_usd_per_million=7_500_000,
        valid_from=date(2027, 1, 1),
        valid_until=None,
    ),
    Price(
        model="gemini-3.5-flash-lite",
        input_micro_usd_per_million=300_000,
        output_micro_usd_per_million=2_500_000,
        valid_from=None,
        valid_until=None,
    ),
)


def _find_price(model: str, on: date) -> Price | None:
    """Find the applicable price for a model on a given date."""
    for price in PRICES:
        if price.model == model:
            if price.valid_from is not None and on < price.valid_from:
                continue
            if price.valid_until is not None and on > price.valid_until:
                continue
            return price
    return None


def estimate_cost_micro_usd(
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    thought_tokens: int,
    on: date,
) -> int:
    """Estimate the cost of an AI run in micro-USD.

    Cost is estimated at paid list prices. Ollama and fake providers cost 0.
    Unknown models cost 0 and log a warning.
    """
    if provider in ("ollama", "fake"):
        return 0

    price = _find_price(model, on)
    if price is None:
        logger.warning(
            "Unknown model or price not found: provider=%r, model=%r, on=%s",
            provider,
            model,
            on,
        )
        return 0

    input_cost = -(-(input_tokens * price.input_micro_usd_per_million) // 1_000_000)
    output_cost = -(
        -((output_tokens + thought_tokens) * price.output_micro_usd_per_million) // 1_000_000
    )
    return input_cost + output_cost


def reference_cost_micro_usd(
    input_tokens: int,
    output_tokens: int,
    thought_tokens: int,
    on: date,
) -> int:
    """Estimate hypothetical paid cost in micro-USD at REFERENCE_MODEL prices."""
    return estimate_cost_micro_usd(
        provider="gemini",
        model=REFERENCE_MODEL,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thought_tokens=thought_tokens,
        on=on,
    )
