# Brief M10-02b — Verify-email screens in the app (banner, demo inbox, verify link)

- **Milestone:** M10 (the app side of M10-02). Decisions D26, D28.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M10-02 (`POST /auth/verify-email`, `POST /auth/resend-verification`,
  `GET /auth/outbox`, `UserOut.email_verified` and `is_admin`).
- **Status:** ready to run

## Design (Opus)

All in `apps/mobile/src/`. **Read `apps/mobile/openapi.json`** (the supervisor regenerates it first).
No new packages. NativeWind only. Strict TypeScript.

1. **Session (`lib/session.tsx`):**
   - `SessionUser` gets `emailVerified: boolean` and `isAdmin: boolean`, filled from `UserOut`.
   - `roleLabel` uses `is_admin` first.
   - Add a `refreshUser()` function: it calls `GET /auth/me` and updates the user.
2. **Banner (`components/verify-banner.tsx`, new):** shown in the `screenLayout` under the user
   bar, only when the user is logged in and `emailVerified` is false.
   - Text: "Verify your email to create deals and accept contracts."
   - A button **"Open demo inbox"** → `/inbox`.
   - A button **"Resend email"** → `POST /auth/resend-verification`, then a short "Sent." note.
3. **Demo inbox (`app/inbox.tsx`, new; Stack title "Demo inbox"):**
   - A note: "Demo only: FreelanceGuard does not send real email. Messages are kept here."
   - `GET /auth/outbox`: one card per message, with the subject, the date and the body text.
   - If the body contains a `/verify-email?token=...` link, extract the token with a regex and
     show a primary button **"Verify my email"**. It calls `POST /auth/verify-email {token}`,
     then `refreshUser()`, then shows "Email verified." and a link back to "Deals".
   - A 404 from the outbox means production: show "The demo inbox is off on this server."
4. **Verify link page (`app/verify-email.tsx`, new; title "Verify email"):**
   - reads `token` from `useLocalSearchParams`;
   - on mount, calls `POST /auth/verify-email`;
   - shows "Email verified." or the API error;
   - if the user is logged in, calls `refreshUser()`.
   - This page must open **without** login. Add `verify-email` to the route guard's list of public
     routes, next to `login` and `signup`.
5. **Small polish:** on the deals list and the new-deal page, when the API answers 403 `"Verify
   your email first"`, the existing `ErrorBox` already shows the message. Add the "Open demo
   inbox" button inside that error state if it is easy, and skip it otherwise.

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are editing the FreelanceGuard Expo app in `apps/mobile/`. You can read and edit files only.
**Use only your file tools. Never try to run a shell command: it will be denied and your run will
stop.** Read only files inside the workspace (`node_modules` is not available). No new packages.
Strict TypeScript, no `any`, no `console.log`. Never store a token in `localStorage`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json` (the `/auth/...` paths),
`apps/mobile/src/lib/session.tsx`, `apps/mobile/src/lib/api.ts`, `apps/mobile/src/app/_layout.tsx`,
`apps/mobile/src/app/login.tsx`, `apps/mobile/src/components/user-switcher.tsx`,
`apps/mobile/src/components/ui.tsx`.

[Supervisor: paste "Design" here.]

**Edit or create only files in `apps/mobile/src/`.** When done, list every file and one line each.

---

## Acceptance checks (supervisor)

1. Regenerate `apps/mobile/openapi.json` first.
2. `npx tsc --noEmit -p .` and a web export.
3. Do not touch ports 8000 and 8081. Do not commit. Claude tests the flow in the browser: sign up,
   see the banner, open the demo inbox, verify, see the banner go away.
