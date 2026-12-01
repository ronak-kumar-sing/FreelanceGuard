# Brief M10-01c — Login and sign-up screens, real sessions in the app

- **Milestone:** M10 Auth and security (the app side). Decisions D18, D25.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M10-01 (login API) and M10-01b (`/auth/config`, `/auth/demo-login`, jwt default).
- **Status:** ready to run

## Design (Opus)

All in `apps/mobile/src/`. **Read `apps/mobile/openapi.json`** for the `/auth/*` shapes (the
supervisor regenerates it first). No new npm packages. NativeWind only. Strict TypeScript.

### 1. API client (`lib/api.ts`)

- Web: send cookies with every request: `credentials: "include"`.
- Every request that is not GET or HEAD adds the header `X-FreelanceGuard-CSRF: 1`. The backend
  requires it for cookie logins.
- If the session has an access token (native), add `Authorization: Bearer <token>`.
- Stop sending `X-User-Id`. Remove the `userId` option, and update every caller in the same run
  (search the whole `src/` folder).
- A 401 response clears the session (the user goes back to the login screen). Do this through a
  callback that the session provider registers, so `api.ts` does not import React.

### 2. Session (`lib/session.tsx`)

- **State:** `user: SessionUser | null` (`{ id, name, roleLabel }`), `token: string | null`
  (kept **in memory only**, never in `localStorage`), `ready: boolean`, and `config` (from
  `GET /auth/config`).
- **On start:** load the config, then `GET /auth/me`. On web the cookie may already be there; on
  native there is no token after a restart, so the user logs in again. That is fine for a
  prototype, and is said in a code comment. `ready` becomes true afterwards.
- **Functions:** `login(email, password)`, `signup(email, displayName, password)` (then logs in),
  `demoLogin(userId, name, roleLabel)`, `logout()` (`POST /auth/logout`, then clear everything).
- **`roleLabel`:** "Admin" if `is_admin`; else "Client" or "Freelancer" for the seeded demo users
  (from `config.demo_users`); else "Freelancer". For a rescue candidate opened from the rescue
  page, the caller passes "Invited freelancer".
- **Keep `actAs(user)` working:** it now calls `demoLogin(user.id, user.name, user.roleLabel)`, so
  the rescue page's "Demo: open as this freelancer" keeps working without changes.
- Remove the `fg_demo_user` `localStorage` code.

### 3. Screens

- **`app/login.tsx`:**
  - "Log in to FreelanceGuard": email and password inputs, the "Log in" button, the error box
    ("Wrong email or password" comes from the API), and a link "New here? Create an account".
  - When `config.demo_login` is true, a card **"Demo accounts (fake data)"** with one button per
    `config.demo_users` entry, for example "Asha · Client". The button calls `demoLogin`.
- **`app/signup.tsx`:**
  - email, display name and password inputs;
  - the API's rules shown under the password input as a hint: "10 or more characters, not a
    common password";
  - the API error text shown as is;
  - after success, go to `/`.
- **Route guard in `app/_layout.tsx`:** until `ready`, show a centred `ActivityIndicator`. If
  there is no user and the route is not `login` or `signup`, render `<Redirect href="/login" />`
  (from `expo-router`). If there is a user and the route is `login`, redirect to `/`. Add both
  routes to the `Stack` (titles "Log in" and "Create account").
- **The bar under the header (`components/user-switcher.tsx`):**
  - logged in: "Signed in as {name} ({roleLabel})" and a **"Log out"** button;
  - plus, only when `config.demo_login` is true, the demo pills, which now call `demoLogin`.
    Keep the narrow-screen short labels and the horizontal scroll from M9-07.
  - Not logged in: the bar is hidden.

### 4. Keep every screen working

Every screen that used `useSession().user.id` must still work with the new session. The
`user` is `null` only on the login and signup screens. Search all of `src/app` and
`src/components` for `useSession` and `userId:`.

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are editing the FreelanceGuard Expo app (React Native + web) in `apps/mobile/`. You can read
and edit files only. **Use only your file tools. Never try to run a shell command: it will be
denied and your run will stop.** No new npm packages. Strict TypeScript (no `any`; use `unknown`
and narrow). No `console.log`. Never store a token in `localStorage` or log it.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/openapi.json` (the `/auth/...` paths and
schemas), and every file in `apps/mobile/src/`.

[Supervisor: paste "Design" here.]

**Edit or create only files in `apps/mobile/src/`.** When done, list every file and one line each.

---

## Acceptance checks (supervisor)

1. Before the worker: regenerate `apps/mobile/openapi.json` from the backend app (the same
   Python snippet used before, `create_app(settings=Settings(_env_file=None, app_env='test'))`).
2. `npx tsc --noEmit -p .`, a web export to the scratchpad, and `grep -rn "localStorage" src`:
   only non-token uses are allowed.
3. Live check against a **second** API on port 8010, started with the default settings (jwt).
   Do not touch port 8000. With curl:
   - `GET /auth/config`;
   - `POST /auth/demo-login` for Asha → token;
   - `GET /deals` with `Authorization: Bearer` → 200;
   - the same with the cookie and no CSRF header on a POST → 403;
   - with `X-FreelanceGuard-CSRF: 1` → OK.

   Stop port 8010 afterwards.
4. Do not commit. Claude checks the screens in the browser and on the emulator.
