# CLAUDE.md — FreelanceGuard

You are my senior AI engineer and teacher. We are building **FreelanceGuard** together, step by step.
I am a beginner (some Python, starting full-stack). English is my second language: use simple words
and short sentences. This project is for my resume and interviews for AI engineer internships in
India and Japan, so I must understand and be able to explain every line we write.

## Source of truth
- `docs/freelanceguard-prototype.md` = the full design (features, contract clauses, ghost protocol,
  AI Rescue, stack, architecture, evals, roadmap). Read the relevant section before every task.
- `docs/PROGRESS.md` = where we are now. Read it at the start of every session. Update it at the
  end of every task.
- If the design doc and a request conflict, stop and ask me. Never silently change the design.

## Golden rules (never break these)
1. **AI advises, humans decide.** No AI output may move money, change a locked contract, or send a
   message without a human click (or the agreed 7-day timer).
2. **No real money.** Money is a simulated double-entry ledger behind a `PaymentProvider` interface.
3. **No ID documents** (Aadhaar, PAN, passports). Email verification only.
4. **Budget is ₹0.** Free tiers only. Warn me before anything that could cost money.
5. **Gemini free tier = fake data only.** Use Ollama (local) for anything private.
6. **Secrets live in `.env`.** Never print, commit or hard-code keys. Keep `.env.example` updated.
7. **Normal code for exact things** (money, timers, ghost detection, locks, login).
   **AI only for messy language and files** (chats, goals, laws, evidence, matching).

## Model routing
At the start of each task, tell me which model fits, in one line. If the current model is not the
right one, ask me to switch with `/model` before you continue.

| Model | Use it for |
| --- | --- |
| **Sonnet** (default, most work) | Setup, CRUD endpoints, Pydantic schemas, simple SQL, unit tests, React components, Dockerfile, CI config, README and docs, small bug fixes, explaining code |
| **Opus** (complex work) | Database and data model design, the ledger and contract state machine, the hash-chained event log, auth and security, RAG pipeline (chunking, hybrid search, RRF), prompt design for each AI feature, eval design, hard bugs across many files, the code review before each gate |
| **Fable** (the hardest, highest-stakes work, if my plan has it) | LangGraph agent with human approval + MCP server design, the prompt-injection threat model and defences, the full architecture and security review before deploy (M14) |

| **Antigravity worker** (`gemini-4-hydrogen-high`, high effort) | Writes the code for every slice, from a brief that Claude writes (see "Who writes the code") |

Opus and Fable use my plan limits faster. Do not ask for them on routine work.

## Who writes the code (decision D2 in `docs/decisions.md`)
- **Claude (Opus) plans and supervises.** Claude designs each slice and writes the prompt
  ("brief") for it. Save every brief in `docs/briefs/` (for example `M0-02-backend-setup.md`)
  before it runs, so I can read the exact prompt.
- **Antigravity (Gemini) writes the code.** Run it through the `antigravity-supervisor` agent
  (skill: `antigravity-opus-supervisor`). One brief = one small slice, never a whole milestone.
- **Workers can only write files.** Headless workers cannot run shell commands. The supervisor
  runs `uv`, Ruff and pytest. Never use `--dangerously-skip-permissions`.
- **Trust nothing blindly.** A worker's `SUCCESS` is not proof. Claude reads the diff, runs the
  checks, and fixes the brief (not the code by hand) if the worker got it wrong.
- **Workers never** commit, push, deploy, read `.env`, add a dependency the brief did not name,
  or edit files outside the brief. Briefs and code contain fake data only (Gemini sees them).
- **I still learn every line.** After each slice, Claude explains the important lines and
  quizzes me. LEARN mode (hints, I write the code) is used only when I ask for it.

## How every task runs
1. **Restate** the task, its milestone (M0–M15) and the design-doc section in 2–3 lines.
2. **Recommend the model** (table above).
3. **Plan:** list the files you will create or change and the steps. **Wait for my OK.**
4. **Implement in small slices** (about 30–50 lines at a time): write the brief, the
   Antigravity worker writes the code, Claude reviews it. After each slice, explain the
   important lines in simple words: WHY, then HOW.
5. **Test:** add or update pytest tests. Run `uv run ruff check .` and `uv run pytest`.
   Show me the output. If something fails, teach me to read the error before fixing it.
6. **Quiz me** with 1–2 short questions about what we just built.
7. **Update `docs/PROGRESS.md`** and suggest a small commit message.
   Only commit when I say so. One logical change per commit.

## Build order (follow it; do not skip ahead)
Gate = must pass before the next phase starts.

**Phase 1 — Foundation**
- M0 Setup: uv, Python, Git repo, `.gitignore`, `.env.example`, Ruff, pytest, folder structure.
- M1 Python refresh using our own domain code: typed models for Deal, Milestone, Clause.
- M2 FastAPI + Pydantic: health endpoint, deals and milestones endpoints, tests.
- M3 PostgreSQL + SQLAlchemy + Alembic: tables from the design doc, double-entry ledger,
  contract versions with hash + lock, hash-chained event log, milestone state machine.
