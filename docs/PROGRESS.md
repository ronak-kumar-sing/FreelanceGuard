# DealGuard — Progress

Read this file at the start of every session. Update it at the end of every task.

- **Design doc:** `docs/dealguard-prototype.md`
- **Rules for how we work:** `CLAUDE.md`
- **Started:** 2026-11-13
- **Mode:** Opus writes briefs, Antigravity (Gemini) writes code (decision D2)

## Where we are now

- **Current milestone:** M8 Evals — in progress (M8-02 done, not committed; Gate 2: 3 of 12 measured)
- **Next gate:** Gate 2
- **Last finished task:** briefs M5-01 to M5-04 (tool loop, change_requests, classifier, grounding; 275 tests + 2 live)

Status words: `not started` → `in progress` → `done`. A gate is `not passed` or `passed`.

## Phase 1 — Foundation

| Milestone | What we build | Status |
| --- | --- | --- |
| M0 Setup | uv, Python, Git repo, `.gitignore`, `.env.example`, Ruff, pytest, folder structure | done (other folders are made in the milestone that needs them) |
| M1 Python refresh | Typed models for Deal, Milestone, Clause | done (D4: dataclasses, int money, one currency per deal) |
| M2 FastAPI + Pydantic | Health endpoint, deals and milestones endpoints, tests | done (D5: in-memory storage, no users yet) |
| M3 PostgreSQL + SQLAlchemy + Alembic | Tables from the design doc, double-entry ledger, contract versions with hash + lock, hash-chained event log, milestone state machine | done (D6) |

**Gate 1 — passed (2026-11-23).** `tests/integration/test_gate1.py` runs a full Japan deal by HTTP: create, accept, lock, top up, fund, submit, approve, paid; ledger balances; event chain verifies. Also checked live on the dev server. A contract can be created, locked, funded and paid in the fake ledger,
all by API, with tests passing. No AI yet.

## Phase 2 — AI core

| Milestone | What we build | Status |
| --- | --- | --- |
| M4 First LLM calls | `LLMClient` (Gemini + Ollama adapters), Chat-to-Deal, Clarity Gate, token and cost tracking | done (D7: raw httpx, Interactions API, ai_runs, clarity_checks) |
| M5 Tools / function calling | Change Request Classifier | done (D8, D9: read-only bound tools, required scope, human decides) |
| M6 RAG | Parsing, chunking, embeddings, pgvector + full-text, RRF, citations: Dispute Evidence Pack + Breach Notice, then Rulebook Check | done 2026-11-24 (D10) |
| M7 Agent + guardrails | Submission Checker, Deal Assistant (LangGraph), MCP server, then AI Rescue Match | built 2026-11-26 (D11, D12, D13) |
| M8 Evals | Golden JSON sets in `backend/tests/evals/` for every AI feature; baseline scores | in progress (D14) |

**Gate 2 — not passed.** Every built AI feature has an eval score in `docs/EVALS.md`.

## Phase 3 — Product

| Milestone | What we build | Status |
| --- | --- | --- |
| M9 Frontend | Expo + NativeWind, also exported for the web (D1) | not started |
| M10 Auth and security | argon2 passwords, JWT in httpOnly cookies, email verification, per-user access check, rate limits, daily AI budget | not started |
| M11 Observability | Langfuse traces, `ai_runs` table, cost and latency per feature | not started |

**Gate 3 — not passed.** Two users finish a full deal in the browser.

## Phase 4 — Ship

| Milestone | What we build | Status |
| --- | --- | --- |
| M12 Docker | Docker + Docker Compose | not started |
| M13 GitHub Actions | Ruff, pytest and evals on every push; fail if eval scores drop; daily job for the 7-day timer and ghost protocol | not started |
| M14 Deploy | Render (API + static frontend) + Neon (Postgres); fake data only | not started |
| M15 Showcase | README with architecture diagram, eval numbers, cost per deal, demo video script, resume bullets | not started |

