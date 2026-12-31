# Publishing review handoff — RUG-239/240/241/242

## Integration boundary

This is a separate publishing review branch, `WouterDurnez/plg-publishing`, stacked on PR #427's `WouterDurnez/plg-measure` branch at exact base `a2d322d688e303a8d76a312bac1109a26be2c057`. The original `WouterDurnez/plg-entry` branch remains at `af3c202b`; its history was not rewritten. The PR description records the final review head. Root owns merging, retargeting after #427, release and Linear updates.

The requested commits applied in order without conflicts:

| Source commit | Integrated commit | Scope |
| --- | --- | --- |
| `80076d58` | `555ea02f` | Publishing foundation and two introductory articles |
| `908ef47d` | `9c39c161` | Valid foundation release fragment; complete original report retained under docs |
| `901778d9` | `61df38b5` | Four unserved practical drafts and synthetic fixtures |
| `af3c202b` | `194072a0` | Local Reef/OCR/browser evidence and draft completion reports |

Optional tooling commit `54c32832` is omitted: no required check depends on its Geist exception. The existing site typography is intentionally retained. The final integration follow-up only adds CI selection coverage, explicit draft/evidence 404 checks, a WebKit test-key correction and this review documentation. The `static.py` diff is eight publishing-only lines: import, asset guards and route registration. Admission rendering/copy, auth, measurement, private-app activation and privacy files are unchanged from the first-wave base.

## Reviewable output

Only `/guides`, `/comparisons`, `/guides/check-an-answer` and `/comparisons/evaluate-memory-tools` are generated and allowlisted. The two introductory articles retain their explicit verification limits. None has been deployed by this task.

Claude setup, ChatGPT setup, cross-assistant saved decisions and PDF-to-later-answer remain `status: draft`: no route, generated article, search entry or sitemap entry. Fixtures, screenshots, silent rehearsal clips and sanitized evidence stay outside the served tree. All 14 capture files match their original manifest checksums, sizes and local/synthetic captions; text evidence contains no credential signatures. Inputs are the invented Lantern scenario, seeded test identities and a local in-memory object store, with no private user documents or provider credentials. This review reuses those previously inspected captures without recapturing or altering their provenance.

## Integration validation

- `REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test .venv/bin/pytest -q tests/test_web_static.py tests/publishing`: **64 passed, 94 subtests passed**. This exercises the actual combined `static.py`, existing admission rendering, canonical routing and every draft/evidence asset's 404 boundary against the dedicated local database.
- `.venv/bin/python -m unittest discover -s tests/publishing -v`: **14 passed**. Builder output, draft exclusion, disposable previews, links/metadata, source isolation and real ASGI registration pass. The independent sandbox run emits the existing optional database-version probe warning; the database-backed pytest run passes normally.
- `.venv/bin/python -m unittest discover -s scripts/ci -v`: **16 passed**. Content, templates, builder and publication assets now explicitly select backend and browser jobs. This fixes CSS/JS-only changes previously skipping browser checks; pytest already discovers the builder and route checks. Unrelated paths and required gate behavior are unchanged.
- `bunx tsc --noEmit -p tsconfig.json`, `bun run build`, publication builder `--check`, targeted Python lint/format and `git diff --check`: passed. Repository release reader accepts **all five fragments**, including the foundation's short `kind: added` fragment.
- Publication Playwright scenarios: Chromium **6/6**, Firefox **6/6**, WebKit **6/6** across 1280/390 CSS pixels. The initial full run passed 16/18; two WebKit keyboard tests incorrectly used Tab for links. A tiny browser fixture confirmed Option+Tab is required, matching the existing folder test convention. Both affected cases passed after correcting the key; the other 16 were not needlessly rerun. Checks cover search/empty state, keyboard skip and outline, readable source/limits, dark mode, no-JavaScript navigation, Home/Docs links, no overflow and a labelled synthetic activation boundary. The 390px article capture was visually inspected.

