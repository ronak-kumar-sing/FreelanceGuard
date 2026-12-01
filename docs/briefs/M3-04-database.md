# Brief M3-04 — Database: SQLAlchemy models, Alembic, first migration

- **Milestone:** M3. Design doc: "Architecture and data" (main tables). Decision D6.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M3-01, M3-02, M3-03 (uses their enums).
- **Status:** done 2026-11-23

## Data model (Opus design, source of truth for this brief)

Before a deal is locked, the **versions** hold the proposed contract. When both sides accept
the same version, the service (M3-05) creates the **milestones** rows from that version. From
then on, the milestones table holds the live state.

| Table | Columns (all `NOT NULL` unless "nullable") | Constraints |
| --- | --- | --- |
| `users` | `id` uuid PK, `email` varchar(320), `display_name` varchar(100), `is_admin` bool default false, `email_verified` bool default false, `created_at` timestamptz default now() | unique `email` |
| `deals` | `id` uuid PK, `client_id` FK users, `freelancer_id` FK users, `title` varchar(200), `country` (Country), `currency` (Currency), `status` (DealStatus) default `draft`, `locked_version_id` uuid nullable FK deal_versions (`use_alter=True`), `created_at` | check `client_id <> freelancer_id` |
| `deal_versions` | `id` uuid PK, `deal_id` FK deals, `number` int, `content` jsonb, `content_hash` char(64), `proposed_by_id` FK users, `proposed_at` timestamptz, `client_accepted_at` timestamptz nullable, `freelancer_accepted_at` timestamptz nullable | unique (`deal_id`, `number`); check `number >= 1` |
| `milestones` | `id` uuid PK, `deal_id` FK deals, `position` int, `title` varchar(200), `done_when` jsonb, `price_amount` bigint, `due_date` date, `status` (MilestoneStatus) default `draft`, `revisions_used` int default 0, `has_submission` bool default false | unique (`deal_id`, `position`); check `price_amount > 0`; check `revisions_used >= 0` |
| `ledger_transactions` | `id` uuid PK, `deal_id` FK deals, `kind` (TransactionKind), `currency` (Currency), `created_at` | |
| `ledger_postings` | `id` uuid PK, `transaction_id` FK ledger_transactions, `account_kind` (AccountKind), `owner_id` uuid nullable FK users, `milestone_id` uuid nullable FK milestones, `amount` bigint | check `amount <> 0`; index on (`account_kind`, `owner_id`, `milestone_id`) |
| `events` | `id` uuid PK, `deal_id` FK deals, `seq` int, `event_type` varchar(64), `payload` jsonb, `actor_id` uuid nullable FK users, `prev_hash` char(64), `hash` char(64), `created_at` | unique (`deal_id`, `seq`); check `seq >= 1` |

- New enum `DealStatus(StrEnum)` in `backend/app/domain/deal.py`: `DRAFT = "draft"`,
  `LOCKED = "locked"`, `COMPLETED = "completed"`, `CANCELLED = "cancelled"`.
- Enum columns are stored as text with a CHECK constraint, not native Postgres enums (easier
  migrations): `sa.Enum(X, native_enum=False, values_callable=lambda e: [m.value for m in e], length=32, validate_strings=True)`.
- Money is `bigint` in paise or yen. Never `numeric` or `float`.
- `ai_runs`, `documents`, `chunks`, `freelancer_profiles` and the rest come in later milestones.

## Who does what

| Step | Who |
| --- | --- |
| A. Add dependencies, create databases, `alembic init` | Supervisor (shell) |
| B. Write models, session, Alembic env, conftest and tests | Antigravity worker |
| C. Autogenerate the migration, review it, upgrade both databases | Supervisor (shell) |
| D. Ruff and pytest | Supervisor |

### Step A (supervisor, in `backend/`)

```bash
uv add sqlalchemy alembic "psycopg[binary]"
/opt/homebrew/opt/postgresql@18/bin/createdb freelanceguard
/opt/homebrew/opt/postgresql@18/bin/createdb freelanceguard_test
uv run alembic init app/db/migrations
```

Move the generated `alembic.ini` so it stays in `backend/` and its `script_location` is
`%(here)s/app/db/migrations`. Tell the worker the installed versions.

### Step C (supervisor, in `backend/`, after the worker)

```bash
uv run alembic revision --autogenerate -m "m3 core tables"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
```

Review the generated migration against the table above (every column, FK, unique, check and
index; `locked_version_id` FK created after both tables). If it is wrong, fix the **models**
through the worker and regenerate. Run Ruff on the migration file (format it with
`uv run ruff format` if needed; that is a tool, not hand-written code).

---

## Prompt for the worker (send exactly this, plus the installed versions)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use the SQLAlchemy 2.x typed ORM
style (`DeclarativeBase`, `Mapped`, `mapped_column`) and the Alembic API for the versions you
are told are installed. Do not invent functions.

