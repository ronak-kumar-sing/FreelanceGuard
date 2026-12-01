# Brief M7-07 — AI Rescue part 1: opt-in freelancer profiles, trust facts, fake pool

- **Milestone:** M7 Part D. Design doc: "AI Rescue" (steps 2–3 and the fairness rules), tables
  `freelancer_profiles`, evals row "AI Rescue Match … 50 fake freelancer profiles".
  CLAUDE.md: "Matching never uses personal traits (gender, religion, age)."
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs before:** M7-08 (Rescue Match) and M7-09 (private brief and invites).
- **Status:** done 2026-11-26 (no follow-ups; migration a189a3864889)

## Why

AI Rescue needs a pool of freelancers to match against. It must be **opt-in**, it must
**never** hold personal traits, and a freelancer with no history must show as "new", not as
a low score. This slice builds the profiles, the trust facts (normal code) and a fake pool of 50.
There is no LLM in this slice; only embeddings.

## Design (Opus)

### Fixed lists (`app/domain/profile.py`)

```python
SKILLS: Final = frozenset({
    "logo-design", "brand-identity", "illustration", "ui-design", "ux-research", "figma",
    "web-frontend", "react", "react-native", "expo", "vue", "html-css", "typescript",
    "python", "django", "fastapi", "node", "postgres", "api-design", "devops", "aws",
    "wordpress", "shopify", "seo", "copywriting", "blog-writing", "technical-writing",
    "translation-en-ja", "translation-en-hi", "video-editing", "motion-graphics",
    "photography", "social-media", "data-analysis", "machine-learning", "qa-testing",
    "mobile-ios", "mobile-android", "3d-modeling", "music-production",
})
LANGUAGES: Final = frozenset({"en", "ja", "hi", "bn", "ta", "te", "mr", "ko", "zh"})
```

### Table `freelancer_profiles` (`app/db/models.py`)

| Column | Type and rule |
| --- | --- |
| `user_id` | uuid PK, FK users |
| `headline` | varchar(120) |
| `skills` | jsonb list (1–10 items, each in `SKILLS`, no duplicates) |
| `languages` | jsonb list (1–5 items, each in `LANGUAGES`) |
| `currency` | `Currency` (INR or JPY) |
| `rate_min` | int, check `> 0` (paise or yen for one milestone-sized job) |
| `rate_max` | int, check `>= rate_min` |
| `available_from` | date |
| `hours_per_week` | int, check 1–60 |
| `bio` | text, nullable, max 1,000 (user-written: untrusted) |
| `open_to_rescue` | bool, **default false** |
| `embedding` | `Vector(1024)`, nullable |
| `embedding_model` | varchar(100), nullable |
| `updated_at` | timestamptz |

- An HNSW cosine index on `embedding`, as in `chunks`.
- An index on (`open_to_rescue`, `currency`).
- **There are no columns for gender, religion, age, birth date, photo, nationality or
  marital status.** This is a design rule, not an accident.

### Profile text for the embedding (`profile_text(profile) -> str`, pure)

`headline + "\nSkills: " + ", ".join(sorted(skills)) + "\nLanguages: " + ... + "\n" + (bio or "")`.
It never includes the display name or the email.

### Service (`app/services/profiles.py`)

```python
def upsert_profile(session, embedder, *, user_id, data: ProfileIn, now) -> FreelancerProfileRow
def get_profile(session, *, user_id) -> FreelancerProfileRow | None
def trust_facts(session, *, user_id) -> TrustFacts
```

**`upsert_profile`:**
- Validates with `ProfileIn` (Pydantic) using the rules in the table.
- Embeds `profile_text` with `embedder.embed([...])`.
- If the embedding fails (`LLMUnavailable`) or has the wrong size: save with
  `embedding=None`, `embedding_model=None`, and log only the user id. **The save never fails
  because of the embedder.**

