# Brief M9-05 — Rescue in the app (candidate side): private brief, accept, confirm, handover

- **Milestone:** M9 Frontend, on top of the M7 AI Rescue backend. Design doc (AI Rescue Match):
  "Private brief… The client's name, contact details and files stay hidden until the freelancer
  accepts. The freelancer can ask questions, then accept or decline." Then "Work restarts. The
  new freelancer gets the full Handover Pack." Golden rule 1. Decisions D1, D19.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M9-04 (the client rescue page with candidates and invites).
- **Status:** ready to run

## Design (Opus)

Frontend only, in `apps/mobile/src/`. **Read `apps/mobile/openapi.json` for every shape.** No new
npm packages. NativeWind only. Strict TypeScript.

### 1. A 4th demo user: the invited candidate (`lib/session.tsx`, `components/user-switcher.tsx`)

- `useSession()` gets `actAs(user: DemoUser)`, which sets any user. Example:
  `{ id, name, roleLabel: "Invited freelancer" }`. A user that is not one of the 3 seeded users is
  shown as a 4th pill in the switcher (amber when active), with a small "×" that switches back to
  Asha.
- Save it in `localStorage` like the others (store the whole `{id, name, roleLabel}` object; when
  reading an old saved value that is only an id, still work).

### 2. "Open as this freelancer" on the client's invite rows (`app/rescue/[dealId].tsx`)

In the `{/* M9-05: confirm + open as candidate */}` spot of each invite row:
- A secondary button **"Demo: open as this freelancer"**. It finds the candidate in
  `rescue.candidates` with the same `rank`, then calls `actAs({ id: candidate.user_id, name:
  "Candidate #" + rank, roleLabel: "Invited freelancer" })` and goes to `/invites`. A note under
  the invites list explains: "Demo only: in the real app each freelancer logs in themselves."
- If the invite `status == "accepted"` and the rescue is `matched`: a primary button **"Confirm
  {display_name or 'Candidate #rank'}"** → `POST /deals/{id}/rescue/{rid}/confirm`
  `{invite_id}`. Text: "Confirming creates a new contract with this freelancer for the
  unfinished work. The money in escrow moves to it when they accept."
- After a confirm: reload. Status `confirmed` shows "Open the new deal" (from M9-04).

### 3. The invite inbox (`app/invites.tsx`, new; add the route "My invites" to the Stack)

- `GET /me/rescue-invites` as the current user. Reload on focus and when the user changes.
- An empty state: "No rescue invites."
- One card per invite. Read `brief` as `unknown` and narrow it. Its shape is from
  `build_private_brief` in `backend/app/services/rescue_invites.py`: `skills[]`, `milestones[]`
  (`position`, `title`, `done_when[]`, `status`), `budget_left`, `currency`, `deadline`,
  `delivered` (`paid_milestones`, `files_after_confirm`), `summary[]`, `note`, `redaction` ("ai" |
  "code_only"), `hidden_lines`.
  - Header: "Rescue invite", the status badge, "Answer by {expires_at date}".
  - A badge **"Private brief · redacted by local AI"** when `redaction == "ai"`, else "Private
    brief · redacted by code rules".
  - Skills as chips; budget left (`formatMoney`) and deadline.
  - "The work": each milestone title, its status ("not started", "started", "delivered, not
    paid"), and done_when bullets.
  - "Already done": "{paid_milestones} milestone(s) paid; {files_after_confirm} file(s) shared
    after confirmation".
  - `summary` lines if any.
  - The `note` in small grey text (it may say how many lines are hidden).
  - When `revealed` is set (after accepting): an emerald card "Now visible to you: client
    {client_display_name}, project {deal_title}".
  - Buttons when `status == "invited"`: **"Accept"** (primary) → `POST
    /me/rescue-invites/{id}/accept`; **"Decline"** (secondary) → `.../decline`. After accept:
    "Accepted. The client now confirms. Then you get the new contract and the handover."
- Add a link button "My invites" on the deals list page (`app/index.tsx`) for every user.

### 4. The handover card on a rescued deal (`app/deals/[id].tsx`)

- On load, `GET /deals/{id}/handover`. A 404 (not a rescued deal) or 403 means no card; other
  errors show in the card.
- **"Handover from the previous freelancer":** `agreed` items, `files_shared` (file names),
  `links_shared`, and `summary`. Read each as `unknown` and narrow it; show strings, or the
  `title` / `filename` / `text` field of objects; check `get_shared_handover` in
  `backend/app/services/rescue_confirm.py` for the real item shapes.
- Text: "Only work from paid milestones is shared (contract clause 7)."
- On a rescued deal, after the new freelancer accepts, the milestones become funded by transfer.
  The money card shows it. Add the hint "Escrow moved from the original deal (simulated
  transfer)." when any milestone event has the type `milestone_fund_by_transfer`. Check the
  event type name in the backend (`app/services/rescue_confirm.py`); if it differs, use the
  real one.

### 5. An honest label for the candidate's "why" line (`app/rescue/[dealId].tsx`)

Each candidate has `why_source` ("ai" or "code"). Show the label **"Why (AI):"** only when it is
`"ai"`; when it is `"code"`, show **"Why (rule):"**. In M9-04 the AI explain call failed, and the
code template was labelled as AI. A demo must never claim AI work that code did.

### 6. `docs/DEMO.md` is Claude's: do not edit it.

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for the FreelanceGuard Expo app (React Native + web) in `apps/mobile/`. You can
read and edit files only. **Use only your file tools. Never try to run a shell command: it will
be denied and your run will stop.** The working directory is the repo root. **No new npm
packages.** All data is fake. Strict TypeScript (no `any`; use `unknown` and narrow). No
`console.log`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json` (`/me/rescue-invites...`,
`/deals/{deal_id}/rescue/{rescue_id}/confirm`, `/deals/{deal_id}/handover` and their schemas),
`backend/app/services/rescue_invites.py` (`build_private_brief`, `answer_invite`),
`backend/app/services/rescue_confirm.py` (`confirm_rescue`, `transfer_on_lock`,
`get_shared_handover`), and every file in `apps/mobile/src/`.

[Supervisor: paste "Design" here.]

**Edit or create only these files** (all in `apps/mobile/src/`): `lib/session.tsx`,
`components/user-switcher.tsx`, `app/rescue/[dealId].tsx` (§2 and §5), `app/invites.tsx` (new),
`app/_layout.tsx` (the route only), `app/index.tsx` (the link only), `app/deals/[id].tsx`,
`lib/types.ts` (add only), `components/ui.tsx` (small shared pieces only).

When done, list every file and one line each.

---

## Acceptance checks (supervisor)

- `apps/mobile/`: `npx tsc --noEmit -p .` and a web export to the scratchpad.
- Live, with curl, on the M9-04 demo deal's rescue (API on 127.0.0.1:8000; do not touch 8081):
  1. as the rank-1 candidate: accept the invite, and show `revealed`;
  2. as Asha: confirm → `new_deal_id`;
  3. as the candidate: `GET /deals` (the new deal is listed), then accept the new deal's version
     (`content_hash` from `latest_version`);
  4. the new deal's milestones and balances (funded by transfer, the old deal's escrow 0 for the
     moved milestone), `GET /deals/{new}/handover`, and `/events/verify` on both deals.
- Report each status code and the key values. Do not commit.