**Context:** we now store FreelanceGuard data in PostgreSQL. Read the data model table below and the
existing enums: `MilestoneStatus` (`app/domain/deal.py`), `Country` (`app/domain/country.py`),
`Currency` (`app/domain/money.py`), `TransactionKind`, `AccountKind` (`app/domain/ledger.py`).

[Supervisor: paste the "Data model" section of this brief here, including the bullet points.]

**Edit or create only these files:**

1. `backend/app/domain/deal.py` — add `class DealStatus(StrEnum)` (members in the data model
   section, with a one-line docstring) after `MilestoneStatus`. Change nothing else.
2. `backend/app/config.py` — add `database_url: str = "postgresql+psycopg:///freelanceguard"` to
   `Settings` (three slashes: local socket, your Mac user, no password). Change nothing else.
3. `.env.example` (repository root) — add `DATABASE_URL=postgresql+psycopg:///freelanceguard`.
4. `backend/app/db/__init__.py` — one-line docstring.
5. `backend/app/db/base.py` — `class Base(DeclarativeBase)` with a `MetaData` naming convention
   for `ix`, `uq`, `ck`, `fk`, `pk` (the standard SQLAlchemy convention), and a helper
   `def str_enum(enum_cls: type[StrEnum], name: str) -> sa.Enum` that returns the `sa.Enum(...)`
   described in the data model (`name` is the check constraint name).
6. `backend/app/db/models.py` — one model class per table in the data model: `User`, `Deal`,
   `DealVersion`, `MilestoneRow`, `LedgerTransactionRow`, `LedgerPostingRow`, `EventRow`.
   Exact table names, columns, types, defaults (`server_default` for `now()`, booleans and 0),
   foreign keys, unique and check constraints, and the one index. UUID primary keys with
   `default=uuid.uuid4`. `timestamptz` = `DateTime(timezone=True)`. `jsonb` =
   `sqlalchemy.dialects.postgresql.JSONB`. `char(64)` = `String(64)` is fine. Add
   `relationship`s only where useful: `Deal.versions`, `Deal.milestones` (ordered by
   `position`), `LedgerTransactionRow.postings`. A one-line docstring on every model.
7. `backend/app/db/session.py` — `def make_engine(url: str) -> Engine` (`pool_pre_ping=True`),
   `def make_session_factory(engine: Engine) -> sessionmaker[Session]` (`expire_on_commit=False`).
8. `backend/app/db/migrations/env.py` — edit the generated file: set
   `config.set_main_option("sqlalchemy.url", get_settings().database_url)` only if the
   `DATABASE_URL` environment variable or settings provide it (settings always do), import
   `app.db.models` so all tables register, and set `target_metadata = Base.metadata`. Keep the
   offline and online functions. Add `compare_type=True`.
9. `backend/tests/conftest.py` — session-scoped fixture `db_engine` that creates an engine for
   `postgresql+psycopg:///freelanceguard_test` (read `TEST_DATABASE_URL` from the environment if
   set), and a function-scoped fixture `db_session` that opens a connection, begins a
   transaction, yields a `Session` bound to it with
   `join_transaction_mode="create_savepoint"`, and rolls back afterwards, so tests never keep
   data. Do not create tables here: the supervisor runs the migrations.
10. `backend/tests/integration/test_db_models.py` (`-> None`, one-line docstring each), using
    fake users `client@example.test` and `freelancer@example.test`:
    - `test_all_tables_exist` (`sa.inspect(...).get_table_names()` contains all 7 tables)
    - `test_create_user_and_deal` (flush and read back; deal status `draft`)
    - `test_client_and_freelancer_must_differ` (`IntegrityError`)
    - `test_user_email_unique` (`IntegrityError`)
    - `test_milestone_price_must_be_positive` (`IntegrityError`)
    - `test_posting_amount_cannot_be_zero` (`IntegrityError`)
    - `test_event_seq_unique_per_deal` (`IntegrityError`)
    - `test_bad_enum_value_rejected` (setting a milestone status to `"payed"` with raw SQL
      raises `IntegrityError` from the check constraint)
    For each `IntegrityError` test, use `with db_session.begin_nested():` around the failing
    flush so the outer test transaction stays usable.

**Rules:** edit or create only these files. No new dependencies. Do not read or create `.env`.
No `print`. Ruff must pass (`E, F, I, UP, B`, line length 100). Do not write the migration
file: the supervisor generates it with Alembic. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check   # no new changes: models and migration agree
```

All must pass: 99 + 8 = 107 tests (if M3-01 to M3-03 gave 99).

## Lessons from the run (2026-11-23)

1. `sa.Enum(..., native_enum=False)` creates **no** CHECK constraint unless you also pass
   `create_constraint=True` (the default is False since SQLAlchemy 1.4). Fixed in `str_enum`.
2. Alembic autogenerate put the `use_alter=True` foreign key (`deals.locked_version_id`) inside
   `create_table`, where Postgres silently leaves it out. The migration now adds it with
   `op.create_foreign_key(...)` after `deal_versions` exists, and drops it first in
   `downgrade()`. `alembic check` caught this, which is why it is an acceptance check.
