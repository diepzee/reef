# Local results and limits / 30 December 2026

Baseline: exact PR #427 head `a2d322d688e303a8d76a312bac1109a26be2c057`, in an isolated archive checkout. Database: `reef_plg_entry_test` only. No production settings or account limits were read or changed. `provider-sources.md` records external documentation; this file records code/tests and local observations.

The final complete new evidence suite passed **13 tests** (5 PDF processing, 2 decision-write/read and 6 real local browser cases). The capture suite uses the exact PR-head compiled frontend; selected captures were visually inspected at both viewport sizes, and every capture asserts no horizontal overflow.

## What the tests establish

| Check | Observed result | Boundary of the evidence |
| --- | --- | --- |
| Existing combined admission → source → retrieval → attribution suite | 12 tests passed | Actual local database/auth-route contract; OIDC and object storage are substitutes, not provider authorization |
| Readable Lantern PDF | 2 pages, `read`, `pdf-text` / PDFium; page 1 exact passage includes shelf 7 and 16:30; direct recall/open returns it | Actual parser, job, stored pages and search; no model answer |
| Image-only Lantern PDF | 2 pages, `read`, Tesseract 5.5.4 with `nld+fra+eng`; expected page-1 passage recovered | Actual local OCR of this clean synthetic scan; no guarantee for handwriting, arbitrary scans, other workers or languages |
| Same readable PDF with one-page cap | `partly_read`; only first page stored | Real configured-cap enforcement, not a claim that the default is one page |
| Password-locked synthetic PDF | `unreadable`, `Encrypted`; original still stored | No password recovery or unsupported extraction claim |
| Reading disabled | Stored original; text status null | Source default is disabled; upload alone is not processing success |
| Original source | API returns authorized original redirect; local object delivery yields byte-identical uploaded PDF in browser | In-memory object-store substitute, not real S3/network retention validation |
| Decision save/update | Web writes and direct assistant-method writes both expose versions 1 and 2 to two fresh direct-tool callers; another identity cannot read the Personal note | No Claude ↔ ChatGPT session, caching, propagation delay or model behavior measured |
| Reef browser | Six successful scenarios use the real compiled app/API; Claude and ChatGPT instruction selection, saved fact, comparison/retry, Personal/shared warning, upload/cancel, readable source, refresh and later question at 1280/390 CSS pixels; two scenarios use the actual assistant-generated upload link and scanned PDF | Synthetic pre-existing session; no real OIDC, provider screen, assistant answer, physical phone or PWA installation |

No local browser check selects **Yes**: no assistant answer was obtained. The API integration test's synthetic confirmation is a route/measurement assertion, not a user trial. No week-two behavior, growth outcome or time-to-value was observed.

## Configured defaults versus effective limits

| Source | Repository default | Validation / meaning |
| --- | --- | --- |
| `src/reef/config.py`, `FileSettings.max_bytes` | 100,000,000 bytes (100 decimal MB) | Existing web upload tests accept the exact boundary through supported transport paths; over-limit storage is refused. App `/api/folders` supplies the effective cap before selection. |
| `src/reef/storage_schema.py`, `DEFAULT_LIMIT` | 5,000,000,000 bytes (5 decimal GB) | Existing quota tests confirm default, exact remaining-space refusal, reservation release after failed/cancelled storage, shared owner charging and account-only disclosure. Actual per-account allowance can differ. |
| `ReadingSettings.enabled` | false | Tests explicitly enable it for positive cases and verify disabled behavior separately. No production enablement inferred. |
| `pages_per_file` / `page_chars` | 200 pages / 20,000 characters per page | Real capped manual case; existing character-cutoff test exercises a reduced 1,000-character cap. Pages beyond the cap are not evidence for an answer. |
| `pages_per_job` / `daily_pages` | 10 / 2,000 | Source defaults; existing spent-allowance test verifies requeue behavior rather than fabricating a production backlog. |
| `retry_seconds` / `page_seconds` | 21,600 seconds / 60 seconds | Daily-budget retry default and per-page bound; existing timeout test verifies unreadable failure. Scan rendering and OCR share the page's time allowance. |
| `languages` / `dpi` | `nld+fra+eng` / 200 | Actual OCR run used these values; missing-language test verifies an infrastructure problem is not blamed on the file. |
| `FileSettings.signed_url_ttl_seconds` | 300 seconds | Source default. Reopen through Reef for a new authorized link; do not make a public guide action from a temporary signed URL. |

Account storage covers current owned content and stored originals, not duplicated charges for extracted text/thumbnails. Readings are asynchronous and bounded; the source can remain available when its text cannot be used. The article distinguishes `waiting`, `read`, `partly_read`, `unreadable` and disabled reading. Do not promise universal OCR or unlimited extraction.

## Commands used for factual limit evidence

In the isolated snapshot with `REEF_TEST_DATABASE_URL` set to the dedicated URL:

```sh
.venv/bin/pytest tests/test_plg_integration.py -q
.venv/bin/pytest tests/test_content_wave.py::test_manual_processing_and_source -q
.venv/bin/pytest tests/test_content_wave.py::test_decision_update_is_visible_to_a_new_tool_session \
 tests/test_web_add_files.py::test_a_hundred_mb_file_is_kept_whole \
 tests/test_web_add_files.py::test_over_a_hundred_mb_is_refused_without_storing \
 tests/test_web_add_files.py::test_the_app_learns_the_limit_before_it_sends \
 tests/test_web_add_files.py::test_who_may_not_write_cannot_add_a_file \
 tests/test_web_add_files.py::test_store_file_without_bytes_gives_a_link \
 tests/test_web_add_files.py::test_no_link_to_where_the_person_may_not_write \
 tests/test_storage_quota.py::test_default_and_shared_charge_owner_once \
 tests/test_storage_quota.py::test_exact_boundary_and_http_refusal_without_object \
 tests/test_storage_quota.py::test_failed_or_cancelled_put_releases_reservation \
 tests/test_storage_quota.py::test_folder_response_discloses_only_callers_account_usage \
 tests/test_file_reading.py::test_a_spent_allowance_requeues_the_file_for_later \
 tests/test_file_reading.py::test_a_page_that_runs_out_of_time_makes_the_file_unreadable \
 tests/test_reading_pages.py::test_a_text_layer_is_cut_to_the_page_size \
 tests/test_reading_pages.py::test_a_missing_language_is_not_the_files_fault -q
```

The final command passed 18 parametrized cases: 2 new decision cases and 16 existing limit/permission/recovery cases. New manual tests passed all 5 variants. New publication checks plus the foundation suite passed 13 tests; generated public outputs remain byte-current. TypeScript and targeted Python lint/format checks cover the capture and fixture code.

Initial evidence-harness failures were corrected without changing product code: note opens return `body` while file opens return `text`; Playwright API requests under Bun hit a cookie-redirect compatibility error, so capture now runs under Node and verifies original bytes through the actual browser fetch; screenshot capture waits for view transitions to settle. These were harness defects, not successful product observations. Only final successful capture outputs belong in the evidence directory.
