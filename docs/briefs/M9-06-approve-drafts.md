# Brief M9-06 — "Waiting for your approval": approve or reject AI drafts in the app

- **Milestone:** M9 Frontend. Golden rule 1: "No AI output may … send a message without a human
  click." CLAUDE.md AI safety: "The agent can only draft. Sending, paying and locking need human
  approval." Decisions D1, D13, D19.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Why:** after a rescue is confirmed, the AI's Handover Pack is a **pending draft** on the old
  deal. The new freelancer sees the handover only after the client approves that draft. The app
  has no approve button, so the handover never appears in the demo (M9-05 report).
- **Status:** ready to run

## Design (Opus)

Frontend only, in `apps/mobile/src/`. **Read `apps/mobile/openapi.json`** (`GET
/deals/{deal_id}/drafts`, `POST .../drafts/{draft_id}/approve`, `POST .../drafts/{draft_id}/reject`,
`AgentDraftOut`, `DraftKind`, `DraftStatus`) and `backend/app/services/agent_drafts.py` (who may
decide, and the request body). No new npm packages. NativeWind only. Strict TypeScript.

### 1. Drafts card on the deal page (`app/deals/[id].tsx` plus a new `components/drafts-card.tsx`)

- Load `GET /deals/{id}/drafts`. Show only drafts with `status == "pending"` **and**
  `for_user_id == current user id` (only the person a draft is for can decide it).
- If there are none, render nothing.
- Card title **"Waiting for your approval"**, with the subtitle "The AI only drafts. Nothing is
  sent until you approve."
- One block per draft:
  - A kind label: `handover_pack` → "Handover Pack for the new freelancer", `reminder` →
    "Reminder", `change_request` → "Change request". Also "Drafted by AI" or "Drafted by code"
    from `source` (check the `DraftSource` values in openapi.json).
  - **Content preview.** Read `content` as `unknown` and narrow it.
    - For `handover_pack`: up to 6 summary lines (`summary[].text` or strings), the number of
      shared files, and the line "Only work from paid milestones is shared (contract clause 7)."
      Check the real content keys in `agent_drafts.py` / `rescue_confirm.py` before coding.
    - For other kinds: the `text` or `message` field if it is a string, else the first 300
      characters of `JSON.stringify(content)`.
  - Buttons: **"Approve and share"** (primary) → `POST .../approve` with the body the backend
    expects (it accepts `null` / no body for an approve without edits). **"Reject"**
    (secondary) → `POST .../reject`. Disabled while a request runs. Errors show in the block.
  - After a decision: reload the deal page data (the drafts, the events, and the handover if
    shown).

### 2. A hint on the rescue page (`app/rescue/[dealId].tsx`)

When the rescue status is `confirmed`, show an indigo note above "Open the new deal": "Next:
approve sharing the Handover Pack on this deal page, so the new freelancer can see the delivered
work." It has a link button "Go to the deal" → `/deals/{dealId}`.

### 3. `docs/DEMO.md` is Claude's: do not edit it.

## Prompt for the worker (send exactly this, with the Why line and the Design section pasted in)

You are writing code for the FreelanceGuard Expo app (React Native + web) in `apps/mobile/`. You can
read and edit files only. **Use only your file tools. Never try to run a shell command: it will
be denied and your run will stop.** The working directory is the repo root. **No new npm
packages.** All data is fake. Strict TypeScript (no `any`; use `unknown` and narrow). No
`console.log`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json`,
`backend/app/services/agent_drafts.py`, `backend/app/api/drafts.py`,
`backend/app/services/rescue_confirm.py` (the handover draft content), and every file in
`apps/mobile/src/`.

[Supervisor: paste the Why line and "Design" here.]

**Edit or create only these files** (all in `apps/mobile/src/`): `components/drafts-card.tsx`
(new), `app/deals/[id].tsx`, `app/rescue/[dealId].tsx` (the hint only), `lib/types.ts` (add only).

When done, list every file and one line each.

---

## Acceptance checks (supervisor)

- `apps/mobile/`: `npx tsc --noEmit -p .` and a web export to the scratchpad.
- Live, with curl, on a **fresh** demo deal (`uv run python -m app.services.demo_seed`, then
  start rescue, match, invite rank 1, accept as the candidate, confirm as Asha):
  1. `GET /deals/{old}/drafts` as Asha shows one pending `handover_pack` with
     `for_user_id == Asha`;
  2. approve it with the exact request the app sends → 200;
  3. `GET /deals/{new}/handover` as the candidate → 200.
- Leave deal `134c6897-99aa-4d3f-ba21-a4b901adcb99` untouched. Do not commit.
