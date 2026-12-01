# Brief M3-03 — Canonical JSON, contract hash and event hash chain (pure logic)

- **Milestone:** M3. Design doc: "What makes FreelanceGuard unique" (point 4, proof that cannot be
  edited), problem 7 (versions and lock), `deal_versions` and `events` tables. Decision D6.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M3-01, M3-02 (no shared files).
- **Status:** done 2026-11-23

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to.

**Context:** two features need a hash (a fingerprint of data):
1. **Contract lock.** Client and freelancer accept a contract version. The deal locks only if
   both accepted the exact same content, so we compare the SHA-256 hash of the content.
2. **Event log.** Every event stores the hash of the event before it, like a chain. If someone
   edits an old event, its hash changes and the chain breaks. `verify_chain` finds this.
Hashes only work if the same data always gives the same bytes. So we turn data into
**canonical JSON**: sorted keys, no spaces, UTF-8, and no floats (floats can print differently).
Read and reuse `Deal` from `backend/app/domain/deal.py`. Do not edit any existing file.

**Create only these three files:**

1. `backend/app/domain/hashing.py`:
   - Module docstring (two simple sentences).
   - `JsonValue` type alias (PEP 695 `type` statement): `dict[str, JsonValue] | list[JsonValue] | str | int | bool | None`.
   - `GENESIS_HASH: Final = "0" * 64` (the `prev_hash` of the first event).
   - `class HashingError(ValueError)` and `class ChainError(ValueError)`, with docstrings.
   - `def canonical_json(value: object) -> bytes`: first walk the value recursively and raise
     `HashingError` for any `float` (`"Floats are not allowed in hashed data"`), any dict key that
     is not a `str` (`"Dict keys must be strings"`), and any type other than dict, list, tuple,
     str, int, bool, None (`f"Cannot hash a {type(value).__name__}"`). Tuples are treated as
     lists. Then return
     `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`.
   - `def sha256_hex(data: bytes) -> str` (lowercase hex, 64 chars).
   - `@dataclass(frozen=True, slots=True) class ChainEvent`: `seq: int`, `event_type: str`,
     `payload: dict[str, JsonValue]`, `prev_hash: str`, `hash: str`.
   - `def compute_event_hash(prev_hash: str, seq: int, event_type: str, payload: Mapping[str, object]) -> str`:
     `sha256_hex(canonical_json({"prev_hash": prev_hash, "seq": seq, "type": event_type, "payload": dict(payload)}))`.
   - `def append_event(chain: Sequence[ChainEvent], event_type: str, payload: Mapping[str, object]) -> ChainEvent`:
     `seq` is `len(chain) + 1`; `prev_hash` is the last event's `hash`, or `GENESIS_HASH` when
     the chain is empty; returns the new event (it does not change `chain`).
   - `def verify_chain(chain: Sequence[ChainEvent]) -> None`: checks every event in order and
     raises `ChainError` at the first problem, with these messages (`n` is the position, from 1):
     - `seq != n` → `f"Event {n}: expected seq {n}, found {event.seq}"`
     - wrong `prev_hash` → `f"Event {n}: prev_hash does not match the previous event"`
     - recomputed hash differs → `f"Event {n}: hash does not match its content"`
     An empty chain is valid.

2. `backend/app/domain/contract.py`:
   - Module docstring (one or two sentences).
   - `PROPOSAL_EXPIRY_DAYS: Final = 7`.
   - `def contract_content(deal: Deal) -> dict[str, JsonValue]`: a plain dict of everything both
     sides agree to: `title`, `country` (str), `currency` (str), `milestones` (list of dicts with
     `title`, `done_when` (list), `price` (int amount), `due_date` (ISO string)), and `terms`
     (dict of the six `ContractTerms` fields, use `dataclasses.asdict`). Do **not** include
     milestone `status` (status changes do not change the contract).
   - `def contract_hash(deal: Deal) -> str`: `sha256_hex(canonical_json(contract_content(deal)))`.

3. `backend/tests/unit/test_hashing.py` (`-> None`, one-line docstring each). Fake deal: title
   `"Brand kit for a cafe"`, IN, INR, one milestone `"Logo design"`, done_when
   `("3 logo options as PNG",)`, `Money(1_500_000, Currency.INR)`, `date(2026, 12, 15)`.
   - `test_canonical_json_sorts_keys` (`{"b": 1, "a": 2}` → `b'{"a":2,"b":1}'`)
   - `test_canonical_json_keeps_unicode` (`{"name": "₹ and 円"}` stays readable UTF-8)
   - `test_canonical_json_rejects_float`, `test_canonical_json_rejects_non_str_key`,
     `test_canonical_json_rejects_unknown_type` (a `set`)
   - `test_sha256_hex_known_value` (`sha256_hex(b"")` ==
     `"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"`)
   - `test_contract_hash_is_stable` (two equal deals → same hash)
   - `test_contract_hash_changes_with_price` (price 1_500_001 → different hash)
   - `test_contract_hash_ignores_status` (same deal with milestone status FUNDED → same hash)
   - `test_first_event_uses_genesis` (seq 1, prev_hash `GENESIS_HASH`)
   - `test_chain_of_three_verifies`
   - `test_edited_payload_breaks_chain` (replace event 2 with `dataclasses.replace(..., payload={...})`;
     message contains `"Event 2: hash does not match"`)
   - `test_deleted_event_breaks_chain` (remove event 2; error at event 2)
   - `test_reordered_events_break_chain`
   - `test_empty_chain_is_valid`

**Rules:** create only these three files. Standard library only. Ruff must pass
(`E, F, I, UP, B`, line length 100, sorted imports, double quotes). When done, list the files
and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. 15 new tests.
