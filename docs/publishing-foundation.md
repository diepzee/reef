# Publishing useful Reef guides

RUG-239 extends the existing public HTML site. It does not introduce a CMS, an external publishing service or a new runtime Markdown renderer. The current `/docs` reference, fonts, palette, static asset handling and Docker `COPY site` deployment remain in use. The builder produces committed HTML so the deployed image needs no content compiler or editorial sources.

## Direction and scope

This is a Read surface for someone trying a specific task. It inherits the existing docs composition: Geist type, light/dark neutral surfaces, orange links, a narrow reading column and a desktop outline that collapses on phones. Titles, evidence limits and the intended result precede the steps. Search, headings, ordinary links and a source check carry the page; no new illustrations or animation are needed. Keyboard focus, a skip link, wrapping tables and no-JavaScript reading are part of the finished surface.

The initial useful pages are:

- `/guides`: a searchable directory of the published guide and comparison content.
- `/guides/check-an-answer`: the vendor-neutral RUG-187 first-answer method, checked against the existing frontend and synthetic browser tests; it explicitly does not certify live retrieval or admission.
- `/comparisons`: a task-based comparison home.
- `/comparisons/evaluate-memory-tools`: an evidence worksheet and repeatable method, explicitly not a competitor ranking or tested head-to-head result.

These are local deliverables, not an external publication. RUG-240 client setup pages, RUG-241 demonstrations, RUG-242 file behavior and RUG-244 product comparisons need their own evidence before publication.

## Add or revise a page

1. Write a Markdown body under `content/publications/`. Use `##` headings; the template owns the page title. Show the problem, steps, result to inspect and failure recovery. Use synthetic data for examples. Content images need descriptive alt text and a source/provenance record; never publish credentials, private filenames or customer screenshots.
2. Add metadata in `content/publications/pages.json`, initially `status: draft`. Choose `section: guides` or `comparisons` and a stable lowercase slug. Drafts are not rendered, linked, searched, included in the route inventory or added to the sitemap. Their source is outside the public directory.
3. Before changing to `published`, record the actual author, reviewer, `verified_on`, `updated_on`, verification scope, supported clients/plans and limits, public sources, and one fixed `entry` with its action label. The initial pages identify AI assistance and Codex review; they do not imply an independent human or live-product review. Future pages must name the reviewer who actually did the work.
4. Verify the described result in the relevant supported client/account. Record build, device, plan, test date, exact input, observed output and source. Mark partial or simulated evidence explicitly; do not turn a mocked UI check into a connector-support claim. Ask a second person to follow connection guides before calling them unassisted instructions. Save that evidence in a development-only document under `docs/`, not in public source URLs.
5. Run the builder, link/route checks and browser checks below. Review source and generated HTML together. Commit both. Normal review and release decisions still belong to the coordinator; the builder never deploys anything.

Metadata fields are exemplified by the two real records. `verified_on` is the date the stated verification was done; `updated_on` is the date of the latest substantive content change. Neither is stamped from build time. Future dates, missing metadata, unsupported entry tokens, unsafe body paths, missing source lists, broken internal links/anchors and missing image alternatives fail before output is written.

Use the shared `entry` vocabulary from `frontend/src/activationEntry.ts`. The publisher tests that its allowlist matches. It creates `/app/add?entry=guide-pdf` for file entry, and `/app/connect?entry=…` for the other workflows. Do not put titles, questions, filenames or identities in these URLs. Entry chooses a suggested workflow; it grants no access. Each action states that access may need an invitation.

## Build and preview

From the repository root:

```sh
uv run python scripts/build_publications.py
uv run python scripts/build_publications.py --check
DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_entry_test uv run python -m unittest discover -s tests/publishing -v
uv run ruff check scripts/build_publications.py src/reef/web/publications.py src/reef/web/static.py tests/publishing
uv run ruff format --check scripts/build_publications.py src/reef/web/publications.py src/reef/web/static.py tests/publishing
```

The standalone unittest run uses temporary content and in-process ASGI routes; it does not run the database-clearing pytest fixtures. Importing the existing static module may attempt Piccolo's server-version probe; the URL above confines that to the dedicated test database. The test itself does not mutate a database. The regular pytest CI suite also discovers these tests and checks that committed generated output is current.

After Python dependencies and the existing frontend dependencies/build are available:

```sh
cd frontend
bunx tsc --noEmit
bunx playwright test e2e/publications.pw.ts --project=chromium --workers=1
```

