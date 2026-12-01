# Brief M8-01 — Eval framework: results files and docs/EVALS.md

- **Milestone:** M8. Design doc: "Evals (built in M8)", tech stack row "Evals: pytest + JSON
  golden sets + LLM-as-judge". Gate 2: "every built AI feature has an eval score in
  `docs/EVALS.md`". Decision D14.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-26 (no follow-ups)

## Why

Every eval must leave a **record**: what was measured, on how many cases, with which model and
prompt version, when, and which cases failed. `docs/EVALS.md` is **built from those records** by
a script, so no number in it can be typed by hand ("never write a number you did not measure").

## Design (Opus)

### 1. pytest marker (`backend/pyproject.toml`)

- `markers` gets `"eval: runs a golden-set eval and saves a result (needs Ollama; some need Gemini)"`.
- `addopts` becomes `"-ra -m 'not live and not eval'"`, so normal `uv run pytest` stays fast and
  needs no models.
- Run the evals with `uv run pytest -m eval -s`.

### 2. The result record (`backend/tests/evals/framework.py`)

```python
@dataclass(frozen=True)
class EvalResult:
    feature: str                       # one of FEATURES keys
    metrics: dict[str, float]          # e.g. {"hit@3": 1.0, "mrr": 0.98}
    primary: str                       # which metric goes in the summary table
    n_cases: int
    model: str                         # "ollama/qwen3:4b"
    prompt_version: str | None
    judge_model: str | None = None
    notes: str = ""
    failures: list[dict] = field(default_factory=list)   # [{"case_id", "reason"}], max 50 kept

FEATURES: Final = {
    "chat_to_deal": "Chat-to-Deal",
    "clarity_gate": "Clarity Gate",
    "change_classifier": "Change Request Classifier",
    "rulebook_check": "Rulebook Check",
    "evidence_pack": "Dispute Evidence Pack",
    "breach_notice": "Breach Notice",
    "handover_pack": "Handover Pack summary",
    "submission_checker": "Submission Checker",
    "deal_assistant": "Deal Assistant reminders",
    "rescue_role": "Rescue skills",
    "rescue_match": "Rescue Match",
    "rescue_brief_privacy": "Rescue brief privacy",
}

def save_result(result: EvalResult, *, results_dir: Path = RESULTS_DIR) -> Path
def load_results(results_dir: Path = RESULTS_DIR) -> dict[str, dict]
```

**`save_result`:**
- writes `backend/tests/evals/results/<feature>.json` with all the fields, plus:
  - `run_at`: UTC ISO time;
  - `git_sha`: the short commit id, read from `.git/HEAD` and the ref file, with **no subprocess**;
    use `"unknown"` if it can't be read;
- sorts the keys, indents by 2, and adds a trailing newline;
- an unknown `feature`, or a `primary` missing from `metrics`, gives a `ValueError`;
- every metric must be a finite number.

### 3. The report (`backend/tests/evals/build_report.py`)

The command is `uv run python -m tests.evals.build_report`, run from `backend/`. It writes
`docs/EVALS.md` (`REPO_ROOT / "docs/EVALS.md"`):

```text
# FreelanceGuard evals

Built by `tests/evals/build_report.py` from `backend/tests/evals/results/*.json`.
Do not edit by hand. Measured on fake data only (D14).

| Feature | Main metric | Score | Cases | Model | Prompt | Measured |
| --- | --- | --- | --- | --- | --- | --- |
| Chat-to-Deal | — | not measured yet | — | — | — | — |
| Rescue Match | hit@3 | 1.000 | 30 | ollama/qwen3:4b | v1 | 2026-11-26 (abc1234) |
...

## Details
### Rescue Match
- hit@3: 1.000
- mrr: 1.000
- ...
- Notes: ...
- Failures (first 10): ...
```

- **Every row in `FEATURES` appears**, in that order. A feature with no result says
  `not measured yet`. That is how Gate 2 becomes visible.
- Scores have 3 decimals.
- The last line is `Gate 2: N of 12 features measured.`

### 4. Port the rescue eval

`tests/evals/rescue_match/test_rescue_match_eval.py`:
- add `@pytest.mark.eval` next to `@pytest.mark.live`;
- at the end, call `save_result(EvalResult(feature="rescue_match", metrics={"hit@3": ..., "mrr": ..., "vector_hit@3": ..., "vector_mrr": ...}, primary="hit@3", n_cases=30, model="ollama/qwen3-embedding:0.6b", prompt_version=None, notes="ranking only; no LLM. Easy set: filters leave 1-2 profiles in 16 cases.", failures=[...]))`.

Keep every existing assertion.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies. Never use `subprocess`.

**Read first:** `backend/pyproject.toml`, `backend/tests/evals/rescue_match/test_rescue_match_eval.py`,
`backend/tests/conftest.py`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/pyproject.toml`: the marker and `addopts` only.
2. `backend/tests/evals/framework.py` (new), `backend/tests/evals/build_report.py` (new),
   `backend/tests/evals/results/.gitkeep` (new, empty).
3. `backend/tests/evals/rescue_match/test_rescue_match_eval.py`: the marker and the `save_result` call.
4. `backend/tests/unit/test_eval_framework.py` (new):
   - `save_result` writes valid JSON with every field (use `tmp_path`);
   - an unknown feature → `ValueError`;
   - `primary` not in `metrics` → `ValueError`;
   - a NaN metric → `ValueError`;
   - `failures` is cut to 50;
   - the report builder lists all 12 features, shows `not measured yet` for the missing ones,
     and counts the measured ones (test it with a temp results dir and a temp output path;
     give `build_report` a `main(results_dir, out_path)` function for this).

**Rules:** only these files. No `.env`. No `print` in app code (scripts may use `logging`). Ruff
must pass (lines at most 100 characters). When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest                          # evals must NOT run here
uv run pytest -m eval -s tests/evals/rescue_match/
uv run python -m tests.evals.build_report
```

Report:
- the test count;
- that `uv run pytest` ran no eval;
- the rescue result file;
- the generated `docs/EVALS.md`, in full.