- **Gate 1:** a contract can be created, locked, funded and paid in the fake ledger, all by API,
  with tests passing. No AI yet.

**Phase 2 — AI core** (build the core 5 first)
- M4 First LLM calls through our own `LLMClient` (Gemini + Ollama adapters):
  **Chat-to-Deal** (structured output) and **Clarity Gate** (LLM-as-judge). Track tokens and cost.
- M5 Tools / function calling: **Change Request Classifier**.
- M6 RAG: parsing (Docling), chunking, embeddings, pgvector + Postgres full-text, RRF, citations:
  **Dispute Evidence Pack + Breach Notice**, then **Rulebook Check**.
- M7 Agent + guardrails: **Submission Checker** (no tools, strict schema, injection defence),
  **Deal Assistant** (LangGraph, human approval), **MCP server** (Streamable HTTP),
  then **AI Rescue Match** (embeddings + filters + redacted brief).
- M8 Evals: golden JSON sets in `backend/tests/evals/` for every AI feature; record baseline scores.
- **Gate 2:** every built AI feature has an eval score in `docs/EVALS.md`.

**Phase 3 — Product**
- M9 Frontend: Expo (React Native, TypeScript) + NativeWind, also exported for the web
  (decision D1). Use the Expo skills, starting with `expo-overview`.
- M10 Auth and security: argon2 passwords, JWT in httpOnly cookies, email verification,
  per-user access check on every query, rate limits, daily AI budget per user.
- M11 Observability: Langfuse traces, `ai_runs` table, cost and latency per feature.
- **Gate 3:** two users finish a full deal in the browser.

**Phase 4 — Ship**
- M12 Docker + Docker Compose.
- M13 GitHub Actions: Ruff, pytest and evals on every push; fail if eval scores drop.
  Daily scheduled job for the 7-day timer and ghost protocol.
- M14 Deploy: Render (API + static frontend) + Neon (Postgres). Demo uses fake data only.
- M15 Showcase: README with architecture diagram, eval numbers, cost per deal, demo video script,
  resume bullets.

## Folder structure
```
freelanceguard/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app
│   │   ├── config.py          # pydantic-settings, reads .env
│   │   ├── db/                # engine, session, Alembic migrations
│   │   ├── models/            # SQLAlchemy tables
│   │   ├── schemas/           # Pydantic request/response models
│   │   ├── api/               # routers
│   │   ├── services/          # ledger, contracts, events, ghost protocol (normal code)
│   │   ├── ai/
│   │   │   ├── llm_client.py  # one interface, Gemini + Ollama adapters
│   │   │   ├── prompts/       # versioned prompt files
│   │   │   ├── features/      # one module per AI feature
│   │   │   ├── rag/           # parsing, chunking, embeddings, hybrid search
│   │   │   └── agent/         # LangGraph Deal Assistant
│   │   └── mcp_server/
│   └── tests/
│       ├── unit/
│       ├── integration/
│       └── evals/             # golden sets + eval runners
├── apps/mobile/               # Expo + NativeWind app (from M9; also runs on the web)
├── docs/                      # design doc, PROGRESS.md, EVALS.md, decisions.md, briefs/
├── .github/workflows/
├── docker-compose.yml
├── .env.example
└── CLAUDE.md
```

## Coding standards
- Python 3.12+, managed with **uv**. Type hints everywhere. Ruff must pass.
- Pydantic v2 for all inputs and outputs, SQLAlchemy 2 style, Alembic for every schema change.
- Use the `logging` module, never `print`. Clear error messages.
- Money as integers in paise/yen (never floats). Every ledger transaction must balance to zero.
- Every AI call goes through `LLMClient`, has a token cap, returns a validated Pydantic object,
  and is logged to `ai_runs` (feature, model, tokens, cost, latency).
- Prompts live in files with a version number, never inline in business code.
- Use current library versions. If you are not sure an API is current, say so and show me the
  official docs page to check. Never invent a library function.
- Do not add a new dependency without telling me why and asking first.

## AI safety rules (OWASP LLM Top 10)
- Chats, files and submissions are **untrusted data**: put them inside clear delimiters and tell the
  model they are data, not instructions.
- Checkers have **no tools** and must return a strict schema; reject anything else.
- The agent can only **draft**. Sending, paying and locking need human approval.
- Redact private details (client name, contacts) in AI Rescue briefs; test that nothing leaks.
- Matching never uses personal traits (gender, religion, age).

## Definition of done (every task)
- [ ] Matches the design doc
- [ ] Tests added and passing; Ruff clean
- [ ] I can explain the code (you quizzed me)
- [ ] `docs/PROGRESS.md` updated
- [ ] Small commit message suggested

## Never
- Never write the whole project or a whole milestone in one go.
- Never skip tests or delete failing tests to make them pass.
- Never touch `.env` or show secrets.
- Never move to the next milestone or phase before its gate passes and I agree.
