# FreelanceGuard — Decisions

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

## D3 — The branch `feat/freelanceguard-mvp` is kept but not used (2026-11-23)

- **Decision:** this branch (one commit, an Expo SDK 58 shell with Clerk, Supabase and Vitest)
  is not merged. We build on `main` from the design doc.
- **Why:** Clerk and Supabase conflict with the design (own login, Neon, ₹0 budget), and it
  has no backend or AI code.
- **Reuse later:** its Expo config ideas and brand images (`apps/mobile/assets/brand/`) can
  be copied in M9. The leftover untracked files from it were moved to
  `~/.Trash/FreelanceGuard-leftovers-2026-11-23`.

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

## D6 — M3 core: database, state machine, ledger, contract lock, event log (2026-11-23)

- **Database for development:** Postgres 18.7 from Homebrew on Jyoti's Mac, with pgvector
  0.8.7 (for M6). Tests use a separate `freelanceguard_test` database. Neon comes in M14.
- **New dependencies (approved by Jyoti):** `SQLAlchemy` 2.1.x, `alembic` 1.20.x,
  `psycopg[binary]` 3.3.x.
- **Order:** pure logic first (state machine, ledger rules, hashing), then the database, then
  the API. Pure logic has no database imports and is tested without Postgres.
- **Users before login (open question 13):** a `users` table with fake seed users (client,
  freelancer, admin). The API reads an `X-User-Id` header until M10. Every deal query checks
  that the user belongs to the deal.
- **Milestone state machine (open question 16):** only these moves are allowed.

  | Action | From | To | Who | Extra rule |
  | --- | --- | --- | --- | --- |
  | fund | draft | funded | client | contract must be locked |
  | submit | funded, revision | submitted | freelancer | |
  | request_revision | submitted | revision | client | revisions used < limit |
  | approve | submitted | paid | client | |
  | auto_release | submitted | paid | system | 7-day timer (M13) |
  | open_dispute | funded, submitted, revision, ghosted | disputed | client, freelancer | |
  | resolve_pay | disputed | paid | admin | |
  | resolve_refund | disputed | refunded | admin | |
  | mark_ghosted | funded, revision | ghosted | system | abandonment rule (M13) |
  | extend | ghosted | funded | client | |
  | cancel_refund | ghosted | refunded | client | only if no work was submitted |

  `paid` and `refunded` are final. If work was submitted, a refund needs a dispute and an admin.
- **Ledger:** double entry with signed integer postings. Accounts: `world` (outside money),
  `client_wallet` (per user), `escrow` (per milestone), `freelancer_wallet` (per user). Every
  transaction has at least two postings in one currency that add up to zero. No account except
  `world` may go below zero. Money enters only through a `PaymentProvider`
  (`SimulatedPaymentProvider` for now).
- **Contract versions:** the contract content is canonical JSON (sorted keys, no spaces, no
  floats) with a SHA-256 hash. The deal locks when client and freelancer accept the same
  hash. A proposal expires after 7 days.
- **Event log:** one hash chain per deal. Each event stores `seq`, `prev_hash` and `hash`,
  where `hash = sha256(canonical_json({prev_hash, seq, type, payload}))`. The first event's
  `prev_hash` is 64 zeros. `verify_chain()` finds any edited or missing event.

## D7 — M4 AI core: LLMClient, ai_runs, Chat-to-Deal, Clarity Gate (2026-11-23)

