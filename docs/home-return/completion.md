# RUG-245 — Home file preview implementation

Home file shortcuts now open the existing FilePreview, with its reading status, extracted-text view and original-file action. Notes still navigate as before; Home sections, ordering and counts are unchanged. This follows the narrow obstacle documented in the [pre-implementation audit](audit.md), not a redesign or a verified retention intervention.

## Implementation

- A read-only `/api/files/metadata?space=…&key=…` route resolves the exact current authorized file, using the existing attachment lookup and list metadata serializer. It does not search by filename, add permissions, fetch the original, record a use or write analytics. Missing, removed, incomplete and inaccessible sources return the same no-store 404. Responses use the normal authenticated transaction/session pipeline.
- Home's file buttons load fresh metadata when opened and when focus/visibility returns. Loading replaces previous content; ordered requests and cleanup prevent a late response from restoring stale content. A text-read 404 between metadata and content clears the whole preview. Refusal offers close/retry without echoing new metadata; the original-file action retains its own existing authorization check.
- The existing desktop panel and phone overlay remain. Focus moves to Close; Escape/Close restores the shortcut, or search if that shortcut disappeared. The phone preview makes the covered Home inert and contains Tab/Shift+Tab. Single-file Home previews hide list stepping controls; existing list previews keep stepping, tagging and move behavior. Home's preview is read-only and links to the existing space for broader management.
- No schema, independent tracking or measurement changes. A preview is not counted as deliberate reuse or a useful answer. Opening the original retains its existing behavior.

Base: current main was verified as `80bd62bc622c566d2706a00c938c4527bf285a33` before branching. The separate branch is `WouterDurnez/home-file-preview`; publishing, trip, first-wave and sharing work are not included.

## Validation

- 42 affected backend tests passed across new file metadata, Home and library behavior in **reef_plg_entry_test**. After adding the mid-lookup disappearance guard, all 9 focused metadata cases passed again. They cover exact keys despite identical filenames, fresh status/renames, read/waiting/unreadable/partial states, authentication, wrong spaces/accounts, revoked membership, missing/deleted/incomplete files, no-store responses and unchanged usage counts.
- 62 affected frontend tests passed across Home, HomeFilePreview, ItemList, Home helpers and file helpers. Coverage includes delayed/refused responses, content-read revocation, retries, keyboard focus, phone containment and existing list actions.
- 18 focused browser checks passed across Chromium, Firefox and WebKit at 1280 and 390 CSS-pixel widths, using synthetic API fixtures. They cover readable/waiting/unreadable statuses, fresh renamed metadata, original-file links, Escape/Close/Tab focus, unavailable-source clearing, empty Home, note destinations, counts and overflow.
- An additional actual-backend Chromium capture used the same dedicated database and synthetic authenticated accounts. Readable, waiting and unreadable files displayed their real fixture metadata/text; deletion refused a stale shortcut; real membership removal returned 200 and a simulated return-focus event cleared the revoked preview. Screenshots are in [evidence](evidence/manifest.json), with scope captions and hashes. The local browser and server were stopped and temporary synthetic cookie files removed.
- TypeScript, production build, affected Ruff checks/format, release-fragment reader and diff checks passed. Existing React act/logfire assertion-rewrite warnings remain. The first browser run's note-link assertion omitted the existing `/app` basename; correcting that test expectation produced the passing run, without changing navigation.

Commands:

```sh
PYTHONPATH=src REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test python scripts/run_tests.py tests/test_home_file_preview.py tests/test_library.py tests/test_home.py -q
cd frontend
bun test src/components/HomeFilePreview.test.tsx src/views/Home.test.tsx src/components/ItemList.test.tsx src/home.test.ts src/libraryFile.test.ts
bunx tsc --noEmit
bun run build
./node_modules/.bin/playwright test e2e/home-file-preview.pw.ts
```

The local capture harness and its logs remain in `/private/tmp/reef-home-preview`; it is validation scaffolding, not shipped code. The committed browser suite is selected by existing CI's frontend/browser checks; no workflow changes were needed.

## Deviations and remaining validation

This implements one locally evidenced return-use improvement. The secondary raw `not_found` note recovery finding remains documented in the audit and intentionally outside this change. A narrow metadata endpoint was needed because Home's bounded summaries lack the full preview shape and a filename search cannot safely identify one file. It reuses existing serializers/permissions rather than adding schema or a second file model.

File reading states/text, historic access dates and client labels in the fixtures are synthetic. No provider authorization, new OCR validation, physical-device trial, uncoached-user success or production baseline was performed. Browser focus was explicitly dispatched for the actual-backend revocation recheck; automated tab selection is not evidence of physical foreground/background behavior.

The [cohort plan](cohort-plan.md) remains pending an authorized rollout, continuous collection and observed users. RUG-238 acquisition attribution is not Home exposure; RUG-190's invitation-source opens do not instrument ordinary Home file previews. No pre/post numbers or retention improvement are claimed. Keep successful deliberate reuse and optional useful-answer confirmation separate from page opens. Root owns Linear updates, merge, rollout and the keep/revise/stop decision after comparable mature cohorts and observed-user evidence.
