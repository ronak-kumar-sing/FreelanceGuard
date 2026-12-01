# Brief M9-01 — App shell: demo user switcher, deals list, deal page, and CORS

- **Milestone:** M9 Frontend (Expo + NativeWind, also exported for the web, D1). CLAUDE.md M9.
  Decisions D1, D17 (Jyoti approved the npm downloads on 2026-11-27), D19 (this brief).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Goal for today:** a prototype Jyoti can demo on her laptop in the browser. Real login (M10)
  comes later; until then the app uses the existing fake login (`X-User-Id`).
- **Status:** ready to run

## Already done by Claude (do not redo)

- `apps/mobile` was created with `@expo/agent-cli new` (Expo SDK 58, Expo Router, TypeScript,
  React 19.3, React Native 0.88). The template demo files were deleted.
- NativeWind 4.2.7 + Tailwind CSS 3.4 are installed and configured: `tailwind.config.js`
  (content `./src/**/*.{js,jsx,ts,tsx}`), `babel.config.js`, `metro.config.js`
  (input `./src/tailwind.css`), `nativewind-env.d.ts`. A web export with `className` was tested.
- `apps/mobile/openapi.json` is the backend's OpenAPI spec. **Read it for every request and
  response shape.** Do not guess field names.

## D19 (Claude records it in `docs/decisions.md`)

Demo login until M10: a **user switcher** in the header picks one of the 3 seeded fake users,
and every request sends `X-User-Id`. This is the existing `auth_mode` behaviour, so no backend
change is needed except CORS.

## Design (Opus)

### Backend: CORS

- `app/config.py`: `cors_origins: list[str] = ["http://localhost:8081", "http://127.0.0.1:8081"]`.
- `app/main.py` (`create_app`): add Starlette's `CORSMiddleware` with
  `allow_origins=settings.cors_origins`, `allow_credentials=True`, `allow_methods=["*"]`,
  `allow_headers=["Content-Type", "X-User-Id", "X-FreelanceGuard-CSRF", "Authorization"]`.
- `.env.example`: `CORS_ORIGINS=["http://localhost:8081"]` with the comment
  `# Browser origins allowed to call the API (the Expo web dev server)`.
- `backend/tests/integration/test_cors.py`: a preflight `OPTIONS /deals` from
  `http://localhost:8081` asking for `X-User-Id` → allowed (the response echoes the origin); the
  same from `http://evil.example` → no `access-control-allow-origin` header.

### Frontend: files (all in `apps/mobile/src/`)

Style: NativeWind `className` only (no `StyleSheet`), plain React Native components (`View`,
`Text`, `Pressable`, `ScrollView`, `TextInput`, `ActivityIndicator`). Use `expo-router`
(`Stack`, `Link`, `useRouter`, `useLocalSearchParams`, `useFocusEffect`). **No new npm packages.**
Calm, clean look: white cards on `bg-slate-50`, `slate-900` text, one accent colour
(`indigo-600`), rounded corners (`rounded-xl`), max content width 960 px, centred.

1. **`lib/config.ts`**: `export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";`
2. **`lib/demo-users.ts`**: the 3 seeded fake users:
   - `00000000-0000-0000-0000-000000000001` "Asha", role label "Client";
   - `00000000-0000-0000-0000-000000000002` "Kenji", role label "Freelancer";
   - `00000000-0000-0000-0000-000000000003` "Admin", role label "Admin".
3. **`lib/session.tsx`**: `SessionProvider` and `useSession()` → `{ user, setUser, users }`.
   The default is Asha. On web, remember the choice in `localStorage` under `fg_demo_user`
   (guard with `typeof window !== "undefined"`).
4. **`lib/api.ts`**:
   - `class ApiError extends Error { status: number }`;
   - `api<T>(path, { method?, json?, form?, userId })`. It sends `X-User-Id`, JSON or
     `FormData`, and parses JSON. A response that is not ok throws `ApiError` whose message is
     FastAPI's `detail`: if it is a string, use it; if it is a list, join the `msg` fields with "; ".
   - A 204 response returns `undefined`.
   - A network failure throws `ApiError(0, "Cannot reach the FreelanceGuard API at {API_URL}. Is it running?")`.
5. **`lib/types.ts`**: TypeScript types copied from `openapi.json` for: `DealDetailOut`,
   `MilestoneOut`, `VersionOut`, `BalancesOut`, `EventOut`, and the enums `DealStatus`,
   `MilestoneStatus`, `Currency`, `Country`, `Action` as string unions.
6. **`lib/format.ts`**:
   - `formatMoney(amount: number, currency)`: **JPY amounts are whole yen** → `¥12,000`;
     **INR amounts are paise** → `₹1,234.50`. Use `Intl.NumberFormat`.
   - `formatDate(iso)` → for example `15 Dec 2026`.
