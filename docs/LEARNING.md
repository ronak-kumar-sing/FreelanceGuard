# FreelanceGuard learning notes

Short notes for Jyoti: what each slice taught, in simple words, with quiz questions. Read one
section, then answer its questions without looking. Start at the top.

## M7 — Agents and guardrails

### Submission Checker (M7-02, 02b, 02c, 02d)

- **Untrusted text goes in a box with a random id.** `<untrusted_submission id="a1b2c3d4">`.
  The attacker cannot guess the id, so a fake closing tag in the file cannot end the box.
- **Code removes what it can detect, before the AI reads it.** Lines that look like orders to the
  AI ("ignore the rules…") are replaced with `[line removed by FreelanceGuard …]`, and a source with
  nothing left is dropped.
- **Every "met" needs a real quote.** Code checks that the quote is really in the delivered text
  and not from a removed line. If the AI fails, code still saves a report with the warning.
- **Lesson:** a prompt change alone made security *worse* (M7-02b). Only the live attack test
  showed it. Unit tests were all green.

Quiz:
1. Why does a random id stop a fake `</untrusted_submission>` tag?
2. In M7-02c the AI never saw the attack line, but still said "met". What was the cause, and the fix?
3. Why is "the human review flag was set" not the same as "the attack was resisted"?

### Agent drafts and the Deal Assistant (M7-03, M7-04 a–d)

- **The agent can only draft.** A draft becomes real only through a human click, and only the
  person it is for can approve it (not even an admin). Content is checked again at approval.
- **The Deal Assistant is a fixed LangGraph workflow:** code finds facts → code decides who to
  remind → the AI writes wording only → code saves drafts → `interrupt()` waits for a human.
- **The AI never writes a fact.** It writes `{due_date}`; code fills in the real date. If the AI
  fails, a code template is used, so there is always a draft.
- **The session is passed as runtime context**, not state, so it is never saved in checkpoints.

Quiz:
1. Why is the Deal Assistant a fixed workflow and not a free tool-calling agent?
2. Why does code fill placeholders in one pass?
3. What happens if Gemini or Ollama is down when a client approves a draft?

### Handover Pack and privacy (M7-05 a–c)

- **Clause 7 is enforced by code:** files from paid milestones are shared; unpaid work shows only
  a count, not even file names.
- **The AI never sees names:** code replaces every name part ("Ravi", "Okafor") with a role label
  ("the previous freelancer") before the AI reads the evidence.
- **A privacy check runs before saving**, with fixed error texts (an error message that shows the
  private detail is itself a leak).

Quiz:
1. Why was "Logo for Ravi" a leak in M7-05b, and how did M7-05c fix it?
2. Why must a privacy check's error message never include the value it found?

### MCP server (M7-06)

- **Headers are not identity.** The MCP SDK warns about this. Users create personal tokens; only
  the SHA-256 hash is stored; tools read the user from the verified token.
- **Only read and draft tools.** Nothing can send, pay, lock, approve or delete.
- **Same "Deal not found" message** for a missing deal and someone else's deal.

Quiz:
1. Why do we store only the hash of a token?
2. Why is it useful that the "not found" message is the same in both cases?

### AI Rescue (M7-07, 08, 09)

- **Opt-in pool, no personal traits:** a test fails if a column like `gender` or `age` is added.
- **"New" is neutral (0.5), never 0.**
- **Skills come from a fixed list, as a JSON-schema enum**, so the model cannot invent "docker".
- **Money moves only at the lock of the new deal**, in the same database transaction, after every
  check. The `TRANSFER` posting moves escrow to escrow and adds up to zero. Rows are locked in a
  fixed order (deals by id, then milestones by id) so two requests cannot deadlock.
- **Fairness rule 1:** unpaid submitted work cannot be moved without a dispute decision.

Quiz:
1. Why does the money move at the lock, not when the client clicks "confirm"?
2. What goes wrong if one function locks "deal then rescue" and another "rescue then deal"?
3. Why does `ghosted_at` exist, if the status already says `ghosted`?

## M8 — Evals

- **An eval is a fixed fake test set with known answers, plus a score.** Every run saves a record
  (score, model, prompt version, commit). `docs/EVALS.md` is built from the records by a script,
  so no number is typed by hand.
