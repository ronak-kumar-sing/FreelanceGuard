"""Contract content representation and cryptographic hashing for DealGuard deals.

Provides deterministic serialization and hashing for mutual contract acceptance.
"""

import dataclasses
from typing import Final

from app.domain.deal import Deal
from app.domain.hashing import JsonValue, canonical_json, sha256_hex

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
