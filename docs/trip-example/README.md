# RUG-243: synthetic trip example and private copy

Implementation prepared for a separate stacked review PR. The `WouterDurnez/plg-trip-example` branch starts at PR #428's `WouterDurnez/plg-publishing` head `2c662160afceace15689e48b357a6620578fbae3`, which includes first-wave base `a2d322d688e303a8d76a312bac1109a26be2c057`. Runtime implementation is commit `5ebe535c0f03811edf3ce162230467d1b6071d11`; the review follow-up changes documentation only. PRs #427/#428/#429 remain unchanged. Root owns Linear, combined integration, retargeting and release; this PR does not authorize deployment or change collection/signup settings.

**Later combined integration:** #429 adds source-note sharing to Connect. `TripCopy` supplies the owned trip note to the existing `Connect` component through its initial source. Preserve #429's optional source-sharing controls and carry the owned note through that source contract when combining branches; public example text must never become an invitation or implicit share. Sharing remains optional and separately confirmed. This PR neither incorporates #429 nor requires its UI to read or copy the example.

## Existing capabilities audited

- **RUG-204 and artifact/public viewing:** read the issue and `artifacts.py`, `shares.py`, `web/public_shares.py` and `routes_shares.py`. Artifacts have versions and permissions; named/public sharing grants have live checks and revocation. A bearer public link is not permission to copy arbitrary underlying memory. There is no existing fixed-template-to-Personal copy operation. The example therefore never resolves a user artifact, share token, space, file or source supplied by a visitor. The signed-in preview reuses `ArtifactPreview`'s sanitized Markdown rendering; the public page reuses the site's publication stylesheet and safe Markdown rendering, without executable artifacts or a new rendering runtime.
- **Existing note storage:** reuse `save_engram` in a normal authenticated, CSRF-protected API transaction. The new note gets normal revisions, Personal RLS, search, export, deletion and the existing saved milestone. No new durable table, migration, permission grant or retention category is needed.
- **RUG-188/RUG-189:** inspected their recorded criteria and existing private share/invitation boundaries. Those flows own exact-material sharing confirmation, recipient authorization and delivery. The page links no private invitation and creates no membership; its expandable collaboration exercise requires a separate explicit share after first success. The base has the two-step assistant sharing method and space membership controls; the newer note-level sharing UI belongs to C's later PR #429, and is not claimed as present here. Its App/Connect additions remain separate integration hunks and must be preserved.

## Behavior and boundaries

`/examples/trip` renders only reviewed constants from `reef.trip_example`: the invented North Quay plan, the wind-related decision and the full synthetic visitor-note source. Queries do not select content. The page works without JavaScript or an assistant and includes a manual source-check exercise. A fixed source anchor replaces a private attachment link. `/site/example-trip.html` redirects to the canonical route, so the raw template cannot bypass withdrawal. The example has `no-store`, `no-referrer` and `noindex`; it is not added to the sitemap or public guide index in this implementation.

“Use this as a starting point” opens `/app/example-trip?entry=example-trip`. The existing auth return contract carries only the fixed hint. `GET /api/examples/trip` previews the exact copyable text and any existing owned copy; it never creates a note. The page explains Personal ownership, assistant access, absence of people/permissions/private links and original immutability. Cancel simply returns to the public example.

Only `POST /api/examples/trip/copy` with exactly `{revision, confirm: true}` writes. The server rechecks public/copyable state and revision, derives the destination and material itself, and rejects arbitrary source/body/space fields. A per-owner/edition transaction lock plus a deterministic note identity makes concurrent clicks, lost-response retries and later revisits return one copy without overwriting its edits. No identity from the example is imported. The public original is code-owned and immutable from these APIs. After confirmation, opening/editing/exporting/deleting uses existing note controls; connecting an assistant is optional and reuses the existing Connect source/question/comparison flow. No new Connect behavior or invitation implementation was added.

The fixed `example-trip` entry flows into existing signup attribution, and an intentional copy invokes the standard saved milestone. Public reading and preview do not create signup, copy, invitation or collaborator events. Existing-user attribution and all auth/measurement semantics are unchanged. No anonymous visit counter or new copy-event ledger was added; signup/save/retrieval/return metrics alone cannot establish the complete anonymous visit → copy conversion rate. That measurement limitation is explicit rather than introducing a new tracking schema.

## Withdrawal, deletion and edition changes