**`trust_facts`** (normal code, from the user's milestones **as freelancer**):
- `completed_milestones`: milestones with status `paid`.
- `on_time_percent`: of the paid milestones that have at least one `submissions` row, the share
  whose **first** submission's UTC date is on or before the milestone's `due_date`. It is an int
  0–100, or `None` if there are no such milestones.
- `deals_abandoned`: the number of distinct deals with at least one milestone in status
  `ghosted`. A dispute decided for the freelancer ends in `paid`, so it is never counted here.
- `status`:
  - `"new"` if `completed_milestones == 0` and `deals_abandoned == 0`;
  - else `"has_history"`.
- `TrustFacts` is a frozen dataclass.
- **It never turns "new" into a number.** There is no overall score in this slice.

### API (`app/api/profiles.py`, register in `app/main.py`)

These use the fake login until M10.

- `GET /me/profile` → 200 `ProfileOut` or 404.
- `PUT /me/profile`, body `ProfileIn` → 200 `ProfileOut`.
- `ProfileOut`: every column except `embedding`, plus `"searchable": embedding is not None`
  and `"trust": TrustFacts`.

### Fake pool (`backend/tests/fixtures/rescue/profiles.json` + `app/services/rescue_seed.py`)

**The fixture:** a list of **50** fake profiles. Each has:
- `key`: `"fp01"` … `"fp50"`;
- `display_name`: an obviously fake name, for example "Test Freelancer 07";
- `headline`, `skills`, `languages`, `currency`, `rate_min`, `rate_max`;
- `available_in_days` (0–30), `hours_per_week`, `bio`, `open_to_rescue`.

The mix:
- **40** profiles open to rescue, and 10 not;
- both currencies;
- every skill used at least once;
- several profiles with Japanese and Hindi;
- a range of rates;
- at least 5 profiles with near-duplicate skills (so ranking matters later).

The bios are 1–3 plain sentences about the work, with **no** personal traits.

**The seed command,** `uv run python -m app.services.rescue_seed`:
- refuses to run if `settings.app_env` is `"prod"` (the only production value `Settings` allows);
- creates a fake user for each key (email `fake.<key>@example.test`, `display_name` from the
  fixture, `email_verified=True`);
- upserts their profiles with `available_from = today + available_in_days`;
- embeds them in **one batched call**, through `make_embedding_client`;
- is idempotent: running it twice gives the same 50 users and profiles;
- logs only the counts.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. Pydantic v2, SQLAlchemy 2.x, pgvector (`Vector(1024)`, as in `ChunkRow`). No
new dependencies. Do not write the migration.

**Read first:** `app/db/models.py` (`ChunkRow`, `User`, `MilestoneRow`, `SubmissionRow`),
`app/db/base.py`, `app/ai/embeddings.py`, `app/ai/testing.py` (`FakeEmbeddingClient`),
`app/ai/factory.py`, `app/domain/country.py`, `app/domain/money.py`, `app/domain/deal.py`,
`app/services/rulebook_store.py` (the batched embed style), `app/api/mcp_tokens.py` (the `/me`
endpoint style), `app/config.py`, `app/main.py`, `app/schemas/api.py`,
`tests/integration/conftest.py`, `tests/integration/test_submissions.py`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/domain/profile.py` (new): `SKILLS`, `LANGUAGES`, `ProfileIn`, `TrustFacts`, `profile_text`.
2. `backend/app/db/models.py`: add `FreelancerProfileRow`. Nothing else changes.
3. `backend/app/services/profiles.py` (new) and `backend/app/services/rescue_seed.py` (new).
4. `backend/app/api/profiles.py` (new). In `backend/app/main.py`, register the router only.
5. `backend/app/schemas/api.py`: add `ProfileOut` (and `TrustFactsOut` if needed).
6. `backend/tests/fixtures/rescue/profiles.json` (new, 50 fake profiles as described).
7. Tests (fake data only):
   - `backend/tests/unit/test_profile_rules.py`:
     - an unknown skill or language → error;
     - duplicate skills → error;
     - `rate_max < rate_min` → error;
     - 0 or 61 hours → error;
     - a bio of 1,001 characters → error;
     - `profile_text` has no name or email.
   - `backend/tests/unit/test_no_personal_traits.py`: the columns of `FreelancerProfileRow`
     and the fields of `ProfileIn` contain none of these words: `gender`, `sex`, `religion`,
     `caste`, `age`, `birth`, `photo`, `nationality`, `marital`, `ethnic`, `race`.
     Check whole names, and check substrings with care, so that `languages` and `updated_at`
     do not count.
   - `backend/tests/unit/test_rescue_fixture.py`:
     - 50 unique keys;
     - 40 open to rescue;
     - every skill used;
     - every profile passes `ProfileIn`;
     - no fixture text contains an `@` or a digit run of 8 or more;
     - the trait words above never appear in any bio.
   - `backend/tests/integration/test_profiles.py` (`db_session`, `FakeEmbeddingClient`):
     - upsert creates the profile, then updates it;
     - the embedding and the model are set;
     - an embedder that raises → the profile is saved with `searchable` false;
     - `open_to_rescue` defaults to false;
     - `trust_facts` is "new" for a user with no deals;
     - one paid milestone submitted before its due date → `completed` 1 and on-time 100;
     - a ghosted milestone → `deals_abandoned` 1;
     - a disputed milestone resolved by payment counts as completed, not abandoned.
   - `backend/tests/integration/test_profiles_api.py`:
     - `PUT` then `GET` 200;
     - `GET` before any profile → 404;
     - `ProfileOut` has no `embedding` key;
     - a bad skill → 422.
   - `backend/tests/integration/test_rescue_seed.py`: seeding twice into `db_session` (with
     `FakeEmbeddingClient`) gives 50 profiles, not 100.

**Rules:** only these files. No `.env`. Never log bios, names, emails or embeddings. No `print`
in app code. Ruff must pass (lines at most 100 characters). When done, list every file and one
line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m7 freelancer profiles"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
uv run python -m app.services.rescue_seed          # dev DB, real Ollama embeddings
```

Review the migration:
- the checks, the HNSW index and the `open_to_rescue` index;
- there are no checkpoint tables;
- `import pgvector.sqlalchemy` is present (add it by hand if autogenerate left it out).

After seeding the dev DB, report:
- the counts: users, profiles, searchable, open to rescue;
- the latency of the batched embed;
- one sample query: the 3 nearest **open** profiles to "React Native developer for an Expo app", by cosine distance.