The browser suite serves committed generated HTML and assets from a small Node fixture on a free loopback port, then stops it afterward. This keeps it compatible with the existing Playwright CI job without introducing Python/backend services there. The standalone ASGI tests exercise the real Python route module and canonical/404 behavior. The final browser action is intercepted at a synthetic sign-in boundary; real signup and connector authorization remain integration tests. Screenshots are saved in the system temporary directory as `reef-guides-*`, `reef-guide-article-*` and `reef-comparison-*`.

## Route and indexing behavior

`scripts/build_publications.py` builds HTML, search text, `site/publications/routes.json` and `site/sitemap.xml` together. The small runtime module `src/reef/web/publications.py` serves only route/file pairs matching the generated inventory, with `no-cache` HTML. Missing pages return 404 rather than the app shell. Trailing slashes and `/site/publications/...html` copies redirect to the clean URL. The inventory, unlisted files, drafts, path aliases and symlink escapes are not exposed through the site asset route.

The registration patch in `static.py` is limited to the publication import, asset canonicalization/guard and `register_publication_routes(mcp)`. Admission rendering and signup copy are untouched. Integrate these hunks around C's admission changes; do not replace that file wholesale.

Canonical links, Open Graph URLs, descriptive titles, a single H1 and ordinary crawlable navigation are generated consistently. The site keeps its existing five canonical pages, plus the four useful publication routes. The sitemap excludes app/API/private/share paths, drafts, duplicate HTML aliases and search input. Editorial article dates supply `lastmod`; legacy pages and hubs have no fabricated modification date. A sitemap is discovery metadata, not evidence that a URL is indexed.

Search filters the published titles, summaries and body text locally in the browser. Queries are not added to URLs, storage or analytics, and no search request is sent. Without JavaScript, the list, outline, article text and actions remain usable; the nonworking search control is hidden.

The existing SPA's `noindex, follow`, authenticated APIs and shared-content protections are preserved. No public page is generated from account data. Robots rules are not an access-control mechanism; do not add `Disallow: /app` as a substitute for its readable `noindex` signal. See the [current Google noindex guidance](https://developers.google.com/search/docs/crawling-indexing/block-indexing).

## Maintenance and withdrawal

The documentation maintainer reviews published guides every 30 days, and comparisons every 90 days. These are documented intervals for the coordinator to implement; no recurring automation was created. Initial review due dates are 2027-01-29 for the guide and 2027-03-30 for the comparison method.

Do not wait for that interval after an assistant UI, plan, region availability, admin policy, price, auth/admission, upload limit, extraction behavior, retrieval, permission or source-link change. Recheck the affected path when the change ships. If a claim cannot be reproduced, qualify it or withdraw the page until it is verified. Record what changed and why; do not update a verification date just to look fresh.

To withdraw an article, set it to `draft` and rebuild. The builder removes its generated HTML, search entry, route and sitemap record; unknown routes return 404. If retiring the last article in a category, remove category links from hand-written Home/Docs/llms navigation in the same change; generated navigation is removed automatically. Keep stable slugs for normal edits. A moved article needs an explicit reviewed permanent redirect rather than an invented new placeholder at the old URL.

## Evidence needed for the next articles

| Work | Can be drafted/tested against first-wave integration | Evidence still needed before the claimed guide is ready |
| --- | --- | --- |
| RUG-240: Claude and ChatGPT setup | Separate draft records with `guide-claude` / `guide-chatgpt`; synthetic fact and question; account, cancellation/expiry, retry and source-check matrix; Reef-side screenshots using the integrated app | A clean supported account in each provider, current official plan/admin prerequisites, actual phone/web/desktop differences, real authorization and a useful cited answer; capture real interface screenshots/demo only from those tests |
| RUG-241: cross-assistant context | Draft explanation of deliberately saved content; synthetic decision plus update; expected source inspection; `guide-shared-context` action that still starts with one assistant | Both Claude → ChatGPT and ChatGPT → Claude in supported sessions, update and later retrieval, observed delay/caching/limits, source evidence and the two verified connection guides; no synchronization promise or real demo until observed |
| RUG-242: PDF to answer | Synthetic PDF/manual and scanned fixture; integrated Add files desktop/phone path, private/shared destination warning, upload/cancel/retry/status/permission/quota cases, `guide-pdf` return path; screenshots of those actual tests | Current transport/account/extraction limits from the integrated settings, real text/scanned processing outcomes, an actual later assistant retrieval with page/source, original-file opening and documented failures; cite RUG-240 for setup instead of duplicating UI instructions |

All three can use this template and unserved draft workflow now. Root will assign their implementation after integrating the foundation. The existing RUG-187 ten-person uncoached pilot remains separate from synthetic tests and article production.