Prior evidence against the same exact first-wave base remains applicable: 12 combined backend cases; 13 content cases (five real PDF/OCR pipeline, two decision/update and six real local Reef browser scenarios); and 18 targeted decision/limit/recovery cases. See [the recorded commands and outcomes](content-wave/limits-and-results.md). These are separate runs with some overlap, not an additive count of unique tests. The full backend/frontend suites and remote CI are left to the PR checks; no new provider or physical-device evidence is claimed.

## Updated ticket descriptions for root

### RUG-239

Prepared the publishing foundation for review on a separate branch stacked on #427. Markdown plus required review metadata generates stable, crawlable public hubs and two evidence-limited introductory articles, with local search, canonical URLs, sitemap entries and fixed-token actions. Publishing logic stays in its own module; the small actual-static integration preserves admission and first-wave behavior. All combined route tests, generated output, release fragments and desktop/phone-width browser scenarios pass. Added narrowly scoped CI coverage for publication asset changes and explicit non-serving checks for every draft and evidence asset. The original implementation report remains [available in full](publishing-foundation-completion.md).

Deviations: a small compiler was needed because no article pipeline existed; the practical guides remain drafts and the optional typography-tooling commit is omitted. The WebKit test was corrected to use its actual keyboard convention. Search Console property ownership/access, real traffic and indexing outcomes remain unknown. This is reviewable implementation, not deployment or verified SEO performance.

### RUG-240

Integrated the separate Claude and ChatGPT setup drafts, current official-source review, account/client recovery matrices, synthetic fact and local Reef screenshots/clips into the publishing review. Real local API/database/browser evidence covers saving, source comparison, cancellation and retry at desktop/phone widths; all draft routes and assets remain unserved. First-assistant success stays primary and a second assistant is optional. [The detailed completion description](content-wave/RUG-240-completion.md) and [executable validation procedure](content-wave/validation.md) identify the remaining steps.

Deviations: consumer-provider authorization, tool use and useful answers were not observed; source documentation and seeded local sessions cannot replace them. Publication still needs an authorized clean Claude account/connector slot, a supported ChatGPT web workspace role allowed to create/test custom MCP connections, an approved reachable synthetic Reef endpoint, and the actual clients/devices claimed. Existing connection-copy discrepancies require the activation owner's observed-provider review before publication. No provider, physical-phone or live-user success is claimed.

### RUG-241

Integrated the unserved cross-assistant draft and invented violet-to-amber decision/update exercise. Two real local writer paths and fresh direct-tool readers verify the stored current version and Personal isolation; sanitized transcripts and a reverse-direction procedure accompany the draft. These demonstrate Reef storage/read semantics, not Claude-to-ChatGPT retrieval. [The detailed report](content-wave/RUG-241-completion.md) preserves the evidence and recovery requirements.

Deviations: publication and the actual cross-provider demo remain pending. Two authorized, independently verified consumer clients must use the same synthetic Reef identity and execute the recorded save, fresh read, update and reverse-direction sequence, inspecting source/version and recording observed timing. No provider propagation guarantee, second-assistant success, retention or referral effect was measured.

### RUG-242

Integrated the unserved PDF guide, deterministic readable/scanned manuals and local pipeline evidence. Real PDFium/Tesseract processing, page/source retrieval, original-byte preservation and read/partial/encrypted/disabled outcomes are documented alongside actual code defaults and tested quota, permission and retry limits. Local desktop/phone-width Reef captures cover Add files and the real tool-generated upload-link form. [The detailed report](content-wave/RUG-242-completion.md) separates local defaults and processing from deployment behavior.

Deviations: no new OCR feature was added and no universal extraction claim is made. Publication still needs authorized effective deployment/account settings, a working reader and original download on that environment, one supported provider returning a later answer with the right page/source, and physical phone/PWA/file-picker verification for mobile claims. Local OCR and API results do not establish that final assistant answer. No signup rollout, merge, production setting, external article publication or Linear write was performed.
