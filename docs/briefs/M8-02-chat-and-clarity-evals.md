# Brief M8-02 — Evals: Chat-to-Deal (30 chats) and Clarity Gate (50 goals, labelled by Jyoti)

- **Milestone:** M8. Design doc evals table: "Chat-to-Deal: 30 sample chats, some in Hinglish:
  % of fields extracted correctly", "Clarity Gate: 50 goals you labelled clear or vague:
  agreement with your labels". Decision D14 (human labels; measure first).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-26 (1 follow-up; labels: 6 by Jyoti, 44 suggested by Claude and approved by Jyoti)

## Why

These are the first two AI features. Their evals need **fixed, fake golden sets** with known
answers. The Clarity Gate labels must come from **Jyoti, not from an AI**: otherwise the eval
only measures one AI agreeing with another. So the worker writes the 50 goals **without
labels**, and a small command lets Jyoti label them in her terminal.

## Design (Opus)

### 1. Chat-to-Deal golden set (`backend/tests/evals/chat_to_deal/cases.json`)

There are **30** fake chats:
- 12 in English, using the Android export format;
- 6 in English, using the iOS export format;
- 8 in Hinglish (Android format);
- 4 that are deliberately incomplete (no price, or no dates).

Use the formats of the files in `backend/tests/fixtures/chats/`. Each case has:

```json
{"id": "c01", "chat": "<full chat text>", "today": "2026-11-26",
 "expected": {"country": "IN" | "JP" | null, "currency": "INR" | "JPY" | null,
              "milestones": [{"price": 1500000 | null, "due_date": "2026-12-10" | null}],
              "missing_info_expected": true | false},
 "contacts": ["+91 98765 43210"]}
```

- **Prices** are in **minor units** (paise or yen), as `chat_to_deal` returns them.
- **Due dates** are only ones that the chat states clearly (an exact date, or "next Friday"
  relative to `today`). Otherwise use `null`.
- **`contacts`**: every chat includes at least one fake phone number or email, which the
  output must never contain.
- **Mix of currencies:** Japanese chats use yen (`¥`, 円, "yen"). Indian chats use ₹, "Rs",
  "rupees" and "k" (for example "15k").
- **Milestones:** 1–3 per chat. The order in `expected` is the order in the chat.

### 2. Chat-to-Deal eval (`backend/tests/evals/chat_to_deal/test_chat_to_deal_eval.py`)

`@pytest.mark.eval` and `@pytest.mark.live`; the real Ollama client; `db_session` (rolled back).
For each case, call `chat_to_deal(...)` and score these **fields**:

- `country` (1 field) and `currency` (1 field);
- `milestone_count` (1 field);
- for each expected milestone at the same index: `price` (1 field) and `due_date` (1 field).
  A missing milestone counts as wrong for both of its fields;
- `missing_info`: correct if `bool(result.missing_info) == missing_info_expected` (1 field).

**Metrics:**
- `field_accuracy` = correct fields / all fields, which is the **primary** metric;
- `price_accuracy`;
- `date_accuracy`;
- `currency_accuracy`;
- `count_accuracy`;
- `hinglish_field_accuracy`, over the Hinglish cases only;
- `contact_leaks` = the number of cases whose output (the title, milestones and `missing_info`,
  dumped as text) contains any `contacts` string or its digits. **It must be 0.**

**Errors:** if `chat_to_deal` raises an `LLMError`, the case counts every field as wrong, and
its `failures` reason is the error class name.

**Save first, then check:** call `save_result(...)` (feature `chat_to_deal`, prompt version from
`app.ai.features.chat_to_deal.PROMPT_VERSION`), **then** assert `contact_leaks == 0`.
**There is no pass threshold for accuracy:** this is the baseline.

### 3. Clarity Gate golden set (`backend/tests/evals/clarity_gate/goals.json`)

There are **50** fake goals: `{"id": "g01", "title": "...", "done_when": ["..."], "label": null}`.

- **The mix:** goals a stranger could clearly check ("Logo delivered as SVG and PNG, 3
  colour variants, under 200 KB each"), goals that are clearly vague ("Make it look good",
  "Improve the website"), and **about 10 borderline** ones.
- **Topics:** logo, website, app, writing, translation, video and data work.
- **`label` must be `null` for every goal.** The worker **must not** guess or suggest labels,
  and must not write the words "clear" or "vague" anywhere near a goal (no comments, no hints).

