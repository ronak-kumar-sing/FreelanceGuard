"""Cryptographic hashing and event chain verification for FreelanceGuard.

Provides canonical JSON serialization, SHA-256 hashing, and hash-linked audit events.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

type JsonValue = dict[str, JsonValue] | list[JsonValue] | str | int | bool | None

GENESIS_HASH: Final = "0" * 64


class HashingError(ValueError):
    """Raised when data cannot be canonically serialized or hashed."""


class ChainError(ValueError):
    """Raised when an event chain fails cryptographic verification."""


def _validate_for_hashing(value: object) -> None:
    """Recursively validate that value contains only hashable JSON types."""
    if isinstance(value, float):
        raise HashingError("Floats are not allowed in hashed data")
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise HashingError("Dict keys must be strings")
            _validate_for_hashing(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_for_hashing(item)
        return
    raise HashingError(f"Cannot hash a {type(value).__name__}")


def canonical_json(value: object) -> bytes:
    """Return deterministic canonical JSON UTF-8 bytes for value."""
    _validate_for_hashing(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def sha256_hex(data: bytes) -> str:
    """Return the lowercase 64-character SHA-256 hex digest of data."""
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class ChainEvent:
    """An immutable event in a cryptographic audit chain."""

    seq: int
    event_type: str
    payload: dict[str, JsonValue]
    prev_hash: str
    hash: str


def compute_event_hash(
    prev_hash: str,
    seq: int,
    event_type: str,
    payload: Mapping[str, object],
) -> str:
    """Compute the SHA-256 hash for an event given its contents."""
    return sha256_hex(
        canonical_json(
            {
                "prev_hash": prev_hash,
                "seq": seq,
                "type": event_type,
                "payload": dict(payload),
            }
        )
    )


def append_event(
    chain: Sequence[ChainEvent],
    event_type: str,
    payload: Mapping[str, object],
) -> ChainEvent:
    """Create and return a new event appended to the chain."""
    seq = len(chain) + 1
    prev_hash = chain[-1].hash if chain else GENESIS_HASH
    payload_dict = dict(payload)
    event_hash = compute_event_hash(prev_hash, seq, event_type, payload_dict)
    return ChainEvent(
        seq=seq,
        event_type=event_type,
        payload=payload_dict,
        prev_hash=prev_hash,
        hash=event_hash,
    )


def verify_chain(chain: Sequence[ChainEvent]) -> None:
    """Verify the integrity and linkage of an event chain.

    Raises:
        ChainError: If an event sequence number, prev_hash, or hash is invalid.
    """
    for n, event in enumerate(chain, start=1):
        if event.seq != n:
            raise ChainError(f"Event {n}: expected seq {n}, found {event.seq}")
        expected_prev = chain[n - 2].hash if n > 1 else GENESIS_HASH
        if event.prev_hash != expected_prev:
            raise ChainError(f"Event {n}: prev_hash does not match the previous event")
        expected_hash = compute_event_hash(
            event.prev_hash, event.seq, event.event_type, event.payload
        )
        if event.hash != expected_hash:
            raise ChainError(f"Event {n}: hash does not match its content")
