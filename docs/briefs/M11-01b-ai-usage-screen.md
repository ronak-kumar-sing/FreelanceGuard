# Brief M11-01b — "AI usage" screen for admins

- **Milestone:** M11 Observability (the app side of M11-01). Decisions D16.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M11-01 (`GET /admin/ai-usage?days=…`, `UsageSummaryOut`, `FeatureUsageOut`).
- **Status:** ready to run

## Design (Opus)

All in `apps/mobile/src/`. **Read `apps/mobile/openapi.json`** (the supervisor regenerates it
first). No new packages. NativeWind only. Strict TypeScript.

1. **`app/admin-usage.tsx`** (new; Stack title "AI usage"):
   - **Access:** only for admins (`useSession().user.isAdmin`); others see "Admins only."
   - **Period:** pills 7 / 30 / 90 days → `GET /admin/ai-usage?days=n`.
   - **Totals card:** total AI runs, actual cost (it shows ₹0 / $0 on local Ollama, with the
     note "Local model: free"), the reference cost at paid prices, and the reference cost per
     deal.
   - **One row per feature** (a card list that reads well on phones):
     - the feature name (snake_case made readable);
     - runs, ok rate as a percent, p50 / p95 latency in seconds with 1 decimal, and average
       input / output tokens;
     - the reference cost per run.
   - **Footer:** "Measured from the ai_runs table. 'Reference' is what the same tokens would cost on
     a paid model; FreelanceGuard runs on a free local model."
   - **Errors and empty state:** show API errors as is; with no runs, show "No AI runs in this
     period."
2. **Link:** in `components/user-switcher.tsx`, for admins only, a small button **"AI usage"** →
   `/admin-usage`, next to "Log out".
3. **`lib/types.ts`:** add the two response types (add only).

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are editing the FreelanceGuard Expo app in `apps/mobile/`. You can read and edit files only.
**Use only your file tools. Never try to run a shell command: it will be denied and your run will
stop.** Read only files inside the workspace (`node_modules` is not available). No new packages.
Strict TypeScript, no `any`, no `console.log`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json` (`/admin/ai-usage` and its
schemas), `apps/mobile/src/lib/session.tsx`, `apps/mobile/src/lib/api.ts`,
`apps/mobile/src/lib/format.ts`, `apps/mobile/src/components/ui.tsx`,
`apps/mobile/src/components/user-switcher.tsx`, `apps/mobile/src/app/_layout.tsx`.

[Supervisor: paste "Design" here.]

**Edit or create only:** `apps/mobile/src/app/admin-usage.tsx`, `apps/mobile/src/app/_layout.tsx`
(the route only), `apps/mobile/src/components/user-switcher.tsx` (the admin link only),
`apps/mobile/src/lib/types.ts` (add only). When done, list every file and one line each.

---

## Acceptance checks (supervisor)

Regenerate `openapi.json` first. Then run `npx tsc --noEmit -p .` and a web export. With curl as
Admin (demo-login `00000000-0000-0000-0000-000000000003`) against an API that has M11-01, call
`GET /admin/ai-usage?days=30` → 200; as Asha it must return 403. Do not commit.
