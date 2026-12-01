# Brief M6-01 — Evidence builder and citation checker (normal code, no AI)

- **Milestone:** M6. Design doc: AI feature 5 ("every line cites a logged event"), "Proof that
  cannot be edited". Decision D10.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-24

## Design (Opus)

- `@dataclass(frozen=True, slots=True) class EvidenceItem`: `ref: str` (`"E12"`, `"C6"`,
  `"M1"`), `kind: Literal["event", "clause", "milestone"]`, `occurred_at: datetime | None`,
  `text: str`.
- `@dataclass(frozen=True, slots=True) class EvidenceSet`: `deal_id`, `items: tuple[EvidenceItem, ...]`,
  `chain_head_hash: str` (last event hash or `GENESIS_HASH`), `refs: frozenset[str]`.
- `def build_evidence(session, deal_id) -> EvidenceSet`:
  1. `verify_deal_chain(session, deal_id)` first; a `ChainError` propagates (no evidence from a
     broken chain).
  2. One `E<seq>` item per event, ordered by `seq`, text from `render_event(event, context)`.
  3. If the deal is locked: one `C<n>` item per clause of the **locked** version
     (`deal_from_content(...).clauses()`), text `"Clause <n> <title>: <text>"`, and one
     `M<position>` item per milestone row: title, price with currency, due date, status,
     revisions used.
- `def render_event(event, context) -> str`: a plain English sentence per event type, using
  only payload fields and the actor's display name (from `users`), never raw JSON. Templates:

  | event_type | Text |
  | --- | --- |
  | `deal_created` | `"<actor> created the deal '<title>'."` |
  | `version_proposed` | `"<actor> proposed contract version <number>."` |
  | `version_accepted` | `"<actor> accepted contract version <number>."` |
  | `contract_locked` | `"The contract was locked at version <number>."` |
  | `wallet_topped_up` | `"<actor> added <amount formatted> to the client wallet."` |
  | `milestone_<action>` | `"<actor> did '<action>' on milestone <position>: <from_status> → <to_status>."` plus `" Money moved."` when `ledger_transaction_id` is present |
  | `change_requested` | `"<actor> asked for a change on milestone <position>."` |
  | `change_labelled` | `"The AI labelled change request <short id> as <label> (confidence <n>). This is advice only."` |
  | `change_decided` | `"<actor> decided change request <short id>: <decision>."` |
  | `deal_completed` | `"The deal was completed."` |
  | anything else | `"<actor or 'System'> recorded '<event_type>'."` |

  Money is formatted by code: INR `"₹15,000.00"` (paise → rupees with Indian grouping is not
  needed; use plain thousands separators), JPY `"¥80,000"`. `actor` is the display name, or
  `"System"` when `actor_id` is null.
- `def extract_refs(text: str) -> list[str]`: finds `[E12]`, `[C6]`, `[M1]` style refs.
- `@dataclass(frozen=True) class CitedSentence`: `text: str`, `refs: tuple[str, ...]`.
- `def check_citations(sentences: Sequence[CitedSentence], valid_refs: frozenset[str]) -> tuple[list[CitedSentence], list[CitedSentence]]`:
  returns `(kept, dropped)`. A sentence is kept only if it has at least one ref and **all** its
  refs are in `valid_refs`; invalid refs are not silently removed (the whole sentence is dropped).

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. No new dependencies. Normal code
only: no AI calls in this brief.

**Read first and reuse (do not copy):** `app/db/models.py`, `app/services/events.py`,
`app/domain/hashing.py`, `app/domain/contract.py`, `app/domain/money.py`,
`tests/conftest.py`, `tests/integration/test_services_contracts.py` (how to build a locked,
funded deal in tests; pass `clarity_required=False`).

[Supervisor: paste the Design section here.]

**Create only these files:**

1. `backend/app/services/evidence.py` — everything in the design. No commit. No logging of
   payload contents.
2. `backend/tests/unit/test_citations.py`: `extract_refs` (several refs, none, look-alikes
   like `[E]` or `[X1]` ignored), `check_citations` (kept, no refs → dropped, one unknown ref →
   whole sentence dropped), money formatting for INR and JPY.
3. `backend/tests/integration/test_evidence.py` (fake JPY deal "Website for a ramen shop",
   locked, topped up, funded, submitted, approved):
   - `test_one_item_per_event_in_order` (refs `E1..En` match `seq`)
   - `test_clause_and_milestone_items_when_locked` (9 clauses for JP: `C1..C9`; `M1`, `M2`)
   - `test_texts_are_plain_sentences` (no `{` or `"payload"` in any text; the fund text says
     "Money moved.")
   - `test_actor_names_used` ("Asha Client", "Kenji Freelancer"; `System` for a null actor)
   - `test_broken_chain_refuses` (tamper one payload with `UPDATE`, expire; `ChainError`)
   - `test_chain_head_hash` (equals the last event hash)
   - `test_unlocked_deal_has_only_events`

**Rules:** only these files. No `.env`. Fake data only. Ruff must pass. When done, list every
file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.
