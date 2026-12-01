"""Contract content representation and cryptographic hashing for FreelanceGuard deals.

Provides deterministic serialization and hashing for mutual contract acceptance.
"""

import dataclasses
from collections.abc import Mapping
from datetime import date
from typing import Any, Final, cast

from app.domain.clauses import ContractTerms
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.hashing import JsonValue, canonical_json, sha256_hex
from app.domain.money import Currency, Money

PROPOSAL_EXPIRY_DAYS: Final = 7


def contract_content(deal: Deal) -> dict[str, JsonValue]:
    """Return a canonical dictionary of agreed contract content for a deal."""
    return {
        "title": deal.title,
        "country": str(deal.country.value),
        "currency": str(deal.currency.value),
        "milestones": [
            {
                "title": m.title,
                "done_when": list(m.done_when),
                "price": m.price.amount,
                "due_date": m.due_date.isoformat(),
            }
            for m in deal.milestones
        ],
        "terms": dataclasses.asdict(deal.terms),
    }


def contract_hash(deal: Deal) -> str:
    """Return the SHA-256 hex digest of the canonical contract content."""
    return sha256_hex(canonical_json(contract_content(deal)))


def deal_from_content(content: Mapping[str, object]) -> Deal:
    """Reconstruct a Deal domain model from a contract content dictionary."""
    country = Country(str(content["country"]))
    currency = Currency(str(content["currency"]))

    raw_milestones = cast(list[dict[str, Any]], content["milestones"])
    milestones: list[Milestone] = [
        Milestone(
            title=str(m["title"]),
            done_when=tuple(str(item) for item in m["done_when"]),
            price=Money(int(m["price"]), currency),
            due_date=date.fromisoformat(str(m["due_date"])),
            status=MilestoneStatus.DRAFT,
        )
        for m in raw_milestones
    ]

    raw_terms = cast(dict[str, Any], content["terms"])
    terms = ContractTerms(**raw_terms)

    return Deal(
        title=str(content["title"]),
        country=country,
        currency=currency,
        milestones=tuple(milestones),
        terms=terms,
    )