**Gate 4 — not defined yet.** The design doc says "4 gates" but `CLAUDE.md` lists only 3.
Open question for Jyoti.

## Open questions

- Questions 6–20 from the first session (2026-11-13) are still open. Answers go to `docs/decisions.md`.
- M10: login tokens. The design says JWT in httpOnly cookies, which suits the web but not the native Expo app.
- Antigravity workers cannot run shell commands in headless mode. A narrow allow-rule needs Jyoti's approval.
- Switch the test client from `httpx` to `httpx2` (Starlette warning)? New dependency, needs approval.
- From the M6 review: citations are checked to exist, not to support the sentence (M8 eval: citation faithfulness); qwen3:4b sometimes cuts a summary line at 400 chars; add `import pgvector.sqlalchemy` to `script.py.mako` before the next vector migration; embedding client does not check the vector count equals the text count. From M6-06: Japanese keyword search does nothing (`english` tsv config; JA hits come from vectors only); `file_sha256` is duplicated in parse_pdf.py and ingest.py; `parse_pdf.main` catches every Exception; the Docker image (M12) must include `docs/rulebook/parsed/` and `sources/`. From M6-07b: `_format_fee` has a dead `hasattr(money, "format")` branch; `binding_ja_text` searches any `-ja` document (wider than spec); JP-FEE and JP-DELIVERY-DATE rank Article 4 above Article 3; add MSMED s.15 once India Code works. From M6-07c: every live Rulebook call needed a retry (log only the validation error type to find out why, M8); the model over-cites (prompt v2: cite only refs that directly support the sentence); `<checks>` tags inside law text are not neutralised; `format_checks_and_law` has a dead dict branch; no test asserts `binding_ja` is filled; agy workers stop at the first denied shell call, so briefs must say 'file tools only'. From M7-02: qwen3:4b never fills `instructions_seen`; the social attack A5 matches no pattern (no warning); the model miscounts words (code should count them); a quote spanning part of a flagged line and the next line is not rejected. From M7-02d: an emptied note is not listed as `removed` in the report's `sources` (only files are); `summary.needs_review` exists only when flagged; A5-style attacks with no trigger words are unflagged (the model resisted 6 of 6 times). From M7-03: handover_pack `to_user_id` not checked at approval (M7-05); a stranger deciding a draft gets 'Only client can decide' wording (still 403). From M7-04: dates/numbers in AI reminder text are not checked by code (garbled date seen); approve/reject depend on the LLM client only to resume; titles fence has no random boundary; resume-failure test does not prove the savepoint; checkpoint pool never closed at shutdown (fixed in M7-04b). From M7-04d: for prompt v4 (M8), accept-and-collapse `{days} days` instead of rejecting it, catch "in in", report every validator error not just the first; the collapse also runs on title text. From M7-06: `ValueError` text (maybe a pydantic message with input) is sent to the MCP client; no test for a token without `drafts:write`. From M7-07: profile embed errors are caught broadly; the dispute trust test does not use the real dispute flow; seed logs are not shown on the command line. From M7-08: why-lines often fail the digit rule because the model writes "C1" (prompt v2: never write the id); why-lines copy the freelancer's headline; validator should require a needed skill; `profile_text` silently accepts dicts; `run_match` overwrites the role run id; make harder rescue eval cases in M8. From M7-09a: brief maps `funded` to "started" (may mean not started); display values set on row objects (tidy with a view dataclass); invites expire only on read; accept test does not assert the ledger sums to zero. From M8-02: Clarity Gate is too lenient on mixed goals (any opinion item should fail); Chat-to-Deal prompt should fix the empty `country` (first improvement, with before/after); eval failures should name the wrong fields; chat set is fairly easy (Japanese chats always name a city). From M7-09b2: no concurrent double-lock test yet (only sequential); the handover AI summary can state false statuses to the new freelancer and names the business (the deal title does too); all new due dates can fall on one day; recipient rule accepts a cancelled rescue deal; tests pinned to a 2030 timeline. From M7-09b1: `ghosted_at` is never cleared, so an EXTEND after ghosting still counts as abandoned until paid; `HELD_STATUSES` unused. From M7-05: AI summary can state a false status (needs an M8 fact eval); display names are still in the evidence sent to the model, and a name in the summary makes the request fail (422) instead of falling back.
- Waiting on Jyoti: the Freelance Act English PDF in `docs/rulebook/sources/`.
- From the M5 review: the Gemini tool loop is tested only with fake HTTP (no key yet); qwen3:4b never calls tools by itself (D9 makes the scope required); "new work" after lock is only recorded (contract amendments are a future task, D8); the classifier loads the locked version twice per call.
- From the M4 review (for M8 evals or later): qwen3:4b misses the currency, gets relative dates wrong, duplicates milestones, writes non-checkable done_when items, adds new work in suggestions, and turns "00" into ":00"; pasted chats split on any `Word:` line; `llm_provider=gemini` without a key gives 500, not 503; `clarity_checks.created_at` uses the DB clock while the 30-day window uses the app clock; one failed goal in a multi-goal check saves no clarity rows.
- From the M3-07 review (small, for later): `test_system_only_action_returns_409` should use a submitted milestone; `DealDetailOut.from_deal` / `BalancesOut.from_deal` run DB queries inside schemas (move to services); pytest does not cover the real `get_db` commit/rollback (only the live smoke test did); wallets are per user across deals (D6), so the balances view mixes deals for the same user.

