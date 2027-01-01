# Content-wave validation and release gates

Four articles are **unserved drafts** in `content/publications/pages.json`: `connect-claude`, `connect-chatgpt`, `share-context-claude-chatgpt`, `pdf-later-answer`. Do not change their status based on UI mocks, direct method results, a CLI connection or this worker's host application. The earlier RUG-239 useful method pages remain unchanged.

## Reproducible local baseline

The requested baseline `3e1e4e8c8e38c39db521fe5c6027b72a555a78b9` was inspected. B recommended an isolated snapshot rather than cherry-picking its integration chain. Validation uses the subsequent exact PR #427 head `a2d322d688e303a8d76a312bac1109a26be2c057`: B confirmed its two additions affect only fail-closed old-build admission compatibility and release metadata, not content paths. The snapshot directory retains its original name `/private/tmp/reef-content-3e1e4e8c`; its source was refreshed with the final head archive before tests. No integration commits were added to the retained content branch.

Create a fresh snapshot of that head, install locked dependencies there, and copy only this wave's test and synthetic fixture inputs into it:

```sh
# From the content worktree; choose an empty temporary target.
mkdir -p /private/tmp/reef-content-validation
git archive a2d322d688e303a8d76a312bac1109a26be2c057 | tar -x -C /private/tmp/reef-content-validation
mkdir -p /private/tmp/reef-content-validation/docs/content-wave
cp -R docs/content-wave/fixtures /private/tmp/reef-content-validation/docs/content-wave/
cp tests/test_content_wave.py /private/tmp/reef-content-validation/tests/
cp frontend/e2e/content-wave.capture.ts /private/tmp/reef-content-validation/frontend/e2e/
cd /private/tmp/reef-content-validation
uv sync --frozen
cd frontend
bun install --frozen-lockfile
bun run build
cd ..
REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test \
REEF_CONTENT_CAPTURE_DIR=/private/tmp/reef-content-final \
.venv/bin/pytest tests/test_content_wave.py -q
```

The database must be the dedicated `reef_plg_entry_test`, with existing repository test roles and extensions. The suite rebuilds that database's test schema; never point it at a shared development or production database. Root provisioned this missing dedicated database without changing global roles or other databases. Run one database suite at a time.

`tests/test_content_wave.py` uses real routes, PostgreSQL, stored text, PDFium/Tesseract child processing and direct recall/open methods. It substitutes object storage with the existing in-memory test store and seeds synthetic browser sessions. Browser checks bind only to loopback, use the actual compiled app and APIs, and do not intercept app requests. External authorization, real cloud storage and model answers are not exercised. A synthetic object-download route exists only inside the test process. No session tokens are written into the checked-in evidence.

Capture uses Chromium at 1280×900 and 390×900 CSS pixels. The latter is a responsive desktop-engine check, not a physical phone, Safari, installed PWA or provider mobile app. The videos open with a local-rehearsal title card. No browser check selects **Yes** without an assistant answer.

In the content worktree, these checks need no database mutations:

```sh
.venv/bin/python scripts/build_content_fixtures.py
.venv/bin/python scripts/build_publications.py --check
DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test \
.venv/bin/python -m unittest discover -s tests/publishing -v
cd frontend
bunx tsc --noEmit
```

The draft test renders all four into a disposable temporary tree to validate metadata and reserved inter-guide links; it never changes the real published inventory. Fixtures are deterministic synthetic PDFs generated from source, not third-party documents. The scanned file has image-only pages and no text layer.

## Remaining access: exact validation procedures

| Gap / required access | Execute this validation | Evidence to retain / pass condition |
| --- | --- | --- |
| RUG-240 Claude: a clean authorized Claude web account with an available custom connector slot; appropriate organization owner setup if managed; an authorized synthetic Reef identity and reachable existing approved endpoint | Record plan/role/client/date; open the Claude entry; save the scenario fact; add/authorize Reef using the actual current interface; start a fresh chat, enable Reef, ask the scenario question without its answer; inspect the tool result and original source; retry once after cancellation and once after an expired sign-in | Continuous provider + Reef recording, exact labels/auth choice, actual tool result, correct date/time with source, recovery returns to same entry; no real user data |
| RUG-240 ChatGPT: clean authorized Business owner/admin or Enterprise/Edu user with custom MCP creation permission on web; synthetic Reef identity | Follow the draft's web path and official source; create/test privately, without workspace publication; authorize Reef, inspect tools, open a fresh chat selecting Reef, ask and compare the scenario; test cancellation/expiry, wrong account and fresh-chat recovery | Actual plan/role/permission and web interface; correct cited answer; no CLI-only substitute; other plans and mobile setup remain unsupported/unverified unless official and observed evidence changes |
| Phone/desktop claims: actual authorized Claude/ChatGPT client/device for every combination claimed; physical phone browser/PWA for Reef | Record OS, app/browser version, plan and available controls; repeat authorization or supported reuse, fresh retrieval and original opening; for PWA, install locally where authorized and test file picker/cancel/reload | Separate observed results per combination, screenshots with invented data; do not generalize 390px Chromium to physical phone support |
| RUG-241: both independently validated consumer connections to the same synthetic Reef identity | In Claude save `lantern-decision.md`; in a fresh ChatGPT chat ask the question and inspect source; update via Claude, inspect saved version, then freshly retrieve via ChatGPT; reverse direction with `lantern-reverse-decision.md`; log save and result timestamps | Two directions, initial and updated results, actual tool calls, source/version, measured observation interval; record stale/no-tool outcomes rather than promise synchronization |
| RUG-242: current authorized deployment/account limits and reading enabled; working reader/OCR; supported connected assistant and original download access | Record app-reported file cap/account allowance and authorized operator-confirmed extraction configuration; upload each synthetic PDF to Personal; wait for its actual status; in a fresh provider chat ask the manual question; inspect page 1 and byte/source original; repeat physical phone upload and assistant-generated upload link | Actual transport/account limits, both PDF outcomes, page/source-backed answer, original opening, shared visibility warning and retry; no production setting change to force success |
| No authorized provider endpoint reachable from the test snapshot | Use an existing approved staging endpoint and identity, or obtain explicit authorization for a separate reachable test endpoint; do not expose loopback, configure DNS, buy accounts or alter production signup as part of this work | Record endpoint environment without credentials; local-only evidence stays local until approved access exists |

## Release procedure

1. Complete the missing supported-account tests. Record observed facts, failures and unsupported combinations; re-read the official URLs on the test date.
2. Reconcile canonical connection copy with the observed interface through the activation owner. In particular, do not claim every Claude chat starts knowing without an actual retrieval, or conflate the desktop MCP form with ChatGPT web.
3. Replace draft disclaimers with precise tested scope. Link the actual tested setup pages; choose captions and alt text from verified screenshots. Move only reviewed synthetic assets to the public site, never this entire evidence directory.
4. Name the real reviewer and date. Run publishing build/link/route checks and desktop/phone keyboard review after rendering; then seek the coordinator's release decision. Updating status does not deploy anything.
5. Keep existing measurement definitions: entry → connection/file processing → confirmed useful retrieval → week-two return. Local tests establish no conversion rate, retention, organic traffic, user success rate or uncoached trial.