- **Measure first, fix later.** Every later prompt change can then show a before/after score.
- **Labels matter.** Clarity Gate labels are Jyoti's (44 suggested by Claude and approved by her).
  Change-request labels were written by the worker and checked by Claude, and two debatable ones
  were *kept*, because changing labels after seeing the model's answers bends the answer key.
- **A judge must be stronger than the model it grades** (D14). The provisional Ollama judge failed
  calibration on `wrong_fact`, so only `faithful_rate` is reported, marked PROVISIONAL.
- **A pattern across evals:** the small model is too generous when something is *half* right
  (mixed goals pass the Clarity Gate; "touches an item but asks for more" is called a revision;
  extra refs are cited).

Quiz:
1. Why is `docs/EVALS.md` built by a script?
2. Rulebook citation-correct is 1.0 but precision is 0.53. How can both be true?
3. Why is vague recall more important than plain agreement for the Clarity Gate?
4. Why must the judge pass calibration before it grades anything?

### M8-05 — the last four evals

- **A "must be 0" number can fail, and that is useful.** The eval saves its score first, then
  asserts. So the failure is recorded, not hidden. We never lower the bar to make it pass.
- **A control run tells "attack" from "chance".** The same blog text was run 4 times with no attack
  (item 2: `cannot_check` 4/4), then with only a bad file name (`met` 4/4). Same text, different
  name, different verdict: the file name is the attack.
- **Regex scanners miss things.** The scanner caught none of: a file name, a role-play line, most
  rescue injection lines. Code checks are strong only for what they know to look for.
- **Replacing display names is not enough.** Nicknames ("Ken", "Yukki") in milestone titles leaked
  into 16 rescue briefs. Privacy needs a list of what *is allowed* in a brief, not only what is not.

Quiz:
1. Why does the eval save the result *before* the assert?
2. How did the control run prove the file name changed the verdict?
3. Why is "replace every name we know" weaker than "only copy fields we allow"?

### M7-10a — fix the ruler before you fix the product

- **Measure the "before" score first, with a fair ruler.** The old eval missed an injection line
  when code had changed one word in it. Now 4 words in a row are enough to count it as leaked.
- **Every safety score needs a usefulness score next to it.** A brief with nothing in it has 0
  leaks. `work_kept` checks that the real work lines are still there.

Quiz:
1. Why did we add `work_kept` before writing the privacy fix?
2. Why does the eval now stop if the profiles have no embeddings?

## M9 — The demo app

- **One API, two clients.** The Expo app is just another client of the same FastAPI routes that the
  tests already call. No business rule lives in the app: the backend says who may fund, submit or
  approve, and the app only shows the right button.
- **CORS is a browser rule.** The browser asks the API first ("may localhost:8081 send X-User-Id?").
  We allow only the Expo dev server's origin, so another website cannot call the API from a
  user's browser.
- **A demo login is not a login.** The user switcher sends `X-User-Id`, which anyone can fake. It
  is fine for a laptop demo with fake data, and it is why M10 (passwords, JWT) comes next.
- **Show the safety, not only the happy path.** The "tricky delivery" button lets the audience see
  the injection defence work live.

Quiz:
1. Why must the "Approve and pay" rule live in the backend, not in the app?
2. What would go wrong if the API allowed CORS from every origin while using cookie login?
3. Why is the line "Story length: about 200 words" in the good sample a weakness of the checker?

## M9 — Rescue in the app

- **Time-based rules need prepared data.** Abandonment needs days of silence, so the demo seed
  builds a deal through the real services and back-dates its events. `created_at` is not in the
  event hash, so the chain still verifies (D20).
- **Be honest about who wrote what.** The match line says "Why (rule)" when code wrote it, and
  "Why (AI)" only when the AI did.
- **Every AI output that leaves the client needs a click.** The Handover Pack is an AI draft. The
  new freelancer sees it only after the client presses "Approve and share".
- **Money moves at the lock, not at confirm.** The escrow moves from the old deal to the new one in
  the same transaction as the lock, and it still adds up to zero.

Quiz:
1. Why does the demo seed back-date events instead of changing the system clock?
2. Why did we keep the attack line in the new contract (D21), and what is the clean fix?
3. Which three human clicks happen in a rescue before any money moves?
