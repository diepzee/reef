# Whole-text reading allowance — RUG-247

Base: `41d8be580beb39c4acc80ac15c6ad01afdef17a2`.

Whole-text reading currently checks that some daily allowance remains, then stores every parsed part up to the file ceiling. With one page remaining, a five-part Word file stores five and marks itself complete. This was reproduced using synthetic local PostgreSQL data during public signup cost preparation.

## Acceptance criteria

- Pass the remaining ordinary plus eligible first-drop allowance into whole-text reading.
- Save and charge only missing parts within that allowance; retain waiting status and worker continuation until all permitted parts are stored.
- Preserve page numbers/content, per-file/page-character ceilings, final Read versus Partly read, and existing Jumpstart bonus accounting.
- Demonstrate a failing near-exhaustion regression before the fix, then passing resumable and adjacent tests.
- Keep auth, ingress, shared budgets/schema and production settings out of scope; no opening, merge or deployment is implied.

## Implementation and evidence

The isolated branch passes the existing calculated allowance to `_read_whole`, skips page numbers already stored, and keeps only missing parts that fit. Unfinished reading uses the existing waiting/requeue path. Subsequent jobs reparse the immutable original and resume without dropping parts or charging saved pages again.

Two real DOCX regression cases failed on the original code (one remaining page stored two or five parts); both pass after the change. They exercise the real worker retry path, renewed daily allowance, exact content/number preservation and both final statuses. The prior Jumpstart test explicitly enshrined overshoot; it now verifies one bonus plus one daily page, waiting, refusal while exhausted and later completion without a second bonus charge.

Adjacent local results: 141 passed; two unrelated HEIC tests failed because the installed macOS libheif references missing libx265.217.dylib. No image pipeline code or assertions were changed. Tests used only reef_plg_entry_test and synthetic fixtures/in-memory object storage.

## Deviations and limits

Whole-text parsing still reads the original in one bounded child; continuation may repeat parsing. This fixes saved-page allowance accounting, not an attempted CPU/global cost ceiling or concurrent worker reservation race. Shared request, upload-turnover, history and attempted-work budgets remain separate work. Hosted checks and review are pending; no deployment or production change occurred.


## Reproduction and validation commands

All database tests use the dedicated synthetic database only.

```sh
REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test uv run pytest tests/test_file_reading.py -k whole_text_resumes -q
REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test uv run pytest tests/test_file_reading.py tests/test_jumpstart.py tests/test_jumpstart_review.py tests/test_reading_formats.py -q
uv run ruff check src/reef/filetext.py tests/test_file_reading.py tests/test_jumpstart.py
uv run ruff format --check src/reef/filetext.py tests/test_file_reading.py tests/test_jumpstart.py
```

Before fix: two new cases failed at the saved-page count (two/five instead of one). After fix: both passed. Adjacent suite: 141 passed, two HEIC environment failures, 46.33 seconds. This includes real local DOCX/PDF parsing, worker retry, file deletion/access loss, parse failures, existing page/file limits, ordinary full-file completion and Jumpstart removal/bonus compatibility. Formatting/lint and release-fragment parsing pass. No broad suite rerun or local library repair is included because the only remaining failures are unrelated missing native dependencies.

No provider, browser or physical-device checks are required for this backend-only change, and none are claimed. No new counters, schema, queues, UI, auth or resource settings are introduced. A separate public-work resource proposal is held outside this PR for the coordinator and shared-budget implementation owner.
