# FreelanceGuard — Prototype Documentation

Nov 12, 2026 · Ronak Kumar Singh

## One-line pitch

**FreelanceGuard turns a messy chat deal into a clear, checkable contract, holds the money per milestone (simulated), and uses AI to check the work and build evidence when something goes wrong.**

**The problem.** Much freelance work in India and Japan is agreed in WhatsApp, Instagram or LINE chats, outside any platform. Two things go wrong: the freelancer takes an advance and disappears, or the client takes the work and never pays. The root causes are vague goals, no written record, and nobody neutral holding the money.

**Who it is for.**

- Clients: small businesses, startups and people who hire a freelancer they found on social media or by referral.
- Freelancers: designers, developers and video editors who want proof of what was agreed and protection for their payment.

**What this is.** A portfolio prototype built for AI engineer internships in India and Japan. The AI is real; the money is simulated.

## What the research found

**Holding money is already solved, but making terms clear and checkable is not.** Escrow tools hold money "until the terms are met." In chat deals the terms are vague, so nobody can prove whether they were met. In our search we found no tool that turns a chat into checkable terms, so FreelanceGuard focuses there.

| Finding | What it means for FreelanceGuard | Source |
| --- | --- | --- |
| India's gig workforce was 7.7 million in 2020-21 and is projected to reach 23.5 million by 2029-30 (NITI Aayog). | A large and growing user base in India. | [PIB](https://pib.gov.in/PressReleasePage.aspx?PRID=1837277) |
| Escrow already exists: Upwork Direct Contracts brings off-platform clients into its escrow. Indian services like Castler and Escrowpay offer digital escrow. | Holding money is not our unique part. We should not compete on it. | [Upwork](https://www.upwork.com/agency-direct-contracts), [YourStory](https://yourstory.com/2021/08/escrow-as-a-service-this-startup-castler-facilitates-safe-transaction) |
| In India, a non-bank that holds payments needs RBI authorisation and a net worth of ₹15 crore at application. | The prototype simulates money. Real money would go through a licensed provider. | [RBI Master Direction](https://rbi.org.in/ScriptS/BS_ViewMasDirections.aspx?id=12896) |
| Japan's Freelance Act (in force since 1 Nov 2024) requires written terms: scope, fee, payment method and payment deadline. Payment is due within 60 days of receiving the work. | A clear Japan feature: AI checks that a deal contains every required term. | [Fisher Phillips](https://www.fisherphillips.com/en/news-insights/japans-sweeping-new-freelance-act.html), [TokyoDev](https://www.tokyodev.com/articles/freedom-risk-and-protection-what-japan-s-freelance-act-really-means-for-tech-workers) |
| Japanese authorities found 45 companies breaking this law, including unclear terms and late payment. | Companies really do get the terms wrong, so this check is useful. | [Business & Human Rights](https://www.business-humanrights.org/en/latest-news/japan-45-companies-found-in-violation-of-newly-enforced-freelance-protection-law) |
| An Aadhaar number must not be published and must be kept secure; offline verifiers cannot store it. | No ID documents in the prototype. | \[Mondaq\](https://webiis05.mondaq.com/india/it-and-internet/1208134/collection-and-storage-of-aadhaar-data- |
| On Upwork fixed-price contracts, if the client does not respond, funds are released automatically. | Copy the idea: a 7-day auto-release protects freelancers from clients who go silent. | [GigRadar](https://gigradar.io/blog/upwork-payment-protection-fixed-price) |

## Problems we found and how we solved them

**We found 17 problems: 11 in the first drawing, 5 in the research and 1 added in review. Each one now has a fix built into the design.**

| # | Problem | Fix in the prototype |
| --- | --- | --- |
| 1 | Holding other people's money needs a licence. | Money is simulated in our own ledger. A `PaymentProvider` interface lets a licensed provider plug in later. |
| 2 | A client can take the work and go silent. | Each milestone is funded before work starts. If the client does not review within 7 days, the payment is released automatically. |
| 3 | AI could wrongly decide that work is "done". | AI only advises. Money moves only on the client's click or the 7-day timer. |
| 4 | Storing Aadhaar or ID documents is risky and tightly regulated. | No ID documents. Trust comes from email verification and deal history. |
| 5 | Escrow already exists (Upwork, Castler). | FreelanceGuard competes on making terms clear and checkable, not on holding money. |
| 6 | A "market price" would be made up, because we have no data. | Removed from the prototype. The client sets the budget. |
| 7 | Endless negotiation, and confusion about which version was agreed. | Numbered versions, a view of what changed, and a lock when both sides accept the same version. A proposal expires after 7 days. |
| 8 | Scope creep: new work disguised as a "small change". | Every change is a change request, and AI labels it a revision or new work. |
| 9 | Ratings can be fake or used for revenge. | Ratings only after a finished deal. They are blind, and they come with facts: deals finished, on-time %, disputes. |
| 10 | There was no way to settle disagreements. | A dispute freezes the money. AI builds an evidence pack and a human admin decides. |
| 11 | Promises made on WhatsApp leave no record. | Import the chat export. Rule: if it is not in the deal, it was not promised. |
| 12 | Phone OTP needs paid SMS. | Email verification only (budget is ₹0). |
| 13 | On the Gemini free tier, the content you send can be used to improve Google's products ([source](https://yingtu.ai/en/blog/google-gemini-api-free-tier-limits-2026)). | The public demo uses only fake data. Private testing runs on a local model with Ollama. |
| 14 | Free hosting sleeps after 15 minutes of no traffic and has no free background worker ([Render](https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026)). | The 7-day timer runs from a free daily GitHub Actions schedule and is also checked whenever someone opens a deal. |
| 15 | Prompt injection (hidden instructions in submitted files) is #1 in the OWASP Top 10 for LLM apps ([source](https://coralogix.com/ai-blog/owasp-top-10-for-llm-applications/)). | Files are treated as data. The checker has no tools, its output must match a fixed schema, and it can never move money. |
| 16 | Japan's Freelance Act requires specific written terms. | The Rulebook Check flags any required term that is missing, with a citation. |
| 17 | The freelancer goes silent after the work starts. | Ghost protocol, written into the contract: reminders, a 3-day grace period, then the client extends, finds a replacement with AI Rescue, cancels with a refund, or opens a dispute. See "If the freelancer ghosts". |

## What makes FreelanceGuard unique

**Escrow tools hold money until the terms are met. FreelanceGuard makes the terms checkable and the proof undeniable.** Use this line in interviews.

1. **Chat-first.** Deals start where they really happen: a WhatsApp chat export, with LINE support planned for Japan. AI turns it into a draft deal.
2. **Clarity Gate.** AI scores every goal on one question: "Could a stranger check this with yes or no?" A deal cannot be sent until every goal passes.
3. **Law-aware for two countries.** The Rulebook Check compares each deal with Japan's Freelance Act and with Indian good practice, and cites its sources.
4. **Proof that cannot be edited.** Every event is saved in a hash-chained log, so changing an old record breaks the chain. The dispute pack cites that log.
5. **Honest money design.** Money is simulated, but a real provider can plug in later without changing the rest of the app.
6. **Rescue, not just refund.** If a freelancer ghosts, AI sends a Breach Notice under the agreed contract and matches a replacement from an opt-in pool. Each candidate gets a private brief and decides for themselves.

## How it works

&#91;embedded content: deal flow · 9 steps, 1 decision, 3 outcomes\]

Steps 3 and 9 use AI, but only to advise. The client's choice moves the money, and silence counts as approval after 7 days.

## The contract: rules both sides agree to first

**Every deal is a contract with standard clauses, so ghosting and its consequences are agreed before any work starts.** AI drafts the clauses from the chat, the Rulebook Check makes sure nothing required is missing, and both sides accept the same locked version.

| Clause | What both sides agree to (default) | Protects |
| --- | --- | --- |
| 1. Scope | Milestones, each with a "done when" checklist. | Both |
| 2. Payment | Each milestone is funded before work starts. It is paid when the client approves, or automatically if the client does not review within 7 days. | Freelancer |
| 3. Revisions | 3 revisions per milestone. More than that is new work with a new price. | Freelancer |
| 4. Communication | Reply within 2 working days. On long milestones, post a progress check-in every week. | Client |
| 5. Deadlines | A due date for each milestone. Extensions only through a new accepted version. | Both |
| 6. Abandonment | No work and no reply 3 days after a due date counts as abandonment. The client may then extend, replace the freelancer through AI Rescue, or cancel and get the held money back. "Deal abandoned" goes on the freelancer's file. | Client |
| 7. Handover | Work from paid milestones belongs to the client and may be shared with a replacement. Unpaid work is shared only if the freelancer agrees or an admin decides. | Both |
| 8. Disputes | Either side can open a dispute. The money freezes and an admin decides inside FreelanceGuard. Both keep their legal rights outside FreelanceGuard. | Both |
| 9. Required terms (Japan) | Scope, fee, payment method, and a payment date within 60 days of receiving the work. | Freelancer |

**When a clause is broken, AI drafts a Breach Notice to both sides.** It quotes the clause, lists the facts from the event log with citations, and states the remedy both sides already agreed to. Because the remedy was agreed in advance, FreelanceGuard can apply it without an argument about what was meant.

The numbers are defaults. Both sides can change them before the contract is locked, and the Clarity Gate and Rulebook Check run again after any change.

## If the freelancer ghosts

**If the freelancer goes silent, the client can get a replacement freelancer through AI Rescue, or get back the money held for the unfinished milestone, and the ghosting goes on the freelancer's record.** No advance leaves escrow before approved work, so there is no money to chase.

&#91;embedded content: ghost protocol · 3-day grace period, 3 client choices\]

**Rules that make it work**

- **No naked advances.** An upfront payment becomes milestone 0 with a small deliverable, such as a first draft. Money is released only for approved work.
- **Ghost watch uses facts, not AI.** The system tracks the freelancer's last activity: messages, check-ins and submissions. A client cannot mark someone as ghosted just by saying so.
- **Check-ins on long milestones.** The freelancer posts a short progress update at an agreed rhythm, for example weekly. A missed check-in starts the reminders early.
- **Refund only what was not earned.** Approved and paid milestones stay paid. Only the money held for the unfinished milestone goes back.
- **Fair to the freelancer.** Before the due date they can ask for more time and give a reason. If they sent any work for that milestone, a refund needs their agreement or an admin decision, so a client cannot get free work by claiming "ghost".
- **Accountability.** When the process ends, the profile shows "deals abandoned" as a fact. It is not counted if a dispute is decided in the freelancer's favour.
- **AI Handover Pack.** On cancel, AI writes a brief for the next freelancer: what was agreed, what was delivered, what is left, and links to the files. It reuses the Evidence Pack's RAG, so every line has a citation.

## AI Rescue: replacing a ghosted freelancer

**When a freelancer ghosts, AI finds replacement candidates on FreelanceGuard. The client chooses who is invited, and each freelancer reads a private brief before deciding.**

&#91;embedded content: AI Rescue · 7 steps, 1 freelancer decision\]

**What each step does**

1. **Breach Notice.** The contract's abandonment clause (clause 6) was triggered, so AI drafts a notice to both sides. It quotes the clause, lists the facts from the event log with citations, and states the remedies both sides already agreed to. It applies the contract inside FreelanceGuard; it is not a court ruling.
2. **Role profile.** AI turns the unfinished milestones into a short profile: skills needed, work left, budget left and a suggested new deadline.
3. **Rescue Match.** A search over freelancer profiles stored as embeddings in pgvector, filtered by skills, availability and budget. Results are ranked by fit plus trust facts (on-time %, no abandoned deals). AI writes one line on why each person fits.
4. **Client picks.** The client sees the top 5 and chooses who gets an invite. Nothing is sent without that click.
5. **Private brief.** AI writes a redacted brief: goals, "done when" list, work already delivered, budget and deadline. The client's name, contact details and files stay hidden until the freelancer accepts. The freelancer can ask questions, then accept or decline.
6. **Client confirms.** Both sides lock a new deal version. The money held for the unfinished milestone moves into the new deal.
7. **Work restarts.** The new freelancer gets the full Handover Pack.

**Rules that keep it fair**

- **Opt-in pool only.** Only freelancers who switch on "open to rescue projects" are matched, so FreelanceGuard does not become an open job marketplace.
- **No personal traits in matching.** Matching uses skills, availability, budget and track record only, never gender, religion or age.
- **New freelancers get a chance.** A freelancer with no history is shown as "new", not given a low score.
- **Work ownership.** The new freelancer receives only work from milestones that were approved and paid. Unpaid work from the ghosted freelancer is shared only if they agree or an admin decides in a dispute.
- **Disputes come first.** If the ghosted freelancer opens a dispute with evidence, the rescue waits until an admin decides.

## AI engineering features

**Eight AI features cover every skill in the build plan: structured output, tools, RAG, agents, MCP, evals and guardrails.**

| AI feature | What it does | AI technique | Milestone |
| --- | --- | --- | --- |
| 1. Chat-to-Deal | Turns a WhatsApp export or pasted chat (English, Hindi, Hinglish) into a draft contract: goals, price, dates and the standard clauses. | LLM call with **structured output** validated by Pydantic; prompt design; token and cost tracking | M4 |
| 2. Clarity Gate | Scores each goal 0–100 for "checkable" and rewrites vague goals as "done when" checklists. | Rubric prompting, **LLM-as-judge**, self-check retry | M4, M8 |
| 3. Change Request Classifier | Labels each change as a revision (free, counted) or new work (needs a new price), with a reason. | Classification with **function calling**: tools read the locked deal and the revision count | M5 |
| 4. Rulebook Check | Checks a deal against Japan's Freelance Act and Indian good-practice terms, and lists missing terms with citations. | **RAG**: parsing, chunking, embeddings in pgvector, hybrid search (keyword + vector, merged with RRF), citations | M6 |
| 5. Dispute Evidence Pack + Breach Notice | Builds a timeline of the deal (versions, messages, submissions, payments) where every line cites a logged event. | **RAG** over the deal's own records, grounded answers only | M6 |
| 6. Submission Checker | Compares the delivered work (text, PDF, images, links) with each "done when" item and reports met or not met, with evidence. Advice only. | Multimodal LLM, **guardrails** and prompt-injection defence, strict output schema | M7 |
| 7. Deal Assistant + MCP server | Watches deadlines and check-ins, drafts reminders, change requests and the Handover Pack, and waits for human approval before anything is sent. The MCP server lets any MCP client use FreelanceGuard's tools. | **Agent** loop in LangGraph, human-in-the-loop, **MCP** server (Streamable HTTP) | M7 |
| 8. AI Rescue Match | When a freelancer ghosts, finds replacement freelancers from an opt-in pool and writes a private, redacted brief for each invite. | Embeddings + filtered vector search (pgvector), ranking with trust facts, LLM explanations, AI redaction of private details | M6, M7 |

Every feature gets a small golden test set in M8. The before and after scores go into the README.

## Tech stack

**Every tool below has a free option, so the whole prototype runs at ₹0.** We pin exact versions with uv in M0 and check each tool's docs then.

| Layer | Tool | Why we use it |
| --- | --- | --- |
| Language and tooling | Python, uv, Ruff, pytest, Git + GitHub | The standard AI engineering toolkit: fast installs, clean code and tests. |
| Backend API | FastAPI + Pydantic | Typed, fast and generates API docs automatically. The most common Python backend for AI apps. |
| Database | PostgreSQL on [Neon](https://neon.com/faqs/free-plan-limits-and-quotas) (free: 1 GB per project, no card), SQLAlchemy, Alembic | One database for users, deals, the ledger and vectors. Alembic tracks schema changes. |
| Vector search | pgvector + Postgres full-text search | Hybrid search (keyword + meaning) without a separate vector database. |
| Cloud LLM | [Gemini API free tier](https://apidog.com/blog/gemini-api-free-tier/) (Flash models) | Free, reads images and PDFs, good at structured output. Fake data only (see problem 13). |
| Local LLM | Ollama on your Mac | Free, private and offline. Also runs the embedding model. |
| LLM wrapper | Our own `LLMClient` interface | Switch between Gemini and Ollama with one setting. You learn the raw API before any framework. |
| Document parsing | Docling (offline) + pypdfium2 (in the app) | Docling turns the law PDFs into clean text on the developer's machine; the deployed app reads submitted PDFs with pypdfium2 (D11). |
| Agent | LangGraph | Built-in pauses for human approval and saved state. Common in job posts. |
| Tool protocol | MCP Python SDK (Streamable HTTP) | Exposes FreelanceGuard tools to any MCP client. |
| Evals | pytest + JSON golden sets + LLM-as-judge | Measures quality before and after every change. |
| Observability | Langfuse | Traces every AI call with its cost and latency. |
| Frontend | Expo (React Native + TypeScript) + NativeWind, exported for the web too | One codebase for iOS, Android and the browser. Tailwind-style classes through NativeWind. (Decision D1, 23 Nov 2026) |
| Auth | Password hashing (argon2) + JWT in httpOnly cookies, email verification | Secure login without paid services. |
| Money | Our own double-entry ledger (simulated escrow) | Every movement is recorded twice and must balance, like real accounting. |
| Scheduler | GitHub Actions scheduled workflow | Runs the daily 7-day-timer check for free. |
| Containers | Docker + Docker Compose | The same setup on your Mac, in CI and on the server. |
| CI/CD | GitHub Actions | Runs Ruff, tests and evals on every push. A bad AI change fails the build. |
| Hosting | [Render](https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026) free web service (API) + static site (Expo web export) + Neon (database) | A free public URL. The API sleeps after 15 minutes idle and takes about a minute to wake, which is fine for a demo. |

## Architecture and data

**One FastAPI backend holds all the logic, and one Postgres database holds all the data, including the vectors.** This keeps the prototype simple to build, test and deploy.

&#91;embedded content: system architecture · 1 backend, 1 database, 3 outside services\]

The frontend, MCP clients and the daily GitHub Actions job all call the same API. The AI service reaches Gemini or Ollama through one wrapper, and Langfuse traces every call.

| Main table | What it stores |
| --- | --- |
| `users` | Account, role, email verified, trust facts (deals finished, on-time %, disputes) |
| `deals` | Client, freelancer, status, country rules (India or Japan) |
| `deal_versions` | Every contract version (goals and clauses) as JSON, its hash, and who accepted it |
| `milestones` | Goal, "done when" checklist, price, due date, status: draft → funded → submitted → paid, revision, disputed, or ghosted → refunded |
| `change_requests` | Requested change, AI label (revision or new work), decision |
| `submissions` | Delivered files and links, AI check report |
| `ledger_entries` | Double-entry money moves: client wallet → escrow → freelancer wallet |
| `events` | Every action, with `prev_hash` and `hash` for the tamper-evident chain |
| `documents`, `chunks` | Rulebook texts split into chunks, each with an embedding vector |
| `ai_runs` | AI feature, model, tokens, cost, latency, Langfuse trace id |
| freelancer\_profiles | Skills, rate range, availability, "open to rescue" switch, profile embedding |
| rescue\_invites | Who was invited to which rescued deal, the redacted brief, and their answer |

## Safety, security, evals and cost

**The golden rule: AI advises, humans decide. No AI output can move money, change a locked deal or send a message without a human click.**

**Safety and security rules**

- Submitted files and chats are untrusted data. They go inside clear delimiters and are never treated as instructions (OWASP LLM01).
- Checkers have no tools. Their output must match a Pydantic schema or it is rejected.
- The agent can only draft. Sending and paying need approval (limits "excessive agency").
- Every database query checks that the user belongs to the deal.
- Each user has a rate limit and a daily AI budget, and every call has a token cap (OWASP LLM10, unbounded consumption).
- Secrets live in `.env` and are never committed. The public demo uses fake data only.
- The event log is hash-chained, so any edit to the past is detectable.

**Evals (built in M8)**

| AI feature | Test set (we write it) | What we measure |
| --- | --- | --- |
| Chat-to-Deal | 30 sample chats, some in Hinglish | % of fields extracted correctly |
| Clarity Gate | 50 goals you labelled clear or vague | Agreement with your labels |
| Change Request Classifier | 40 change requests | Accuracy and confusion matrix |
| Rulebook Check | 20 deals with known missing terms | Missing terms found; retrieval recall@5; citations correct |
| Dispute Evidence Pack | 10 dispute stories | Every sentence backed by a valid citation |
| Submission Checker | 20 submissions, 5 with hidden injection text | Accuracy; injection attempts followed (must be 0) |
| AI Rescue Match | 30 rescue cases, 50 fake freelancer profiles | Right freelancer in the top 3 (hit@3); private details leaked in briefs (must be 0) |

**Cost:** ₹0 to run. Langfuse still records what each call would cost at paid prices, so the README can show cost per deal and latency per feature.

## Prototype scope and roadmap

**The prototype does one deal from start to finish, very well. Everything else waits.**

**In the prototype:** email sign-up, chat import, AI deal draft with Clarity Gate, versions and lock, simulated escrow ledger, change requests, submissions with AI check, 7-day auto-release, ghost protocol with refund, Handover Pack and AI Rescue Match, disputes with evidence pack, Rulebook Check (Japan Freelance Act + Indian basics), Deal Assistant agent, MCP server, evals.

**Later, if time allows:** blind ratings and trust facts, LINE chat import, Japanese and Hindi UI, a payment provider in test mode (for example Razorpay Route), real email sending.

**Never in this project:** real money, ID documents (Aadhaar, PAN), an open job marketplace (AI Rescue uses an opt-in pool only), AI-only payment decisions, made-up market prices.

&#91;embedded content: roadmap · 4 phases, 4 gates, M0 to M15\]

The phases are drawn equal, not to scale. The build plan expects 3–5 months part-time, and you have 25+ hours a week. Do not start a phase until you pass the gate before it.

## For your resume

**Fill in the \[X\] values with your real eval results in M15. Never write a number you did not measure.**

**Resume bullets (draft)**

- Built FreelanceGuard, a full-stack AI platform (FastAPI, React, PostgreSQL + pgvector) that turns chat-based freelance deals into checkable milestone contracts with simulated escrow.
- Designed a Clarity Gate (LLM-as-judge) that agreed with human labels on \[X\]% of 50 test goals.
- Built hybrid-search RAG (BM25-style + vector, RRF) over Japan's Freelance Act with cited answers; retrieval recall@5 = \[X\].
- Built a LangGraph agent with human approval and an MCP server; defended against prompt injection (0 of \[X\] attacks followed).
- Shipped with Docker, GitHub Actions eval gates and Langfuse tracing; median AI latency \[X\] s at ₹0 running cost.
- Built an AI Rescue flow that matches replacement freelancers with embeddings in pgvector and sends redacted briefs; the right match was in the top 3 for \[X\]% of 30 test cases.

**30-second pitch**

"Freelancers and clients in India and Japan often agree on work in WhatsApp. Then one side disappears. Escrow tools hold money until the terms are met, but chat terms are too vague to check. I built FreelanceGuard: AI turns the chat into goals a stranger can check, checks the delivered work, builds a cited evidence pack if there is a dispute, and finds a replacement if a freelancer ghosts. Humans make every money decision. It has RAG, an agent, an MCP server and an eval suite that runs in CI."

## Sources

- [NITI Aayog report launch (PIB, 27 Jun 2022)](https://pib.gov.in/PressReleasePage.aspx?PRID=1837277)
- [RBI Master Direction on Regulation of Payment Aggregators (15 Sep 2025)](https://rbi.org.in/ScriptS/BS_ViewMasDirections.aspx?id=12896)
- [Japan's sweeping new Freelance Act — Fisher Phillips](https://www.fisherphillips.com/en/news-insights/japans-sweeping-new-freelance-act.html)
- [What Japan's Freelance Act means for tech workers — TokyoDev](https://www.tokyodev.com/articles/freedom-risk-and-protection-what-japan-s-freelance-act-really-means-for-tech-workers)
- [45 companies found in violation of the Freelance Protection Law — Business & Human Rights Resource Centre](https://www.business-humanrights.org/en/latest-news/japan-45-companies-found-in-violation-of-newly-enforced-freelance-protection-law)
- [Upwork Direct Contracts](https://www.upwork.com/agency-direct-contracts)
- [Upwork fixed-price payment protection — GigRadar](https://gigradar.io/blog/upwork-payment-protection-fixed-price)
- [Castler and escrow-as-a-service in India — YourStory](https://yourstory.com/2021/08/escrow-as-a-service-this-startup-castler-facilitates-safe-transaction)
- [Collection and storage of Aadhaar data — Mondaq](https://webiis05.mondaq.com/india/it-and-internet/1208134/collection-and-storage-of-aadhaar-data-|-things-to-look-out-for)
- [Razorpay Route: modify settlement hold](https://razorpay.com/docs/api/payments/route/transfers/modify-settlement-hold/)
- [Gemini API free tier in 2026 — Apidog](https://apidog.com/blog/gemini-api-free-tier/)
- [Gemini API free tier limits — YingTu](https://yingtu.ai/en/blog/google-gemini-api-free-tier-limits-2026)
- [Neon Free plan limits](https://neon.com/faqs/free-plan-limits-and-quotas)
- [Platforms with a real free tier in 2026 — Render](https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026)
- [OWASP Top 10 for LLM Applications — Coralogix](https://coralogix.com/ai-blog/owasp-top-10-for-llm-applications/)
