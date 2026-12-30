# RUG-237 — Preserve the visitor's goal into the first answer

Implemented a fixed frontend `entry` vocabulary and app-home routing to Connect or Add files. Activation auth returns carry only the safe token; missing input stays direct and malformed/repeated input becomes a fixed unknown marker. Assistant entries preselect the relevant assistant and remember an explicit change per account/entry. The existing source, question, answer-check and optional second-assistant flow is retained.

The PDF entry uses Add files, preserves the goal on cancel/retry, and links to Connect after a Personal upload. Connect reloads readable Personal files from the authenticated listing, offers source inspection/selection and older files, and supplies a fresh-conversation question. Reading delays, errors and unavailable sources offer retry, another file or a private fact. Shared-space permissions and explicit destination choices are unchanged.

The home page now leads with “Tell one assistant. Ask another.” It explains stored notes/files/decisions, starts with one assistant, rules out automatic access to private chats or vendor memory, offers first-answer/file/assistant entry actions and qualifies access availability. The existing visual direction and dynamic access notice remain intact.

Validation: 45 targeted unit tests passed across activation parsing, auth URL construction, Connect, AddFile and SignedOut; TypeScript and the production frontend build passed. Chromium browser coverage passed 17 scenarios across the new activation suite and existing Add files regressions at desktop and phone widths (1280/390), including a previously completed account entering for a different assistant. Screenshots were inspected; no horizontal overflow was found. Tests use synthetic data and mocked API/auth responses, not live accounts or content.

Commands run from `frontend/`:

```sh
bun test src/activationEntry.test.ts src/loginUrl.test.ts src/views/Connect.guided.test.tsx src/views/Connect.test.tsx src/views/AddFile.test.tsx src/views/SignedOut.test.tsx
bunx tsc --noEmit
bun run build
bunx playwright test e2e/activation-entry.pw.ts e2e/add-files.pw.ts --project=chromium --workers=1
```

The first sandboxed browser attempt could not bind a local server (`listen EPERM`); the authorized escalated run passed. Existing React act warnings remain in the unit output. `git diff --check` passed.

Deviations and remaining evidence: no public example/template flow was created, so the trip token offers a person's own fact and states that limitation. No expiring pending intent is stored; stale/unknown hints fall back safely, while real expired auth state needs C integration. A full reload reconstructs readable files rather than storing private file identity; the newest source is offered for inspection instead of remembering an older selection. The first file check uses Personal; shared uploads keep their ordinary space path. The combined first wave now validates admission/return-path handling, attribution, private fact saves and PDF extraction/retrieval through real local backend routes and PostgreSQL; only OIDC and object storage are replaced. This validates retrieved source passages, not a real assistant-generated answer. No claim is made about conversion, elapsed time or unassisted real-user success; the existing RUG-187 pilot remains open. The combined integration passed 419 backend tests, 36 focused frontend tests, 17 Chromium scenarios, TypeScript, production build and repository-wide Ruff checks; its complete migration chain ran in reef_plg_measure_test. External WorkOS, production data and the ten uncoached real-user trials remain untested. No production settings were changed.
