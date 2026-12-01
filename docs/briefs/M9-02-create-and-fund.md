# Brief M9-02 — Create a deal from a chat, accept the contract, add money, fund milestones

- **Milestone:** M9 Frontend. Design doc demo flow: chat import → AI deal draft with Clarity Gate →
  versions and lock → simulated escrow. Golden rules 1 (AI advises, humans decide) and 2 (no real
  money). Decisions D1, D19.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M9-01 (app shell, `lib/api.ts`, `components/ui.tsx`, the deal page).
- **Status:** ready to run

## Design (Opus)

Frontend only, in `apps/mobile/src/`. **Read `apps/mobile/openapi.json` for every shape.**
Reuse `api`, `useSession`, `formatMoney`, `formatDate` and the `ui.tsx` components from M9-01.
No new npm packages. NativeWind `className` only.

### 1. Money input (`lib/format.ts`, add)

- `toMinorUnits(text: string, currency): number | null`: JPY → whole yen (`"12000"` → 12000);
  INR → rupees with up to 2 decimals → paise (`"1234.5"` → 123450). Empty, negative, or not a
  number → `null`.
- `fromMinorUnits(amount, currency): string` is the reverse, for prefilling inputs.
- Every money input shows its unit: "Price (¥, whole yen)" or "Price (₹)".

### 2. New deal page (`app/deals/new.tsx`, replace the placeholder)

Only the client (Asha) can create a deal; others see "Switch to Asha (client) to create a deal."

**Step 1: the chat.**
- A multiline `TextInput` with the label "Paste your chat with the freelancer".
- A "Use sample chat" button fills in `SAMPLE_CHAT` (below).
- A primary button "Draft the deal with AI" → `POST /ai/chat-to-deal` `{chat_text}`. While it
  waits, show "The local AI (Ollama) is reading the chat. This can take about a minute."

**Step 2: the editable draft.** Prefill from `ChatDraftOut`:
- the title;
- the country (two pills: Japan / India);
- the currency, which follows the country (JP → JPY, IN → INR) and is shown read-only;
- one card per milestone: title, "Done when" (a multiline input, one item per line), price
  (through `fromMinorUnits` / `toMinorUnits`), due date (a `TextInput`, `YYYY-MM-DD`), and a
  "Remove" button;
- "Add milestone".
- Show `missing_info` as an amber notice: "The AI could not find: …".
- Show each milestone's `evidence` (chat quotes) in small grey text: "From the chat: …".
- If a draft field is `null`, leave the input empty.

**Step 3: Clarity Gate.**
- The button "Check clarity" → `POST /ai/clarity-check` `{goals: [{title, done_when}]}` (one goal
  per milestone, same order).
- Per milestone, show: a pass (emerald) or fail (rose) badge, the score, the `problems` list, and,
  when it fails and `suggested_done_when` is not empty, a button "Use the AI's suggestion". The
  suggestion replaces that milestone's done_when **in the form only**; the user must check
  clarity again.
- Remember a signature of what was checked (`JSON.stringify` of titles and done_when). If the form
  changes after a check, the results show "Changed since the check: check again."

**Step 4: create.**
- "Create deal" is enabled only when every milestone passed **and** the signature matches,
  every price is valid, and every due date matches `^\d{4}-\d{2}-\d{2}$`.
- `POST /deals` with `{title, country, currency, milestones: [{title, done_when, price, due_date}], freelancer_id: <Kenji's id from demo-users>}`.
- On success, go to `/deals/{id}`. On error, show `ErrorBox` with the API message.
- Text under the button: "The AI only drafts. You decide what goes into the contract."

**`SAMPLE_CHAT`** (fake, in `lib/sample-data.ts`):

```
Asha: Hi Kenji, I need a website for my ramen shop in Osaka.
Kenji: Sure. What pages do you need?
Asha: A home page with our story and photos, and a menu page with prices in yen.
Kenji: OK. Milestone 1: home page with 5 photos and a 200-word story, mobile friendly. 60,000 yen, by 15 December.
Asha: Good. Milestone 2: menu page listing all 12 dishes with prices, plus a Google Maps embed. 40,000 yen, by 22 December.
Kenji: Deal. Both pages must load in under 3 seconds on a phone.
```

### 3. Deal page actions (`app/deals/[id].tsx`, add)

Add a **Contract card** above the milestones:
- "Contract version {n}", the first 12 characters of `content_hash`, "Client accepted: {date or
  —}", "Freelancer accepted: {date or —}", and a "Locked" emerald badge when
  `locked_version_number` is not null.
- If the current user is the deal's freelancer, the deal is not locked, and
  `freelancer_accepted_at` is null → a primary button "Accept contract v{n}" →
  `POST /deals/{id}/versions/{n}/accept` `{content_hash}`.
- If the current user is the client and not `client_accepted_at` → the same button for the client.
- Text: "Accepting locks the contract. After the lock, nobody can change it without a new version."

**Money card** (extend):
- If the current user is the client and the deal is locked: an amount input (with its unit) and
  a button "Add money (simulated)" → `POST /deals/{id}/top-up` `{amount}` (minor units).
- Show the line "Simulated ledger: no real money moves (golden rule 2)."

**Milestone actions** (in the `{/* M9-02: milestone actions */}` spot):
- client, deal locked, status `draft` → "Fund milestone" → `POST .../milestones/{mid}/actions`
  `{action: "fund"}`;
- client, status `submitted` → leave this spot for M9-03 (`{/* M9-03: review */}`);
- freelancer, status `funded` or `revision` → leave this spot for M9-03 (`{/* M9-03: submit */}`);
- any other case → no button. Show a one-line hint of who acts next, for example "Waiting for
  the client to fund" or "Waiting for Kenji to submit".

After every action: reload the deal, balances and events. A failed action shows `ErrorBox` with
the API message inside that card. Buttons show `loading` while they wait, and are disabled so a
double click cannot send twice.

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for the FreelanceGuard Expo app (React Native + web) in `apps/mobile/`. You can
read and edit files only. **Use only your file tools. Never try to run a shell command: it will
be denied and your run will stop.** The working directory is the repo root. **No new npm
packages.** All data is fake. Strict TypeScript (no `any`; use `unknown` and narrow). No
`console.log` left in the app.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json` (`/ai/chat-to-deal`,
`/ai/clarity-check`, `/deals`, `/deals/{deal_id}/versions/{number}/accept`,
`/deals/{deal_id}/top-up`, `/deals/{deal_id}/milestones/{milestone_id}/actions`, and their
schemas), every file in `apps/mobile/src/`.

[Supervisor: paste "Design" here.]

**Edit or create only these files** (all in `apps/mobile/src/`): `lib/format.ts` (add only),
`lib/sample-data.ts` (new), `lib/types.ts` (add types only), `app/deals/new.tsx`,
`app/deals/[id].tsx`. If a small shared component is needed, add it to `components/ui.tsx`.

When done, list every file and one line each.

---

## Acceptance checks (supervisor)

In `apps/mobile/`: `npx --yes @expo/agent-cli@latest typecheck` → no errors; a web export →
it succeeds. With the API running on port 8000 and Ollama up, run this flow with curl to prove
the backend side works with the exact request bodies the app sends: chat-to-deal on
`SAMPLE_CHAT`, clarity-check on the draft, create the deal as Asha, accept as Kenji, top up and
fund as Asha. Report each status code. Do not commit.