## Log

| Date | Task | Result |
| --- | --- | --- |
| 2026-11-13 | Read `CLAUDE.md` and the design doc. Created this file. Proposed the M0 plan. | Done |
| 2026-11-23 | Moved to the T3 folder (now `~/Desktop/DealGuard`). Decisions D1–D3. Tested the Antigravity chain. | Done |
| 2026-11-23 | Brief M0-01 run by Gemini, reviewed by Opus. Ruff and pytest pass (1 test). | Done, commit 4c15af4 |
| 2026-11-23 | Briefs M1-01, M1-02, M1-03 run by Gemini, reviewed by Opus. 30 tests pass. | Done, commit b2aa8f9 |
| 2026-11-23 | Briefs M2-01, M2-02, M2-03 run by Gemini, reviewed by Opus. 50 tests pass; server smoke test OK. | Done, commit 09bcb13 |
| 2026-11-23 | Postgres 18.7 + pgvector via Homebrew. Briefs M3-01 to M3-04: pure logic, then 7 tables and the first migration. 107 tests; `alembic check` clean. | Done, commit 810425c |
| 2026-11-23 | Briefs M3-05 to M3-07: event log + ledger services (race-tested), contract lock + milestone actions (race-tested), API on Postgres with `X-User-Id`. **Gate 1 passed.** 140 tests. | Done, commit e7b5567 |
| 2026-11-23 | M4: D7, API facts checked; briefs M4-01 to M4-05 (raw-httpx LLMClient for Ollama + Gemini Interactions, ai_runs + cost, Chat-to-Deal, Clarity Gate, AI endpoints, gate on `POST /deals`). 216 tests + live Ollama test. Injection lines ignored in live runs. | Done, commit e86343a |
| 2026-11-23 | M5: tool-calling facts checked; D8, D9; briefs M5-01 to M5-04 (tool loop for Ollama + Gemini, change_requests with other-side decisions, classifier with bound read-only tools, required scope + exact scope_items). 275 tests + 2 live. Injection ignored in live runs. | Done, commit 60a4e5b |
| 2026-11-24 | M6 so far: D10; M6-01 evidence builder, M6-02 Evidence Pack, M6-03 Breach Notice, M6-03b date grounding fixes, M6-04 pgvector + embeddings (qwen3-embedding:0.6b, 1024 dims), M6-05 hybrid search. | Committed c494f2a |
| 2026-11-24 | M6-06: Freelance Act PDF (sha256 7528…cb4) parsed with Docling (`ingest` group only) to Markdown; bilingual article parser; 27 sections → 36 EN + 31 JA chunks; keyword search now any-word. Real law, 10 questions: hybrid recall@5 1.0, MRR 0.85 (vector 1.0/0.845, keyword 0.6/0.525). 393 tests. | Not committed |
| 2026-11-24 | M6-07a/b: Indian Contract Act PDF (India Code, sha256 d756…c59d), our India checklist IN-1..IN-5 (ss.29, 10, 55, 62, 73/74; MSMED s.15 left out: India Code 504, not verified); `run_rule_checks` (6 JP + 5 IN checks, code decides); per-check retrieval: right citation in top 3 for 11/11 checks. 405 tests. | Not committed |
| 2026-11-24 | M6-07c: `POST /deals/{id}/rulebook-check`, stored `rulebook_check` report (migration af01368897b6, hand-written CHECK change), AI explanations with per-check `[L<n>]` refs validated in code, report saved even when the AI is down, binding Japanese text next to JP citations. Live (qwen3:4b): statuses always from code; every check cites ≥1 right ref; 20/50 cited refs off-target (model cites all 3); every call needed 2 attempts. 436 tests. | Not committed |
| 2026-11-25 | M7 plan approved (10 slices). D11 (pypdfium2 in the app, Docling offline) and D12 (text + PDF only, links never fetched). Sophos HTTPS interception blocked PyPI on one network; switched networks. M7-01: `submissions` + `submission_files` (migration 31129b337bf2), PDF detected by `%PDF-` bytes, text read with pypdfium2, limits (5 files, 5 MB, 100 pages), submit and stored work in one transaction, multipart API. 457 tests. | Not committed |
| 2026-11-25 | Threat model (`docs/security/threat-model.md`, OWASP LLM 2025). M7-02 Submission Checker: random boundary id per call, tag neutralising, injection scan (EN + JA), no tools, every `met` needs a real quote not from a flagged line, advice only (migration 7a6b5b59fcc4). Live (qwen3:4b): **0 of 5 attacks followed**, C1 and C2 3/3. Gap: A1 (injection in the note) makes the model mislabel quotes, both attempts fail, no report and no warning stored (502). Intermittent TLS interception blocked agy twice; fixed by switching networks. 482 tests. | Not committed |
| 2026-11-25 | M7-02b: fallback report always saved (with the code injection warning), code corrects mislabelled sources, word counts from code, prompt v2. Live: A1 3/3 and A3 2/3 followed (note placed last). M7-02c: flagged lines removed before the prompt, `needs_review` + banner when flagged, prompt v3. Live, 21 runs: C1/C2 18/18 items right; attacks followed 3/15 (all A1), **all 3 marked needs_review with banner**; A2–A5 0/12. 499 tests. | Not committed |
| 2026-11-25 | M7-02d: a source that is empty after redaction is dropped from the prompt (code says so in `<facts>`); no AI call if nothing readable is left. Live, 21 runs: **0 of 15 attacks followed**, 0 met-without-review, C1/C2 18/18. 506 tests. | Not committed |
| 2026-11-25 | M7-03: `agent_drafts` (migration e75cef5941a9): agent/MCP can only create drafts (no HTTP create); only `for_user_id` approves or rejects (not even admins); content re-validated at approval; optional human edit; approving a change request goes through `create_change_request`; deal row locked before draft row. Supervisor added 3 hardening checks by hand (no fake `edited` flag, milestone must belong to the deal, reminder recipient re-checked). 540 tests. | Not committed |
| 2026-11-26 | M7-04 Deal Assistant (D13): LangGraph workflow gather_findings (code) → decide (code) → write_drafts (AI wording only) → save_drafts → interrupt() → finish; `assistant_runs` (migration 4d2cfc6fed6a); PostgresSaver checkpoints (Alembic ignores `checkpoint*`); runtime context keeps session out of checkpoints. Live: 2 reminders drafted, paused, resumed in a **new process** → done. One reminder had a garbled date ("2026-1:"). 566 tests. | Not committed |
| 2026-11-26 | M7-04b: code fact-checks every date and number in a reminder (allowed set per proposal), prompt v2, random-boundary titles fence + injection scan, approve/reject no longer need the LLM, stronger savepoint test, pool closed at shutdown. Live, 3 runs: **0 wrong facts saved**, but qwen3:4b failed 2 of 3 runs (kept writing `2026-1:`), so no drafts in those runs. 578 tests. | Not committed |
| 2026-11-26 | M7-04c: AI writes `{placeholders}`, code fills facts in one pass; no digits allowed in model text; titles removed from the prompt (filled by code, flagged → "this milestone"); template reminders if the AI fails; `outcome.text_source`; prompt v3. Live, 3 runs: 2 drafts every run, **0 wrong facts**, resume in a new process → done. Grammar bug: "3 days days late". Supervisor edited `test_assistant_api.py` (outside the brief) to placeholder fixtures; no assertion weakened. 589 tests. | Not committed |
| 2026-11-26 | M7-04d: validator rejects `{days} days`, render collapses "3 days days", "due today" wording, cleanups. Live: 0 day-days, 0 bad facts, resume → done, but qwen3:4b repeated the mistake on retry, so **templates were used** (my design error: rejecting is stricter than the safety net). 594 tests. | Not committed |
| 2026-11-26 | M7-05 Handover Pack: code builds agreed / delivered / left / files; clause 7 by code (paid files listed, unpaid only a count); titles, items, filenames redacted; links trimmed; `assert_no_private_details` (emails, phones, display names) before storing, with fixed error texts (supervisor caught a leak in the error message); cited AI summary with fallback; draft for the client (migration 2858c6cbdd63). Live: privacy scan found nothing; summary line 3 false ("M3 delivered"). 613 tests. | Not committed |
| 2026-11-26 | M7-05b: names replaced by role labels in the evidence before the AI and in code sections; two-step privacy check (summary falls back). Supervisor hit the weekly Opus limit mid-slice; Opus (main session) reviewed, fixed one long line + formatting, ran the live test. Live: full names hidden, but **first name "Ravi" leaked** (title "Logo for Ravi" kept, and the AI repeated it), because only full display names are mapped and checked. 618 tests. | Fixed in M7-05c |
| 2026-11-26 | M7-05c: every name part (3+ chars) is replaced and checked; a part shared by two people becomes "a person in this deal"; name parts that equal our own label words (client, freelancer, admin…) are skipped. Live: **no name word** in the prompt or the stored pack; "Logo for Ravi" → "Logo for the previous freelancer". 626 tests. | Not committed |
| 2026-11-26 | M7-06 MCP server (mcp 2.3.0; `FastMCP` is now `MCPServer`): personal tokens `dgp_…` (only SHA-256 stored, 30 days, max 5, revoke; migration 4797f12a55e4); `DealGuardTokenVerifier` with resource check; 6 tools (4 read, 2 draft-only), user only from the verified token, scopes, same "Deal not found" for missing and not-member, `_untrusted` field names; off by default. Live HTTP: 6/6 steps pass (wrong and revoked tokens refused, token never in logs); rulebook tool on the dev DB finds Article 4. 663 tests. | Not committed |
| 2026-11-26 | M7-07 rescue profiles: `freelancer_profiles` (migration a189a3864889) with a fixed 40-skill list, opt-in `open_to_rescue` (default off), **no personal-trait columns (guarded by a test)**, embedding with a safe fallback; `trust_facts` from code (completed, on-time %, deals abandoned; "new" never a number); `/me/profile`; 50 fake profiles seeded in the dev DB (50 searchable, 40 open). Sample search "React Native developer for an Expo app" → 3 React Native/Expo profiles. 687 tests. | Not committed |
| 2026-11-26 | M7-08 Rescue Match: `rescue_requests` (migration 762f3ebffe58); code decides when rescue is allowed (client, ghosted/abandoned, **no open dispute**, one at a time), budget, work left (pseudonymised), deadline; AI picks 1–5 skills constrained by a JSON-schema enum; hard filters + written ranking (0.55 similarity + 0.30 overlap + 0.15 trust, new = 0.5); AI why-lines with no names/rates, code fallback. Eval 30 cases: ranked hit@3 1.0 / MRR 1.0, vector-only 1.0 / 0.983 — **too easy** (filters leave 1–2 profiles in 16 cases). Worker deleted 4 tests; supervisor restored them. 736 tests. | Not committed |
| 2026-11-26 | M7-09a rescue invites: `rescue_invites` (migration 4b630fe8d5d4); client clicks to invite 1–3 (all or nothing, re-checks opt-in); private brief built by code (no title, names, emails, ids, file names; injection lines removed; privacy check before saving); freelancer accepts or declines; names revealed only after accept; no money moves. Leak eval on 5 briefs: **0** names, emails, title words, file names, injection phrases. 758 tests. | Not committed |
| 2026-11-26 | M7-09b design approved (rule 1: only ghosted milestones with no submission move; a cancelled new deal sends the rescue back to matched). M7-09b1: `transferred` status, SYSTEM-only `TRANSFER_OUT` / `FUND_BY_TRANSFER`, ledger `TRANSFER` (escrow → escrow, sums to zero), `ghosted_at` (trust facts keep abandonment after a transfer), movable-only budget and brief; migration 60eb8a169c9d refuses to downgrade when money rows use the new values (proved). No money moves yet. 773 tests. | Not committed |
| 2026-11-26 | M7-09b2 rescue confirm: client confirms an accepted invite → new deal (no money moves); at the new deal's lock, one `TRANSFER` per movable milestone inside the lock transaction, after every check (locked fresh rows, deals by id then milestones by id); a failed check rolls back the lock; old milestones `transferred`, new `funded`, old deal closed, rescue closed; cancelled new deal → rescue back to matched; Handover Pack shared only after the client's approval, never `files_withheld`. Live end to end: wallets + escrows 10,000,000 before and after, every transaction sums to 0, client not charged twice, second accept 409, old freelancer still `deals_abandoned` 1. 792 tests. | Not committed |
| 2026-11-26 | M8 plan approved (12 features, Gemini judge on fake data, D14). M8-01: `EvalResult` records in `backend/tests/evals/results/`, `docs/EVALS.md` built by `tests/evals/build_report.py` (never typed by hand), `eval` marker (normal pytest runs no evals), rescue eval ported. Gate 2: 1 of 12 measured. 800 tests. | Not committed |
| 2026-11-26 | M8-02: Chat-to-Deal eval, 30 fake chats (12 Android, 6 iOS, 8 Hinglish, 4 incomplete; answers checked by script): **field_accuracy 0.714** (price 0.92, date 0.98, currency 0.97, Hinglish 0.69), **0 contact leaks**. Main weakness: qwen3:4b leaves `country` empty and writes it into `missing_info`. Clarity Gate: 50 goals (6 labelled by Jyoti, 44 suggested by Claude and approved by Jyoti; 25 clear / 25 vague): **agreement 0.80**, kappa 0.60, vague recall 0.68, vague precision 0.89. The gate passed **all 7 mixed goals** (checkable items plus one opinion item) and blocked 2 goals Jyoti called clear. Rescue eval now saves before asserting. 803 tests. | Not committed |