The example is intentionally code-owned, not an operator UI or a hosted-user-content catalog. Set `PUBLISHED = False` to withdraw page, preview and new confirmations (410); removing the public template also stops all three paths. Set `COPYABLE = False` to retain reading while removing the action and rejecting confirmations (403). Release those changes through normal reviewed deployment; this worker changed no live setting. Bump `REVISION` whenever changing the copyable body, so an already-open old preview receives 409 and must be reviewed again. Each edition can have one copy per owner; a new edition requires a new confirmation.

Withdrawal never revokes a confirmed user's independently owned note. A user can delete the copy and its revisions through normal controls; preview after deletion stays read-only. A later explicit confirmation can create it again. Account deletion and exports follow ordinary Personal note lifecycle. There is no extra copy ledger or retention residue to maintain. Note paths contain an opaque derived identifier, never collaborator identities; that identifier is not an access credential.

## Validation and evidence

Run only against the dedicated local database (fixtures recreate its schema):

```sh
REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test \
REEF_TRIP_CAPTURE_DIR=/private/tmp/reef-trip-evidence \
.venv/bin/pytest -q tests/test_trip_example.py tests/test_trip_example_browser.py \
  tests/test_plg_integration.py tests/test_web_static.py tests/publishing
```

Result: **91 passed, 94 subtests passed**. This includes 13 new trip API cases, two actual browser scenarios and the existing combined first-wave/auth/static/publishing checks. The trip API cases cover fixed anonymous reading, denied private/unknown sources, authentication/CSRF, read-only preview/cancel, rejected source/destination/body injection, expired revision, five concurrent confirmations, edited-copy preservation, immutable original, another identity's denial, fresh direct-tool recall/open, export/delete, withdrawal/copy revocation, and real new/existing account routes. Only the external OIDC provider is substituted in the signup tests; admission, session, API, database and entry attribution are real local code.

Final integration refinements refresh the app index after copy, keep the publisher's `example-trip` action aligned with the new route, and preserve styled phone-width withdrawal recovery. The **15-case trip API/browser rerun passed**, including opening the actual owned-note page; the **14 standalone publication checks passed** without changing generated output. An additional removed-template regression brings the trip API suite to **14 passing cases**, rerun after the removal guard. These are overlapping runs, not additive totals. The affected component/helper tests were rerun (**7 passed**), and TypeScript/build/lint/format remained green. No changes were made to Connect itself, so C's later source-sharing additions remain independent.

`bun test src/views/TripExample.test.tsx src/activationEntry.test.ts src/views/Connect.test.tsx`: **11 passed**. Unit tests use explicit stubbed responses for pending duplicate clicks, lost response/retry, revoked copying, preview/cancel and edited-copy refresh. TypeScript, full frontend build, targeted Python lint/format and diff checks pass. The existing Connect tests emit React act warnings; no test fails. The release reader accepts the new short `kind: added` fragment together with the existing fragments. The public builder's `--check` stays unchanged.

The browser harness runs the real compiled frontend and registered API on loopback with PostgreSQL, a seeded synthetic session, and no API stubs. It checks public reading, keyboard skip, preview/cancel, confirmation, reload without duplication, optional first-answer question and no horizontal overflow at 1280/390 CSS pixels. It does not navigate a provider, confirm an assistant answer or model a physical phone. Reproduce after `cd frontend && bun run build`; Node with TypeScript stripping and Playwright Chromium must be installed. The two capture cases are opt-in and skipped in ordinary CI, while API and component regressions run normally.

Selected local captures (all synthetic; no credentials or private user documents):

![Local desktop rendering of the fixed invented public trip; no assistant was connected.](assets/trip-1280-public.png)

![Local phone-width signed-in preview before confirmation, using a seeded synthetic identity; no copy yet.](assets/trip-390-preview.png)

[Capture manifest](assets/manifest.json) records hashes and limitations. Full local captures and sanitized observations remain in `/private/tmp/reef-trip-evidence`; nothing in this docs directory is a served public asset.

## Remaining evidence

No uncoached visitor or growth trial was run. No real Claude/ChatGPT authorization, cross-provider retrieval, verified useful model answer, week-two retention or physical-device behavior is established. To validate the collaboration exercise, use two authorized synthetic Reef accounts, the existing explicit private sharing/invitation ceremony, and two supported consumer clients: first verify one assistant against its source, share only the reviewed note, then have the authorized recipient ask the same question and inspect the shared source while a private control note stays inaccessible. Remove the recipient and verify access is denied. Record actual clients/plans/devices, failures and observed results before publishing any provider demonstration. RUG-188/189 own that delivery/recipient flow; this task does not replace it.
