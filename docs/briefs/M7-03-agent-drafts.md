# Brief M7-03 — Agent drafts: the agent proposes, a human approves

- **Milestone:** M7 Part B. Design doc: AI feature 7 (Deal Assistant: "drafts reminders, change
  requests and the Handover Pack, and waits for human approval before anything is sent"),
  golden rule 1. Threat model: LLM06 (excessive agency).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs before:** M7-04 (the LangGraph agent writes these drafts), M7-05 (Handover Pack), M7-06 (MCP).
- **Status:** done 2026-11-25 (no follow-ups; supervisor hardening; migration e75cef5941a9)

## Why

The Deal Assistant (M7-04) and the MCP server (M7-06) must never send, pay or lock anything.
They can only write a **draft**. This slice builds the draft box and the only way out of it:
a human click. No AI in this slice. This is the "human-in-the-loop" part, written as normal code.

## Design (Opus)

### Table `agent_drafts` (`app/db/models.py`, enums in `app/domain/agent_draft.py`)

| Column | Type and rule |
| --- | --- |
| `id` | uuid PK |
| `deal_id` | FK deals |
| `milestone_id` | FK milestones, nullable |
| `kind` | `DraftKind`: `reminder`, `change_request`, `handover_pack` |
| `status` | `DraftStatus`: `pending`, `approved`, `rejected`; default `pending` |
| `for_user_id` | FK users: **the only person who may approve or reject it** (the person on whose behalf it would be sent) |
| `source` | `DraftSource`: `agent`, `mcp` |
| `content` | jsonb (see below) |
| `ai_run_id` | FK ai_runs, nullable |
| `decided_at` | timestamptz, nullable |
| `decision_note` | text, nullable (max 500) |
| `result_ref` | varchar(100), nullable: what the approval created, for example `change_request:<uuid>` or `event:<seq>` |
| `created_at` | default now() |

- Check constraint: `status = 'pending'` exactly when `decided_at` is null.
- Index (`deal_id`, `for_user_id`, `status`).

`content`, validated by Pydantic models in `app/domain/agent_draft.py`, one per kind:
- `reminder`: `{"to_user_id": uuid, "text": str (1–1000)}`.
- `change_request`: `{"milestone_id": uuid, "text": str (1–2000)}`.
- `handover_pack`: `{"document_id": uuid, "to_user_id": uuid | null}`.

### Service (`app/services/agent_drafts.py`)

```python
def create_draft(session, deal_id, *, kind, for_user_id, content: dict, source, milestone_id=None, ai_run_id=None) -> AgentDraftRow
```
- Called by the agent and MCP code later; **no HTTP endpoint creates drafts**.
- `for_user_id` must be a member of the deal (client or freelancer). Otherwise `AccessDenied`.
- `content` is validated with the model for its kind. Otherwise `ValueError` with a clear message.
- `reminder.to_user_id` must be the **other** member of the deal. You can't remind yourself or
  a stranger.
- Event `draft_created` with `{"draft_id", "kind", "for_user_id", "source"}`. Never the text.

```python
def approve_draft(session, deal_id, draft_id, *, user_id, edited_text: str | None, now) -> AgentDraftRow
def reject_draft(session, deal_id, draft_id, *, user_id, note: str | None, now) -> AgentDraftRow
def list_drafts(session, deal_id, *, user_id, status: DraftStatus | None = None) -> list[AgentDraftRow]
```

Both decisions:
- Lock the deal row first, then the draft row (`with_for_update()`). A double click can't
  approve twice.
- Only `for_user_id` may decide (`AccessDenied("Only <role> can decide this draft")`). Admins
  also may **not** approve on someone's behalf.
- The draft must be `pending`. Otherwise `ContractError("This draft was already decided")`.
- **Validate the content again** at approval time, with the same Pydantic model: it came from
  an AI. `edited_text` (optional, for `reminder` and `change_request` only) replaces `text`
  first and must pass the same rules. The draft's `content` then stores the final text plus
  `"edited": true`.

**What approval does (normal code, the human click):**
- `reminder`: append event `reminder_sent` with `{"draft_id", "to_user_id", "text"}`. "Sent"
  means it is shown in the app's deal timeline (no email yet, D10). `result_ref = "event:<seq>"`.
- `change_request`: call the existing
  `create_change_request(session, deal_id, milestone_id, user_id, text, now)` **as the
  approving user**. All its normal rules apply: the deal must be locked, and so on. If it
  raises, the draft stays `pending`, so the error must happen before any change. Then
  `result_ref = "change_request:<id>"`.
- `handover_pack`: append event `handover_pack_shared` with `{"draft_id", "document_id", "to_user_id"}`.
  `result_ref = "event:<seq>"`. The real Handover Pack comes in M7-05; this only records the
  approval.
- Then set `status=approved`, `decided_at=now`, and append event `draft_approved` with
  `{"draft_id", "kind", "edited": bool}`.

Rejection: set `status=rejected`, `decided_at`, `decision_note`, and append event
`draft_rejected` with `{"draft_id", "kind"}`. Never the note text.

`list_drafts`: the caller sees **only drafts where they are `for_user_id`**, newest first. An
admin sees all. A stranger gets `AccessDenied`.

### API (`app/api/drafts.py`, register it in `app/main.py`)

- `GET /deals/{deal_id}/drafts?status=pending` → `list[AgentDraftOut]`.
- `POST /deals/{deal_id}/drafts/{draft_id}/approve` with body `{"edited_text": str | null}` →
  `AgentDraftOut`.
- `POST /deals/{deal_id}/drafts/{draft_id}/reject` with body `{"note": str | null}` (max 500) →
  `AgentDraftOut`.
- `AgentDraftOut`: `id`, `kind`, `status`, `milestone_id`, `for_user_id`, `source`, `content`,
  `result_ref`, `decided_at`, `created_at`.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. Pydantic v2, SQLAlchemy 2.x. No new dependencies. Do not write the migration.

**Read first and reuse:**
- `app/db/models.py`, `app/db/base.py` (`str_enum`);
- `app/services/change_requests.py` (`create_change_request`);
- `app/services/contracts.py` (`role_in_deal`, `AccessDenied`, `ContractError`);
- `app/services/events.py`, `app/services/submissions.py` (the lock order);
- `app/api/submissions.py` and `app/api/deps.py` (the endpoint style);
- `app/main.py`, `app/schemas/api.py`;
- `tests/integration/conftest.py`, `tests/integration/test_change_requests*.py` (if present),
  `tests/integration/test_submissions.py`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/domain/agent_draft.py` (new): the three enums and the three content models.
2. `backend/app/db/models.py`: add `AgentDraftRow`. Nothing else changes.
3. `backend/app/services/agent_drafts.py` (new).
4. `backend/app/api/drafts.py` (new). In `backend/app/main.py`, register the router only.
5. `backend/app/schemas/api.py`: add `AgentDraftOut`, `DraftApproveIn`, `DraftRejectIn`.
6. Tests (fake data only):
   - `backend/tests/unit/test_agent_draft_content.py`: valid and invalid content for each kind
     (empty text, too long, a missing field).
   - `backend/tests/integration/test_agent_drafts.py` (`db_session`, a fake locked JPY deal):
     - `test_create_draft_writes_event_without_text`;
     - `test_reminder_to_self_or_stranger_rejected`;
     - `test_approve_reminder_appends_reminder_sent`;
     - `test_approve_change_request_creates_it_as_user` (the change request's author is the approver);
     - `test_approve_with_edited_text` (`edited` true, the final text stored);
     - `test_invalid_edited_text_keeps_draft_pending`;
     - `test_change_request_error_keeps_draft_pending` (on an unlocked deal);
     - `test_only_for_user_can_decide` (the other member and an admin get `AccessDenied`);
     - `test_cannot_decide_twice`;
     - `test_reject_stores_note_not_in_event`;
     - `test_list_shows_only_my_drafts` (admin sees all; stranger denied);
     - `test_tampered_content_rejected_at_approval` (change the stored `content` to an
       invalid value, then approve → `ValueError`, still pending).
   - `backend/tests/integration/test_drafts_api.py`: approve 200, reject 200, approve twice 409,
     another user 403, list filter by status.

**Rules:** only these files. No `.env`. Never log draft text or notes. Ruff must pass. Do not
delete or weaken tests. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m7 agent drafts"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Review the migration:
- the three enum CHECK constraints and the pending/`decided_at` check are present;
- the foreign keys are correct.