- **Raw HTTP with `httpx`** (Jyoti's choice), no SDKs. `httpx` moves from a dev dependency to
  a main dependency. API facts are in `docs/references/llm-apis.md` (checked 2026-11-23).
- **Gemini uses the Interactions API** (`POST /v1beta/interactions`), which Google now calls
  the default; `generateContent` is legacy. We always send `"store": false`.
- **Default provider is Ollama** (`qwen3:4b`, local and private). Gemini (`gemini-3.5-flash-lite`
  by default) only with fake data, and only if Jyoti puts `GEMINI_API_KEY` in `.env` herself.
- **Every AI call** goes through `generate_structured()`: input size cap, output token cap,
  JSON schema sent to the model, Pydantic validation, one retry that shows the model its
  validation error, then `LLMOutputInvalid`. Each call is logged to the `ai_runs` table
  (feature, provider, model, prompt version, tokens incl. thinking, cost estimate, latency,
  attempts, status). This answers open question 12: `ai_runs` arrives in M4, Langfuse in M11.
- **Cost estimate** is an integer in micro-USD (1 USD = 1,000,000), using paid-tier list
  prices even on the free tier, so the README can show "what it would cost". Ollama is 0.
- **AI reads messy language; normal code does exact things:** a normal-code parser reads the
  WhatsApp export; the AI returns prices in whole rupees or yen and code converts them to the
  smallest unit; the Clarity Gate AI returns a score and reasons, and code decides pass
  (score ≥ 70).
- **Untrusted data:** chats and goals go inside `<untrusted_chat>` / `<untrusted_goal>` tags,
  and the system prompt says they are data, never instructions (OWASP LLM01).
- **Prompts** are versioned files in `app/ai/prompts/` (for example `chat_to_deal.v1.md`).
- **Tests never call a real model.** Unit tests use `FakeLLMClient` and `httpx.MockTransport`.
  One opt-in live test (`pytest -m live`) uses Ollama.

## D8 — M5 Change Request Classifier and the tool loop (2026-11-23)

- **Two phases, because "tools + JSON schema in one request" is not confirmed** for Gemini or
  Ollama (see `docs/references/llm-apis.md`): (1) a tool loop where the model may call
  read-only tools, at most 4 calls; (2) one `generate_structured` call with the JSON schema,
  where the user text includes the tool results inside `<untrusted_tool_results>` tags.
- **Tools are read-only and bound to one deal and milestone by our code.** Their parameters
  never include a deal id, so the model cannot read another deal. Unknown tools or bad
  arguments get an error result, not an exception. Tool arguments are validated with Pydantic.
- **Who decides:** the person who did **not** ask for the change decides (usually the
  freelancer for a client's request). Choices: accept as revision (runs `request_revision`,
  which counts against the limit), mark as new work (recorded and shown; a paid amendment after
  lock is a later task), or reject. The AI label is advice only (golden rule 1).
- **New work after lock (open question):** since M3 a locked deal cannot get new versions, so
  "new work" is recorded only. Contract amendments after lock are a separate future task.

## D9 — The classifier is always grounded in the locked scope (2026-11-23)

- **Problem found in the M5-03 live runs:** `qwen3:4b` never called `get_locked_scope`, so its
  labels were not based on the agreed "done when" list, and it invented a scope item
  ("logo colour") that is not in the list.
- **Decision:** grounding must not depend on the model choosing a tool. Our code always runs
  `get_locked_scope` itself and puts its result in the final structured call (inside
  `<untrusted_tool_results>`, like any tool result). The model may still call the other tools.
- **Normal-code check:** every `scope_items` entry of a `revision` verdict must be an exact
  item of the locked `done_when` list. If not, the answer fails validation and the model gets
  one retry with the error (the same retry as every structured call).

## D10 — M6 RAG: evidence from the event chain, law texts by article (2026-11-24)

- **Evidence comes from the hash-chained event log.** Normal code turns every event of a deal
  into a numbered item `[E<seq>]` with a fixed text template, plus the locked clauses as
  `[C<n>]` and the milestones as `[M<position>]`. The chain is verified first: if
  `verify_chain` fails, no Evidence Pack is made ("the evidence cannot be trusted").
- **Grounded answers only.** The AI returns sentences with a list of refs. Code keeps a
  sentence only if it cites at least one ref that exists; dropped sentences are reported.
- **Breach Notice:** code decides if clause 6 was triggered (milestone `funded` or `revision`,
  `now >= due_date + abandonment_grace_days`, no event by the freelancer since the due date).
  The remedies are written by code from clause 6, not by the AI. The AI drafts the wording.
  The notice is a draft until the client marks it sent (in-app; no email yet). AI never sends.
- **Law texts:** the official English translation of Japan's Freelance Act could not be fetched
  automatically (search form only; JFTC blocks automated readers). Jyoti downloads it in her
  browser into `docs/rulebook/sources/`. The site's terms allow reuse under the Public Data
  License 1.0; the translation is not the legally binding text, so citations say so.
- **India:** our own good-practice checklist in `docs/rulebook/india-good-practice.md`, citing
  the Indian Contract Act sections it relies on.
- **Embeddings:** local Ollama `qwen3-embedding:0.6b` (639 MB, 32K context, 100+ languages);
  the dimension is read from the model at setup and stored with each chunk. Checked 2026-11-24:
  1024 dimensions, unit-length vectors; an English and a Japanese sentence about the 60-day
  payment rule had cosine similarity 0.677. `/api/embed`
  returns L2-normalised vectors, so cosine distance is used.

## D11 — Runtime PDF text with pypdfium2; Docling only offline (2026-11-25)

- **Problem:** Docling needs torch (~1 GB on disk) and cannot run on Render's free server
  (512 MB memory). The design doc said Docling would also read submitted files.
- **Decision:** the deployed app reads text from submitted PDFs with `pypdfium2` (small; Docling
  uses it inside). Docling stays in the `ingest` uv group and is used only on Jyoti's Mac for the
  law texts, whose Markdown output is committed.
- **Trade-off:** pypdfium2 reads only the PDF's text layer: no layout, tables or OCR. A scanned
  PDF gives no text, and the Submission Checker must say "no readable text" instead of guessing.

## D12 — M7 Submission Checker: text and PDF only, links never opened (2026-11-25)

- **Images:** not checked in M7. `qwen3:4b` cannot see images, and Gemini's free tier is for
  fake data only. A local vision model can be added later (size checked first).
- **Links:** stored with the submission but never fetched by the server (server-side request
  forgery risk). The checker reports link-only evidence as "cannot check".

## D13 — Deal Assistant: a fixed LangGraph workflow, code decides, AI writes wording (2026-11-25)

- **Shape:** the Deal Assistant is a fixed LangGraph graph, not a free tool-calling loop:
  `gather_findings` (normal code) → `decide` (normal code) → `write_drafts` (the only LLM step:
  wording, structured output, no tools) → `save_drafts` (normal code, `agent_drafts`) →
  `wait_for_human` (`interrupt()`) → `finish`.
- **Why:** golden rule 7 (timers, deadlines and "who should be reminded" are exact things) and
  OWASP LLM06 (excessive agency). The model never chooses an action; it only words a reminder
  that code already decided to propose. Approving is the M7-03 human click, and resuming the
  graph only records the outcome.
- **State:** saved by `langgraph-checkpoint-postgres` in its own `checkpoint*` tables (made by
  `PostgresSaver.setup()`, not Alembic; Alembic ignores them). The database session and the LLM
  client are passed as LangGraph runtime context, which is not saved in checkpoints (checked
  2026-11-25). Our own `assistant_runs` table is the source of truth.
- **Versions checked 2026-11-25:** langgraph 1.2.24, langgraph-checkpoint-postgres 3.2.1,
  psycopg-pool 3.3.3 (declared directly because we import it).

## D14 — M8 evals: features run on Ollama, the judge runs on Gemini (fake data only) (2026-11-26)

- **Features under test** run on local Ollama `qwen3:4b` (and `qwen3-embedding:0.6b`), the same
  models the app uses, so the scores describe the real system.
- **LLM-as-judge** (citation faithfulness, "is this line supported by these refs?") runs on the
  Gemini free tier. A judge should be stronger than the model it grades. Golden rule 5 allows it
  because **every eval case is fake data**. Jyoti adds `GEMINI_API_KEY` to `.env` herself; no
  agent reads `.env`. Cost ₹0; the free tier has daily request limits, so judge runs are small.
- **Human labels:** the Clarity Gate golden set is labelled by Jyoti, not by an AI.
  **How it was done (2026-11-26):** Jyoti labelled g01–g06 herself in the labelling tool.
  For the other 44, Claude (Opus) suggested a label and a reason for each, with one rule ("if
  any done-when item needs an opinion, the goal is vague"), and Jyoti reviewed the full list
  and approved it. Claude never saw the Clarity Gate's own scores before suggesting. Honest
  wording for the README: "50 goals labelled by me (44 with AI-suggested labels I reviewed)".
- **Provisional Ollama judge (2026-11-27, Jyoti's choice):** the Gemini judge was skipped for
  now. The local `qwen3:4b` judge passed calibration on "supported" (6/6) but failed on
  "wrong_fact" (0/2), so judge results from it report only `faithful_rate` and carry a
  PROVISIONAL note. They must be re-run with the Gemini judge before M15 numbers are quoted.
- **Measure first, fix later:** M8 records baselines. Prompt changes come after, each with a
  before/after score. Results are saved as JSON in `backend/tests/evals/results/` and
  `docs/EVALS.md` is built from them. Never write a number that was not measured.

## D15 — Overnight autonomous run (2026-11-27)

- **Jyoti's instruction:** "take decisions by your own, complete all phases at once, also do all
  the git commits by your own" (before going to sleep).
- **What this allows:** Claude (Opus) plans each slice, runs it through the Antigravity
  supervisor as usual, reviews and tests it, and commits each slice with a clear message.
- **What it does not allow (Claude stops and leaves a note):** pushing to GitHub, creating or
  signing in to accounts (Render, Neon, Langfuse, GitHub), deploying, anything that costs money,
  reading `.env`, or skipping tests. Each new dependency is recorded here with the reason.
- **Learning is not skipped:** every slice gets a short "what to learn" note in
  `docs/LEARNING.md`, with quiz questions for the morning.
- **Gates:** each gate is checked and recorded honestly in `docs/PROGRESS.md`, including any part
  that could not be checked (for example Docker is not installed on this Mac).

## D16 — M11 observability from our own `ai_runs`; Langfuse later (2026-11-27)

- Langfuse needs a Langfuse Cloud account or a self-hosted server in Docker. Docker is not
  installed on this Mac, and accounts are Jyoti's to create (D15).
- So M11 reports cost, latency and errors per feature from the `ai_runs` table, which already
  records every AI call. Because local Ollama is free, the report also shows a **reference cost**:
  what the same tokens would cost on `gemini-3.5-flash-lite`, using our price table.
- Langfuse can be added later as one more exporter in `record_ai_run`, without touching features.

## D17 — Frontend (M9) and anything needing new downloads waits for Jyoti (2026-11-27)

- During the overnight run, the safety checker blocked `npx @expo/agent-cli` (downloading and
  running a package while the user is away). Claude did not work around it.
- So M9 (Expo + NativeWind), Gate 3 (two users finish a deal in the browser) and any step that
  needs a new download wait until Jyoti is back and can approve them.

## D18 — M10 passwords with stdlib scrypt instead of argon2 (2026-11-27)

- CLAUDE.md asks for argon2. `argon2-cffi` is not installed and new downloads wait for Jyoti
  (D17). Python's `hashlib.scrypt` is in the standard library and is also accepted by OWASP for
  password storage. Parameters: `N=2**14, r=8, p=5` (OWASP's equivalent-cost option, about 16 MB).
- The stored hash starts with `scrypt$` and its parameters, so a later move to argon2 can rehash
  each password on the user's next login, with no reset.
- JWT: PyJWT (already installed through `mcp`), HS256, `JWT_SECRET` from `.env`. Web uses an
  httpOnly cookie with a CSRF header guard; the native app sends `Authorization: Bearer`.
- **To revisit with Jyoti:** argon2 (CLAUDE.md) vs scrypt.

## D19 — Demo today: Expo web app with the demo user switcher (2026-11-27)

- **Context:** Jyoti needs to show FreelanceGuard today, on her laptop. She approved the npm downloads
  for the Expo app (this closes D17's wait) and chose to keep the Antigravity workers (D2).
- **Decision:**
  - The frontend is the Expo app in `apps/mobile` (SDK 58, Expo Router, TypeScript), styled
    with NativeWind 4.2.7 and Tailwind CSS 3.4, and shown in the browser (D1).
  - Until M10, the app logs in with a **user switcher** for the 3 seeded fake users, and sends
    `X-User-Id` (the existing fake login).
  - The API allows CORS only from the Expo web dev server (`localhost:8081`).
  - The demo runs locally with Postgres and Ollama and uses fake data only.
- **Not in today's demo:** real login (M10-01 brief is ready), Docker, deploy, Langfuse.
- **To revisit with Jyoti:** the user switcher must go once M10 login exists.

## D20 — Demo seed back-dates event times (2026-11-27)

- **Context:** A rescue can start only after a milestone is abandoned (days of silence after the
  due date). `append_event` always stamps the current time, so a deal built through the services
  is never abandoned.
- **Decision:** `app/services/demo_seed.py` builds the demo deal through the real services, then
  sets `created_at` of each step's new events to that step's past time. `created_at` is not part
  of the event hash, so `verify` still passes. The ledger rows keep the real time (top-up has no
  time parameter). The seed refuses to run when `app_env` is prod.
- **Why it is acceptable:** it is fake demo data on a laptop, and existing tests already
  back-date events the same way. It must never be used on real data.

## D21 — A rescue contract keeps the original milestone text (2026-11-28)

- **Context:** At confirm, the new contract copies the unfinished milestones word for word. In the
  demo deal that includes the client's email and a fake attack line. The new freelancer is
  revealed by then, so names and contacts are allowed, but the attack line is carried along.
- **Decision (Claude, under Jyoti's "take decisions and complete it"):** keep the text exactly as
  the client agreed. Code must not silently rewrite contract text. The attack line is inert text
  for people; the Submission Checker still removes such lines before any AI reads a delivery.
- **To revisit with Jyoti:** let the client edit the new contract before confirming (a proper new
  version), which is the clean fix.

## D22 — Public demo deploy: Render + Neon, Gemini free tier, demo login (2026-11-28)

- **Context:** Jyoti wants a public link for the prototype (M14). Ollama cannot run on Render's
  free plan. Real login (M10) is not built yet.
- **Decision (Jyoti chose Gemini and "start now"):**
  - **Hosting:** Render free web service for the API (region Singapore, `rootDir: backend`, uv
    from `uv.lock`, migrations in the start command because `preDeployCommand` is paid-only),
    Render static site for the Expo web export (single-page mode), Neon free Postgres
    (Singapore) with pgvector. Defined in `render.yaml`; every secret is `sync: false`.
  - **AI online:** Gemini free tier for text and a new Gemini embedding client (1024 dimensions,
    `gemini-embedding-001`, vectors normalised in code). Golden rule 5: fake data only, so every
    page shows a "Demo with fake data" banner. The key must come from a Google project with
    **billing off**, so abuse can only use up the free quota (₹0).
  - **`APP_ENV=demo`:** a new environment for the public demo. The demo seed may run there; it
    still refuses `prod`.
  - **Seeding:** free Render services have no shell, so the cloud database is seeded once from
    Jyoti's laptop with `python -m app.services.cloud_seed`, pointing `DATABASE_URL` at Neon.
- **Accepted risks (fake data only, to fix in M10):** anyone with the link can switch to any demo
  user; no rate limits or daily AI budget yet; anyone can create deals, so the free database and
  AI quota can be used up. The free API sleeps after 15 minutes (first request about 1 minute).

## D23 — The product is renamed DealGuard → FreelanceGuard (2026-12-01)

- **Context:** Jyoti renamed the app to FreelanceGuard and started the rename with an editor
  replace, which added a space after the new name ("FreelanceGuard -api", "FreelanceGuard _test").
- **Decision:** Claude finished it with a script that rebuilt every file from the last commit with
  an exact rename, and refused any file with other edits (none had). Her partial version is not
  needed any more.
  - Display name **FreelanceGuard**; machine names lowercase **freelanceguard**: databases
    `freelanceguard` / `freelanceguard_test`, Render services `freelanceguard-api` /
    `freelanceguard-web`, package `freelanceguard-backend`, `freelanceguard-pat`.
  - Short prefixes follow: MCP tokens `fgp_` (was `dgp_`), `fg_demo_user`, `fg_session`, header
    `X-FreelanceGuard-CSRF`. Old local dev tokens stop working (fake data).
  - The design doc is now `docs/freelanceguard-prototype.md`.
  - Prompt files changed only the product name, so their version numbers stay (no eval rerun).
  - The GitHub repo was renamed to `ronak-kumar-sing/FreelanceGuard` the same day (GitHub
    redirects the old URL). Kept as "DealGuard": the laptop folder `~/Desktop/DealGuard`. The
    old local `dealguard` databases are left untouched.

## D24 — Worker model is now gemini-4-hydrogen-high (2026-12-01)

- **Context:** Antigravity (`agy` 1.5.21) no longer offers `gemini-3.8-flash-high`. It lists only
  `gemini-4-hydrogen-high`, `-xhigh`, `-medium` and `-low`. The M9-07 supervisor stopped instead
  of swapping models on its own.
- **Decision (Jyoti):** workers use `gemini-4-hydrogen-high` with `--effort high`. Everything else
  in D2 stays: Claude writes the briefs and reviews; workers only write files.
- Earlier briefs keep the old slug as a record of what ran then.

## D25 — Real login by default, one-click demo login outside production (2026-12-01)

- **Context:** M10-01 added real login (D18). Demos must stay fast, and the rescue demo needs to
  "open as" any invited freelancer.
- **Decision:** `auth_mode` defaults to `jwt`. Outside production, `POST /auth/demo-login` issues a
  real token for an existing (fake) user, and `GET /auth/config` tells the app which demo users to
  offer. The D19 user switcher calls the demo login, so `X-User-Id` remains only for tests
  (`auth_mode=fake`). Production refuses to start with demo login on.
- **Tokens:** the web uses the httpOnly `fg_session` cookie plus the `X-FreelanceGuard-CSRF`
  header on writes; the native app keeps its bearer token in memory only (log in again after a
  restart).
- **Known limits until M10-03:** no rate limit on login, signup or demo login; logout does not
  revoke a copied token before it expires (12 hours).

## D28 — Web sessions use the bearer token too; the cookie is only a bonus (2026-12-01)

- **Context:** In the browser check of M10-01c, signup and login worked, but the next request got
  401. The page was on `localhost:8081` and the API on `192.168.1.15:8000`, which are different
  sites, so the browser did not send the `SameSite=Lax` cookie. Deployed, the web app and API are
  also different sites (`*.onrender.com` is a public suffix).
- **Decision:** on every platform the app keeps the access token in memory and sends
  `Authorization: Bearer`. The httpOnly cookie remains, and only restores a web session after a
  reload when the API is on the same site. In local development the web app calls the API on its
  own host by default (`localhost` → `localhost:8000`); a deploy can set `EXPO_PUBLIC_WEB_API_URL`.
- **Trade-off:** a web page reload logs the user out when the API is on another site. That is
  acceptable for the prototype; serving the API under the web app's domain (`/api`) is the clean
  fix for M14.

## D26 — Email verification through a local outbox (2026-12-01)

- **Context:** Golden rule 3 allows email verification only (no ID documents). Golden rule 4 (₹0)
  rules out a paid email service for now.
- **Decision:** verification is real (a signed 24-hour `email_verify` token), but every message is
  written to an `email_outbox` table instead of being sent. Outside production the app has a "Demo
  inbox" that shows the user's own messages, so the link can be clicked in a demo. In real-login
  mode an unverified user can browse, but cannot create a deal or accept a contract. Seeded demo
  users are verified. A real email provider can later read the same outbox.

## D27 — Rate limits and a daily AI budget per user (2026-12-01)

- Login-type endpoints (login, signup, demo login, verify email, resend) are limited per client IP
  (10 per minute). AI endpoints are limited per user (6 per minute), and each user has a daily AI
  budget (50 AI requests per UTC day). Both answer 429 with a clear message and `Retry-After`.
- The minute limiter is in memory (one server process on Render free; it resets on restart). The
  daily budget is stored in Postgres (`ai_budget_usage`, one atomic upsert per request), so it
  survives restarts. Behind Render's proxy the client IP comes from `X-Forwarded-For`
  (`TRUST_PROXY_HEADERS=true`).

## D29 — Fixes from the portfolio review (2026-12-25)

- **Context:** a full review ran the app from a clean checkout and tried the main flows.
- **Work is sent only as a submission** (note, link or file). The plain `submit` action is now
  refused. Before, an empty `submit` after a revision request let the 7-day timer count from the
  old delivery and pay at once.
- **"Extend" restarts the grace period** of clause 6. Before, the milestone was marked ghosted
  again on the next page load. The due date in the locked contract does not change.
- **Each side sees only its own wallet** in deal balances (the admin sees both). A wallet holds
  money from all deals, so the other side must not see it.
- **Demo login works only for accounts without a password** (the seeded fake users). Before, it
  could open any account. This changes the endpoint described in D25.
- **Clear errors instead of crashes:** prices and top-ups are at most 10^12 minor units, contract
  term days are 1 to 365, and bad characters give 422. When the model is down, AI endpoints give
  503.
- **The demo seed makes one React Native freelancer available today**, so a rescue on the demo deal
  finds candidates. The eval fixtures do not change.

## D30 — The project is credited to Ronak Kumar Singh (2026-12-25)

- The README and the design document byline now name Ronak Kumar Singh, the name on the GitHub
  profile, instead of "Jyoti". Older working notes keep the old name.
- The README also points to the capstone report, which names a team of five.

## D31 — Premium look: navy + brass, Manrope, bottom tabs (2026-12-26)

- **Context:** The app worked, but it looked like a template: indigo everywhere, three bars at the
  top, and a box around everything. Ronak asked for a premium look.
- **Decision:** Deep navy is the main colour. Brass is used only for escrow and locked contracts, so
  the colour has a meaning. One font, Manrope, because it has both ₹ and ¥. All colours are tokens
  (`src/tailwind.css`, mirrored in `src/lib/theme.ts`); screens never use raw colours.
- **Navigation:** five tabs (Deals, Activity, Invites, Summary, Profile) at the bottom on phones and
  at the side from 900 px. The account menu holds the demo users and Log out.
- **Neutral admin choice:** "Pay the freelancer" and "Refund the client" look the same, so the
  design does not push the admin (golden rule 1).
- **Trade-off:** Manrope adds one package and four font files to load before the first screen.

## D32 — A person has one wallet balance per currency (2026-12-26)

- **Context:** a wallet balance was the sum of all of a person's postings, in any currency. Paise and
  yen were added together, and the "enough money?" check used that number.
- **Decision:** every balance is asked for in one currency. `account_balance` needs the currency and
  has no default, so nobody can forget it. The currency comes from the ledger transaction, so the
  tables do not change.
- **Not built:** changing money from one currency to another. A client tops up each currency alone.