7. **`components/ui.tsx`**: `Screen` (a scroll view, padding, centred, max width), `Card`,
   `H1`, `H2`, `Muted`, `Badge` (a colour per status: draft slate, locked/funded indigo,
   submitted/revision amber, paid/completed emerald, disputed/ghosted rose, refunded/cancelled/
   transferred slate), `Button` (`variant` primary | secondary | danger, `loading`, `disabled`,
   `onPress`), `ErrorBox` (red card with the message), `Loading`.
8. **`components/user-switcher.tsx`**: a row of 3 pills ("Asha · Client", "Kenji · Freelancer",
   "Admin"). The active pill is filled indigo. Small text "Demo login" before it.
9. **`app/_layout.tsx`**: `import "../tailwind.css";` on the first line; `SessionProvider`;
   a `Stack` with the header title "FreelanceGuard" and `headerRight` = the user switcher. Routes:
   `index` (title "Deals"), `deals/[id]` (title "Deal"), `deals/new` (title "New deal").
10. **`app/index.tsx`** (the deals list):
    - `GET /deals` as the current user. Reload when the user changes and when the screen
      gets focus.
    - Each row is a `Card`, tappable to `/deals/{id}`: the title, a status badge, the total
      (`formatMoney`), country and currency, the milestone count, and "You are the client /
      freelancer".
    - A primary "New deal" button links to `/deals/new`, shown only when the current user is Asha.
    - An empty state: "No deals yet." plus the button. A "Refresh" button. `ErrorBox` on error.
11. **`app/deals/[id].tsx`** (the deal page, read-only in this slice):
    - `GET /deals/{id}`, `GET /deals/{id}/balances`, `GET /deals/{id}/events/verify`,
      `GET /deals/{id}/events`.
    - **Header card:** title, status badge, country, currency, total, the locked version
      number (or "Not locked yet"), and "Your role: client / freelancer / viewer".
    - **Milestones:** one card each: "Milestone {position}", title, price, due date, a status
      badge, and the done_when items as bullets.
    - **Money card:** client wallet, escrow, freelancer wallet (`formatMoney`).
    - **Trust card:** "Event log verified" with a green tick when verify is all true (else a
      red warning), and the number of events.
    - A "Refresh" button. Leave a clearly marked spot inside each milestone card for action
      buttons: `{/* M9-02: milestone actions */}`.
12. **`app/deals/new.tsx`**: a placeholder card "Create a deal from a chat: coming in the next slice."

## Prompt for the worker (send exactly this, with the D19 and Design sections pasted in)

You are writing code for FreelanceGuard: a Python 3.12 FastAPI backend in `backend/` and an Expo
(React Native + web) app in `apps/mobile/`. You can read and edit files only. **Use only your
file tools. Never try to run a shell command: it will be denied and your run will stop.** The
working directory is the repo root. **No new dependencies** (Python or npm). All data is fake.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/package.json`, `apps/mobile/tsconfig.json`,
`apps/mobile/tailwind.config.js`, `apps/mobile/openapi.json` (the paths and schemas you use),
`backend/app/main.py`, `backend/app/config.py`, `.env.example`,
`backend/tests/integration/conftest.py`, `backend/tests/integration/test_gate1.py` (how the API is
called).

[Supervisor: paste "D19" and "Design" here.]

**Edit or create only these files:** `backend/app/config.py` (the 1 setting), `backend/app/main.py`
(the middleware only), `.env.example` (the 1 line and comment), `backend/tests/integration/test_cors.py`,
and in `apps/mobile/src/`: `lib/config.ts`, `lib/demo-users.ts`, `lib/session.tsx`, `lib/api.ts`,
`lib/types.ts`, `lib/format.ts`, `components/ui.tsx`, `components/user-switcher.tsx`,
`app/_layout.tsx`, `app/index.tsx`, `app/deals/[id].tsx`, `app/deals/new.tsx`.

**Rules:** only these files. No `.env`. Strict TypeScript (no `any`; use `unknown` and narrow).
No `console.log` left in the app. Python: Ruff must pass (lines at most 100 characters). When
done, list every file and one line each.

---

## Acceptance checks (supervisor)

In `backend/`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.

In `apps/mobile/`:
- `npx --yes @expo/agent-cli@latest typecheck` → no errors;
- `CI=1 npx expo export --platform web --output-dir <scratchpad>/web-m9-01` → it succeeds.

Then a live check. Start the API with `uv run fastapi dev app/main.py --port 8000` in `backend/`
(background; the dev database must be migrated: `uv run alembic upgrade head`, and seeded with
`uv run python -m app.db.seed` if a seed command exists). Then
`curl -s -H "X-User-Id: 00000000-0000-0000-0000-000000000001" localhost:8000/deals` → 200 JSON,
and a preflight with `curl -si -X OPTIONS -H "Origin: http://localhost:8081" -H "Access-Control-Request-Method: GET" -H "Access-Control-Request-Headers: x-user-id" localhost:8000/deals`
→ it shows `access-control-allow-origin: http://localhost:8081`.

**Leave the API running** and report its port and how it was started. Do not commit.
