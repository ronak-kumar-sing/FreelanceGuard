# Brief M9-08a — Deal tools in the app: change requests, Rulebook Check, Deal Assistant

- **Milestone:** M9 Frontend, on top of M5 (Change Request Classifier), M6 (Rulebook Check) and M7
  (Deal Assistant). Golden rule 1: the AI labels, checks and drafts; humans decide.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Status:** ready to run

## Design (Opus)

All in `apps/mobile/src/`. **Read `apps/mobile/openapi.json` for every shape.** No new packages.
NativeWind only. Strict TypeScript (narrow `unknown`). Reuse `api`, `useSession`, `ui.tsx` and
`formatDate`. Each tool is its own component in `components/`, placed on the deal page
(`app/deals/[id].tsx`) under a heading **"Deal tools"**, below the milestones, and shown only
when the deal is locked (except the Rulebook Check, which also works before the lock). Every AI
button shows a wait text ("The local AI is working. This can take up to a minute.") and the API
error (a 429 from the AI limits is shown as is).

### 1. Change requests (`components/change-requests.tsx`)

- **List:** `GET /deals/{id}/change-requests`, newest first. Each item shows:
  - the milestone ("Milestone n"), the text, the date and a status badge;
  - the AI result when present: label (`ai_label`), confidence and reason, under the heading
    **"AI label (advice)"**, or `ai_error` in amber.
- **Form** (client or freelancer, locked deal): pick a milestone (pills; only milestones that are
  not paid, refunded or transferred), a multiline text (1–2000 characters), and **"Send change
  request"** → `POST /deals/{id}/change-requests` `{milestone_id, text}`. The AI labels it as a
  revision or new work. Show this note: "The AI suggests a label. The other person decides."
- **Decision:** the **other** party (not `requested_by_id`) sees three buttons on a pending
  request: **"Accept as revision"**, **"Accept as new work"** and **"Reject"** →
  `POST .../change-requests/{cr_id}/decision` `{decision: "accepted_revision" | "accepted_new_work" | "rejected"}`.
  Read `backend/app/services/change_requests.py` (`decide_change_request`) for who may decide, and
  show only what the backend allows.

### 2. Rulebook Check (`components/rulebook-check.tsx`)

- Button **"Check the contract against the law"** → `POST /deals/{id}/rulebook-check`. Load the
  newest existing `rulebook_check` document from `GET /deals/{id}/documents` on mount.
- Show the `content` (keys from `backend/app/ai/features/rulebook_check.py`, around line 340):
  - `country` and `summary`;
  - then each item of `checks[]`: `title`, a `status` badge (pass emerald, warn amber, fail rose,
    others slate), `detail`, the AI `explanation` if any, and `citations` as small grey references;
  - `binding_ja` if present, under the heading "Japanese text (binding)";
  - the `disclaimer` in small text.
- Note: "Rules are checked by code; the AI only explains them."

### 3. Deal Assistant (`components/deal-assistant.tsx`)

- Button **"Run the Deal Assistant"** → `POST /deals/{id}/assistant/runs`. List past runs from
  `GET /deals/{id}/assistant/runs` (status, date, number of findings, `outcome`).
- The newest run's `findings` are shown as simple rows (read `backend/app/ai/agent/findings.py`
  for the shape).
- After a run, tell the page to reload, so the existing **"Waiting for your approval"** drafts card
  shows the new reminder drafts. Use a callback prop such as `onChanged`.
- Note: "The assistant only drafts reminders. Nothing is sent until the right person approves."

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are editing the FreelanceGuard Expo app in `apps/mobile/`. You can read and edit files only.
**Use only your file tools. Never try to run a shell command: it will be denied and your run will
stop.** Read only files inside the workspace (`node_modules` is not available). No new packages.
Strict TypeScript, no `any`, no `console.log`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json`, every file in
`apps/mobile/src/`, `backend/app/services/change_requests.py`,
`backend/app/ai/features/rulebook_check.py`, `backend/app/ai/agent/findings.py`,
`backend/app/api/assistant.py`.

[Supervisor: paste "Design" here.]

**Edit or create only:** `apps/mobile/src/components/change-requests.tsx`,
`apps/mobile/src/components/rulebook-check.tsx`, `apps/mobile/src/components/deal-assistant.tsx`,
`apps/mobile/src/app/deals/[id].tsx` (placing the three components), and
`apps/mobile/src/lib/types.ts` (add only). When done, list every file and one line each.

---

## Acceptance checks (supervisor)

`npx tsc --noEmit -p .` and a web export. With curl against the running API on port 8000 (use a
demo-login bearer token for Asha and Kenji; fake data), on a locked demo deal:
- create a change request as Kenji and decide it as Asha;
- run the Rulebook Check;
- start one assistant run.

Report the status codes and the key fields. Do not touch ports 8000 and 8081. Do not commit.
