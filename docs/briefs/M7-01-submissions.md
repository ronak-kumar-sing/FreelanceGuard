# Brief M7-01 — Submissions: store the delivered work (text, PDF, links)

- **Milestone:** M7 Part A. Design doc: AI feature 6 (Submission Checker), problem 15, tables.
  Decisions D11 (pypdfium2 in the app), D12 (text and PDF only; links never opened).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs before:** M7-02 (the checker reads these rows).
- **Status:** done 2026-11-25 (2 follow-ups; migration 31129b337bf2)

## Why

Today a submission is only a flag (`milestones.has_submission`). Nothing that was delivered is
stored, so nothing can be checked. This slice stores the delivered work and reads the text of
each file with normal code. No AI in this slice.

## Design (Opus)

### Tables (`app/db/models.py`)

`submissions`:
- `id` uuid PK; `deal_id` FK deals; `milestone_id` FK milestones; `submitted_by_id` FK users.
- `round` int, check `>= 1`; unique (`milestone_id`, `round`). It is 1 for the first
  submission of a milestone, then 2, 3, and so on after each revision.
- `note` text, nullable (max 5,000 characters, checked in the schema).
- `links` jsonb, default `[]`.
- `created_at` default now().
- Index (`milestone_id`, `round`).

`submission_files`:
- `id` uuid PK; `submission_id` FK submissions, on delete cascade.
- `filename` varchar(200); `content_type` varchar(100); `size_bytes` int, check `> 0`.
- `sha256` varchar(64); `data` `LargeBinary` (bytea).
- `text` text nullable; `text_status` (`TextStatus`); `page_count` int nullable.

`TextStatus` (StrEnum in `app/domain/submission.py`, stored with `str_enum`):
- `ok`;
- `no_text`: a scanned PDF or an empty file;
- `truncated`: the text was longer than the cap, so only the first part is stored;
- `unreadable`: a broken PDF, or text that is not valid UTF-8.

### Limits (constants in `app/domain/submission.py`)

| Constant | Value |
| --- | --- |
| `MAX_FILES` | 5 |
| `MAX_FILE_BYTES` | 5 MB (5 × 1024 × 1024) |
| `MAX_TOTAL_BYTES` | 15 MB |
| `MAX_PDF_PAGES` | 100 |
| `MAX_TEXT_CHARS` | 100,000 per file |
| `MAX_LINKS` | 10 |
| `MAX_LINK_CHARS` | 500 |
| `MAX_NOTE_CHARS` | 5,000 |

Allowed files:
- **PDF:** the bytes must start with `%PDF-`. Check the bytes, not the declared content type
  or the file name.
- **Text** (`.txt`, `.md`): must decode as UTF-8.

Anything else gets a 422 error with a clear message. Links must start with `http://` or
`https://` and have a host (use `urllib.parse`). **They are stored, never fetched (D12).**

### Text extraction (`app/services/file_text.py`, pure, no database)

```python
@dataclass(frozen=True, slots=True)
class ExtractResult:
    kind: Literal["pdf", "text"]
    text: str | None
    status: TextStatus
    page_count: int | None

class FileRejected(ValueError): ...   # unsupported type, too big, too many pages

def detect_kind(filename: str, data: bytes) -> Literal["pdf", "text"]   # FileRejected otherwise
def extract_text(filename: str, data: bytes) -> ExtractResult
def safe_filename(name: str) -> str   # basename only, no path parts, control chars removed,
                                      # max 200 chars, "file" if empty
```

How the PDF text is read with `pypdfium2`:
- Open with `pdfium.PdfDocument(data)`.
- More than `MAX_PDF_PAGES` pages → `FileRejected`.
- For each page, `page.get_textpage().get_text_bounded()`. Join the pages with `"\n\n"`.
- Close the page, text page and document objects. Use `try/finally`.
- A `pdfium.PdfiumError` → status `unreadable`.

The results:
- Text that is empty after stripping → `no_text`.
- Text longer than `MAX_TEXT_CHARS` → keep the first `MAX_TEXT_CHARS` characters, status `truncated`.

### Service (`app/services/submissions.py`)

```python
def create_submission(session, deal_id, milestone_id, *, user_id, note, links, files: Sequence[tuple[str, bytes]], now) -> SubmissionRow
```

1. Lock the deal row first, then the milestone (the existing lock order).
2. Only the deal's freelancer may submit (`AccessDenied`).
3. Validate the note, the links and every file before writing anything. Use `FileRejected` or
   `ValueError` (the existing 422 handler).
4. A submission with no note, no links and no files → `ValueError("Send a note, a link or a file")`.
5. `round` = the milestone's highest round + 1.
6. Insert the rows.
7. Call the existing `perform_action(..., action=Action.SUBMIT, ...)` **in the same transaction**,
   so the state change and the stored work succeed or fail together.