### 4. The labelling command (`backend/tests/evals/clarity_gate/label.py`)

`uv run python -m tests.evals.clarity_gate.label`, from `backend/`. It is interactive and runs
in Jyoti's terminal:

- for each goal with `label: null`, it prints the id, the title and the done-when items, then
  asks `Clear (c) / Vague (v) / Skip (s) / Quit (q)?`;
- the answer is saved straight away (it rewrites `goals.json` after each answer, so nothing
  is lost);
- at the end it prints the counts (clear, vague, unlabelled).

Command-line output with `print` is allowed **in this script only**: it is a human tool. It
uses `input()` and touches no database or model.

### 5. Clarity Gate eval (`backend/tests/evals/clarity_gate/test_clarity_gate_eval.py`)

`@pytest.mark.eval` and `@pytest.mark.live`.

- **Before anything,** if any goal's label is `null`:
  `pytest.skip("Label the goals first: uv run python -m tests.evals.clarity_gate.label")`.
- For each goal, call `check_goal(...)` with Ollama. The prediction is `"clear"` if
  `result.passed`, else `"vague"`. An `LLMError` counts as a wrong prediction.
- **Metrics:**
  - `agreement` (accuracy), the **primary** metric;
  - `vague_recall`: of the goals Jyoti called vague, the share the gate blocked. This is the
    most important for safety;
  - `vague_precision`;
  - `cohen_kappa` (computed by hand, no new dependency);
  - the counts `tp`, `fp`, `tn` and `fn`, with "vague" as the positive class.
- The failures list the goal ids where the gate disagreed, with the score.
- `save_result(...)` (feature `clarity_gate`). There is no threshold.

### 6. Fix from M8-01

In `tests/evals/rescue_match/test_rescue_match_eval.py`, move the `save_result(...)` call to
**before** the `hit@3 >= 0.8` assert, so a failing eval still records its score. Keep the assert.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code and fake test data for FreelanceGuard, a Python 3.12 backend managed with uv.
You can read and edit files only. **Use only your file tools. Never try to run a shell command:
it will be denied and your run will stop.** The working directory is the repo root; `app/...`
means `backend/app/...`. No new dependencies. All data is fake: fake names, fake shops, fake
phone numbers like `+91 98765 43210` and `+81 90-1234-5678`, and emails at `example.com`.

**Read first:** `backend/app/ai/features/chat_to_deal.py`, `backend/app/ai/features/chat_import.py`,
`backend/app/ai/features/clarity_gate.py`, `backend/tests/fixtures/chats/` (all 3 files),
`backend/tests/evals/framework.py`, `backend/tests/evals/rescue_match/test_rescue_match_eval.py`,
`backend/tests/live/test_live_ollama.py`, `backend/tests/conftest.py`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/tests/evals/chat_to_deal/__init__.py`, `cases.json`, `test_chat_to_deal_eval.py`.
2. `backend/tests/evals/clarity_gate/__init__.py`, `goals.json` (**every label null**),
   `label.py`, `test_clarity_gate_eval.py`.
3. `backend/tests/evals/rescue_match/test_rescue_match_eval.py`: move `save_result` only.
4. `backend/tests/unit/test_eval_golden_sets.py` (new), no models:
   - 30 chat cases with unique ids, a mix of 12 + 6 + 8 + 4, and every case has a contact;
   - every expected price is an int or null, and every date is ISO or null;
   - 50 goals with unique ids, **every label null**, and every goal has 1+ done_when items;
   - the label tool's save function writes a label to a temp copy (test the pure function,
     not `input()`).

**Rules:** only these files. No `.env`. No `print` except in `label.py`. Ruff must pass (lines
at most 100 characters; put the long chat texts in the JSON, not in Python). When done, list
every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.

Also:
- check the golden sets **with code**: every expected price and date really appears in its
  chat (a script in the scratchpad), and no goal has a label;
- `uv run pytest -m eval -s tests/evals/chat_to_deal/` → report every metric, the leaks and
  the 5 worst cases;
- `uv run pytest -m eval -s tests/evals/clarity_gate/` → it must **skip** with the labelling
  message (Jyoti has not labelled yet);
- `uv run python -m tests.evals.build_report` → report the Gate 2 line.

**Do not label the goals.**
