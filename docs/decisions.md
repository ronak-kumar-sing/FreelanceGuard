# DealGuard — Decisions

Every change to the design doc or to `CLAUDE.md` is written here first, with the reason.
Newest at the bottom. Never edit an old decision; add a new one that replaces it.

## D1 — Frontend is Expo + NativeWind (2026-11-23)

- **Decision:** the frontend is an Expo (React Native) app styled with NativeWind (Tailwind
  classes for React Native). It replaces React + Vite + Tailwind + shadcn/ui.
- **Why:** Jyoti's choice. One codebase gives iOS, Android and web.
- **What stays the same:** the backend (Python, FastAPI, Postgres on Neon, our own login),
  the AI features, the ₹0 budget and the build order. The app is still built in **M9**.
- **Gate 3 still works:** Expo runs in the browser (`expo export --platform web`), so "two
  users finish a full deal in the browser" is still the test. Render hosts the web export as a
  static site.
- **Rules:** use the Expo skills (`expo-overview` first, then `expo-project-structure`,
  `expo-design-system`, NativeWind setup). Run Expo commands through
  `npx --yes @expo/agent-cli@latest`. Check versions for the SDK we install, not "latest".

## D2 — Opus plans and writes prompts, Antigravity (Gemini) writes the code (2026-11-23)

- **Decision:** Claude (main session + the `antigravity-supervisor` Opus agent) designs each
  slice and writes the prompt ("brief"). An Antigravity CLI worker
  (`gemini-3.8-flash-high`, high effort) writes the code. Opus then reviews the diff, runs
  Ruff and pytest, and explains the code to Jyoti.
- **Why:** Jyoti's choice. This replaces LEARN mode as the default.
- **Rules:**
  1. Every brief is saved in `docs/briefs/` before it runs, so Jyoti can read the exact prompt.
  2. Small slices only. One brief = one small, testable change. Never a whole milestone.
  3. Workers never commit, push, deploy, install outside the brief, or read `.env`.
  4. Workers send code to Google, so briefs and code use **fake data only** (golden rule 5).
  5. Headless workers cannot run shell commands yet (found in the test on 2026-11-23).
     So workers write files, and the supervisor runs `uv`, Ruff and pytest. A narrow
     allow-rule may be added later, only with Jyoti's approval.
  6. A worker's `SUCCESS` status is not proof. Opus checks the answer, the diff and the tests.
  7. Jyoti still must be able to explain every line: Opus explains each slice and quizzes her.
     The golden rules in `CLAUDE.md` do not change.

## D3 — The branch `feat/dealguard-mvp` is kept but not used (2026-11-23)

- **Decision:** this branch (one commit, an Expo SDK 58 shell with Clerk, Supabase and Vitest)
  is not merged. We build on `main` from the design doc.
- **Why:** Clerk and Supabase conflict with the design (own login, Neon, ₹0 budget), and it
  has no backend or AI code.
- **Reuse later:** its Expo config ideas and brand images (`apps/mobile/assets/brand/`) can
  be copied in M9. The leftover untracked files from it were moved to
  `~/.Trash/DealGuard-leftovers-2026-11-23`.

## D4 — Domain model basics for M1 (2026-11-23)

- **Plain Python first:** M1 uses `dataclasses` and `Enum`s. Pydantic comes in M2 (API
  schemas) and SQLAlchemy in M3 (tables). The domain code in `backend/app/domain/` has no
  web or database imports.
- **Money:** `int` in the smallest unit (paise for INR, yen for JPY), never `float`. A `Money`
  value carries its currency. Adding two different currencies is an error.
- **One currency per deal:** INR or JPY. Every milestone price must use the deal's currency.
  (Answers open question 14.)
- **Countries:** `IN` (India) and `JP` (Japan). The country decides which rules apply, for
  example clause 9 (Japan's required terms) exists only for `JP` deals.
- **Contract numbers are normal code:** the defaults from the design doc (3 revisions, 7-day
  auto-release, 2 working days to reply, weekly check-in, 3-day grace period, 60-day payment
  limit in Japan) live in one typed `ContractTerms` object, never in AI output.
- **Milestone status:** an `Enum` with draft, funded, submitted, revision, paid, disputed,
  ghosted, refunded. Which moves are allowed is decided in M3 (the state machine), not in M1.
  (Open question 16 stays open until M3.)

## D5 — M2 API setup (2026-11-23)

- **New dependencies (approved by Jyoti):** `fastapi` (brings `pydantic`), `pydantic-settings`,
  `uvicorn` (runs the server), and `httpx` as a dev dependency (FastAPI's `TestClient`).
- **In-memory storage for M2:** deals live in an `InMemoryDealRepository` behind a
  `DealRepository` protocol. M3 swaps in Postgres without changing the endpoints.
- **No users in M2:** client and freelancer arrive in M3 with a simple fake-user header (for
  Gate 1). Real login is M10. (Open question 13.)
- **Money in JSON:** prices are integers in the smallest unit (paise or yen), using the deal's
  currency. Floats, strings and booleans are rejected.
- **One source for defaults:** API terms are optional; any term left out takes its default
  from `ContractTerms` in the domain code.
- **Errors:** invalid input returns 422 with a clear message; an unknown deal id returns 404.
- **Notes from the M2 run:** `fastapi` 0.165.0 also installs `opentelemetry-api` (an indirect
  dependency, not one we chose). Starlette 1.10 warns that `TestClient` should use `httpx2`
  instead of `httpx`; switching is a new dependency, so it waits for Jyoti's OK.