8. Append the event `submission_created` with
   `{"submission_id", "milestone_id", "round", "files": [{"filename", "sha256", "size_bytes", "text_status"}], "links": n}`.
   Never put file text or the note in the event.

Two read functions, for members and admins:
- `list_submissions(session, deal_id, milestone_id, user_id)`: newest first.
- `get_submission(session, deal_id, submission_id, user_id)`.

### API (`app/api/submissions.py`, register it in `app/main.py`)

- `POST /deals/{deal_id}/milestones/{milestone_id}/submissions`, multipart form:
  - `note`: optional string;
  - `links`: repeated form field, optional;
  - `files`: repeated `UploadFile`, optional.

  Reads each file with a limit: read `MAX_FILE_BYTES + 1` bytes, and reject if there are more.
  Returns 201 `SubmissionOut`.
- `GET /deals/{deal_id}/milestones/{milestone_id}/submissions` → `list[SubmissionOut]`.
- `SubmissionOut` has:
  - `id`, `milestone_id`, `round`, `note`, `links`, `created_at`;
  - `files`: a list of `{id, filename, content_type, size_bytes, sha256, text_status, page_count, text_chars}`.

  **Never** return the bytes or the full text in the list.

The old `POST .../actions` with `submit` keeps working; nothing about it changes.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means `backend/app/...`.
Pydantic v2, SQLAlchemy 2.x, FastAPI with `UploadFile` and `Form`, `pypdfium2` (already installed;
use only `PdfDocument`, `len(pdf)`, `pdf[i]`, `page.get_textpage()`, `textpage.get_text_bounded()`,
`.close()` and `PdfiumError`). No other new dependencies. Do not write the migration.

**Read first and reuse:** `app/db/models.py`, `app/db/base.py` (`str_enum`), `app/services/milestones.py`
(`perform_action`, lock order), `app/services/contracts.py` (`AccessDenied`, `role_in_deal`),
`app/services/events.py`, `app/domain/state_machine.py`, `app/api/deals.py` and `app/api/deps.py`
(endpoint style), `app/main.py`, `app/schemas/api.py`, `tests/integration/conftest.py`, and one
existing milestone-action test in `tests/integration/`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/domain/submission.py` (new): `TextStatus` and the limits.
2. `backend/app/db/models.py`: add `SubmissionRow` and `SubmissionFileRow`. Nothing else changes.
3. `backend/app/services/file_text.py` (new) and `backend/app/services/submissions.py` (new).
4. `backend/app/api/submissions.py` (new). In `backend/app/main.py`, register the router only.
5. `backend/app/schemas/api.py`: add `SubmissionOut` and `SubmissionFileOut`. Nothing else changes.
6. Tests (fake data only). Build the PDFs in the tests with `pypdfium2`: make a new document,
   add a page and put text on it. If you are not sure the API can write text, keep a tiny
   hand-written valid PDF with the text "Fake logo delivered" as bytes in
   `backend/tests/fixtures/submissions/fake_text.pdf`. **Do not invent pypdfium2 functions.**
   - `backend/tests/unit/test_file_text.py`:
     - PDF text read; `no_text` for a PDF with an empty page;
     - `unreadable` for `%PDF-` followed by garbage;
     - a `.txt` that is not UTF-8 → `unreadable`;
     - a long text → `truncated`;
     - an `.exe` or a PNG → `FileRejected`;
     - a file named `.pdf` without `%PDF-` → `FileRejected`;
     - `safe_filename("../../etc/passwd")` → `passwd`.
   - `backend/tests/integration/test_submissions.py` (`db_session`, a fake funded JPY milestone):
     - `test_freelancer_submits_note_link_and_files` (rows saved, round 1, milestone `submitted`, event written without text);
     - `test_round_increments_after_revision`;
     - `test_client_cannot_submit`;
     - `test_empty_submission_rejected`;
     - `test_bad_file_rejects_whole_submission` (no rows, milestone status unchanged);
     - `test_link_must_be_http`;
     - `test_cannot_submit_unfunded_milestone`.
   - `backend/tests/integration/test_submissions_api.py`:
     - multipart 201 with a fake PDF and a link;
     - a file over 5 MB → 422;
     - list newest first, with no `data` or `text` keys;
     - stranger 403.

**Rules:** only these files. No `.env`. Never log the note, file text or file bytes. Ruff must
pass. Do not delete or weaken tests. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m7 submissions"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Review the migration:
- the enum CHECK constraint and the `round` check are present;
- `ON DELETE CASCADE` is on `submission_files.submission_id`;
- the column type is `bytea`.
