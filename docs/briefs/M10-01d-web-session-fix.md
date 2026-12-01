# Brief M10-01d — Web logins work when the API is on another site (D28)

- **Milestone:** M10 (a fix to M10-01c). Decisions D25, D28 (below).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Status:** ready to run

## Why (seen in the browser on 2026-12-01)

On the web, the app relied only on the `fg_session` cookie. The page runs on `localhost:8081`, but
the API URL was `http://192.168.1.15:8000`. These are different **sites**, so the browser does not
send a `SameSite=Lax` cookie: signup 201 → login 200 → `GET /deals` 401 → the user is logged out
again. The same happens after deploy, because `*.onrender.com` subdomains are different sites.

## D28 (Claude records it)

- The web app **also** keeps the access token in memory and sends `Authorization: Bearer`, like
  the native app. This works across sites.
- The cookie still exists and only helps a page reload stay logged in when the API is on the same
  site.
- On the web, the default API URL uses the page's own host, so local development is same-site.

## Design (Opus)

1. **`apps/mobile/src/lib/config.ts`:** `API_URL` is computed as follows:
   - On web (`Platform.OS === "web"` and `typeof window !== "undefined"`): use
     `process.env.EXPO_PUBLIC_WEB_API_URL` if set; otherwise
     `${window.location.protocol}//${window.location.hostname}:8000`.
   - Elsewhere: `process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000"`.
   - Export a function `apiUrl()` if a module-level constant cannot read `window` safely during
     the export or server render; then update `lib/api.ts` to call it.
2. **`apps/mobile/src/lib/session.tsx`:**
   - keep the token from `login`, `signup` (its login step) and `demoLogin` **on every platform**:
     delete the `Platform.OS === "web" ? null : ...` branch;
   - update the comment: the token is in memory only, on every platform; the cookie is an extra
     that restores the session after a web reload when the API is on the same site.
3. **`apps/mobile/src/lib/api.ts`:** no change, unless step 1 needs it. It already sends the
   bearer token when one exists, plus `credentials: "include"` on web.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are editing the FreelanceGuard Expo app in `apps/mobile/`. You can read and edit files only.
**Use only your file tools. Never try to run a shell command: it will be denied and your run will
stop.** Read only files inside the workspace (`node_modules` is not available). No new packages.
Strict TypeScript, no `any`, no `console.log`. Never put a token in `localStorage`.

**Read first:** `apps/mobile/src/lib/config.ts`, `apps/mobile/src/lib/api.ts`,
`apps/mobile/src/lib/session.tsx`.

[Supervisor: paste "Why" and "Design" here.]

**Edit only:** `apps/mobile/src/lib/config.ts`, `apps/mobile/src/lib/session.tsx`, and
`apps/mobile/src/lib/api.ts` (only if step 1 needs it). When done, list every file and one line
each.

---

## Acceptance checks (supervisor)

`npx tsc --noEmit -p .`, a web export to the scratchpad, and `grep -rn localStorage src` (no token
use). Do not touch ports 8000 and 8081. Do not commit. Claude tests signup, login and the demo login
in the browser.
