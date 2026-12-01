# Brief M9-08b — Disputes, Evidence Pack, admin decision and Breach Notice in the app

- **Milestone:** M9 Frontend, on top of M6 (Dispute Evidence Pack and Breach Notice). Golden rule
  1: AI drafts the documents; a human sends them; only an admin resolves a dispute.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M9-08a. **Status:** ready to run

## Design (Opus)

All in `apps/mobile/src/`. **Read `apps/mobile/openapi.json`.** No new packages. NativeWind only.
Strict TypeScript. Reuse the deal page's reload, the `ui.tsx` pieces and the AI wait text from
M9-08a.

### 1. Open a dispute (in each milestone card on `app/deals/[id].tsx`)

- For the client or the freelancer, when the milestone status is `funded`, `submitted`,
  `revision` or `ghosted`: a small danger button **"Open a dispute"**. It opens a confirm step
  in the card ("A neutral admin will decide. Money stays in escrow until then." with Cancel and
  Confirm), then `POST .../milestones/{mid}/actions` `{action: "open_dispute"}`.

### 2. Dispute panel (`components/dispute-panel.tsx`), shown on a milestone with status `disputed`

- **Evidence Pack:** the newest `evidence_pack` document for this milestone, from
  `GET /deals/{id}/documents`.
  - The button **"Build the Evidence Pack (AI)"** → `POST /deals/{id}/evidence-pack`
    `{milestone_id}`.
  - Show these keys from `backend/app/ai/features/evidence_pack.py` (around line 290): each
    `summary[]` line with its `refs` as small citation chips, the `timeline[]`,
    `open_questions[]`, and a note when `dropped` > 0 ("Lines without a valid citation were
    removed").
  - Note: "Every line cites the event log or a delivered file."
- **Admin decision:** only for an admin user (`useSession().user.isAdmin`, or roleLabel
  "Admin"), two buttons: **"Pay the freelancer"** (`resolve_pay`) and **"Refund the client"**
  (`resolve_refund`). Each has a confirm step: "This moves the escrow and cannot be undone."
  Others see: "Waiting for an admin to decide."

### 3. Breach Notice (`components/breach-notice.tsx`)

- For the **client**, on a milestone where the backend allows it (status `funded` or `revision`
  and overdue, or `ghosted`): the button **"Draft a Breach Notice (AI)"** →
  `POST .../milestones/{mid}/breach-notice`. Show the backend's error as is if it refuses (for
  example "not abandoned yet").
- Show the newest `breach_notice` document for the milestone, using the keys in
  `backend/app/ai/features/breach_notice.py`:
  - `subject` and the `paragraphs[]` texts;
  - the facts (days overdue, the due date, the grace days);
  - the `remedies`;
  - a status badge (draft or sent).
- A draft shows **"Send to the freelancer"** → `POST /deals/{id}/documents/{document_id}/send`
  (the human click), with a confirm step. A sent notice shows "Sent {date}".
- Note: "The AI drafts the notice from the contract's clause 6. You decide whether to send it."

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are editing the FreelanceGuard Expo app in `apps/mobile/`. You can read and edit files only.
**Use only your file tools. Never try to run a shell command: it will be denied and your run will
stop.** Read only files inside the workspace (`node_modules` is not available). No new packages.
Strict TypeScript, no `any`, no `console.log`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json`, every file in
`apps/mobile/src/`, `backend/app/ai/features/evidence_pack.py`,
`backend/app/ai/features/breach_notice.py`, `backend/app/domain/state_machine.py`,
`backend/app/api/documents.py`.

[Supervisor: paste "Design" here.]

**Edit or create only:** `apps/mobile/src/components/dispute-panel.tsx`,
`apps/mobile/src/components/breach-notice.tsx`, `apps/mobile/src/app/deals/[id].tsx`, and
`apps/mobile/src/lib/types.ts` (add only). When done, list every file and one line each.

---

## Acceptance checks (supervisor)

`npx tsc --noEmit -p .` and a web export. With curl against the running API (port 8000;
demo-login bearer tokens; fake data):
- on a fresh demo deal (`uv run python -m app.services.demo_seed` makes one with an overdue,
  funded milestone 2): draft a breach notice as Asha, then send it;
- open a dispute on milestone 2, build the Evidence Pack, and resolve it as Admin with
  `resolve_refund`;
- show the balances before and after, and `/events/verify`.

Do not touch ports 8000 and 8081. Do not commit.
