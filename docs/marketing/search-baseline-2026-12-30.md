# Discovery baseline and editorial evidence · 30 December 2026

The [1 January 2027 follow-up](../discovery-2027-01-01/README.md) resolves the
Search Console access gap and records the actual sitemap receipt, dated
indexing/performance baseline and URL Inspection results. The older unknowns
below describe this document's original observation date.

This records observations for RUG-239. It contains no traffic estimates, keyword volumes, rank forecasts, customer outcomes or live connector claims.

## Existing publishing and search assets

The repository serves hand-written Home, Docs, Changelog, Privacy and Terms HTML through `src/reef/web/static.py`. `/site/*.html` copies redirect to clean paths; the existing docs page has a local in-page search and manual outline. There was no article template/compiler. The Docker image copies `site/`; generated static article files fit that model. Existing marketing work includes `docs/marketing/{operator-checklist,directory-submissions,launch-drafts,repo-metadata}.md`, plus the August `docs/competitor-research.md`. Those files are plans and historical research, not a current search-performance report.

Read-only public HTTP checks on 2026-12-30 returned [the live sitemap](https://reefwith.me/sitemap.xml) with exactly five URLs: `/`, `/docs`, `/changelog`, `/privacy`, `/terms`. [The live robots file](https://reefwith.me/robots.txt) allowed ordinary search crawling, disallowed `/api/`, named that sitemap and separately blocked specified training-only crawlers. The web-reading tool could not fetch those two files, so they were verified using plain unauthenticated `curl` GET requests. No production setting was changed.

| Baseline item | Observed value | Meaning / gap |
| --- | --- | --- |
| URLs in the current live sitemap | 5 | A published inventory, not an indexed-page count |
| Canonical public routes in this local build | 9 | Existing 5 plus 2 hubs and 2 useful pages; not deployed |
| Search Console properties and owners | Unknown | No connected Search Console tool or authorized property session was available |
| Indexed pages / exclusion reasons | Unknown | Requires the property's Page indexing export and URL Inspection |
| Search query impressions / clicks / CTR / position | Unknown | Requires a dated Performance export; no zero values inferred |
| Organic landing pages and entry conversions | Unknown | Requires Search Console landing-page export and the integrated activation measurement; no visitor identity join proposed |
| Useful retrieval / week-two return from these pages | Not measured | New pages are local; backend integration and actual traffic are prerequisites |

## Exact access and ownership gap

The session's connected-tool inventory contains no Search Console/webmaster tool. A repository search found no Search Console property identifier, `google-site-verification` ownership marker or recorded reporting access in site/docs/scripts/workflows. That does **not** prove that no property exists: Domain ownership may be established outside the repository. No authenticated property list or account permission was obtained.

The next operator action is to open the existing Search Console account and inspect its property selector for `sc-domain:reefwith.me` and/or `https://reefwith.me/`. Record the selected property and actual access role. If it already exists, a current verified owner should grant the reporting account access or provide exports. If it does not exist, the owner must select the appropriate property and complete a supported verification method; a Domain property requires its own DNS verification. No token, DNS edit, service signup, plugin installation or sitemap submission is authorized by this report. Follow [Google's ownership-verification instructions](https://support.google.com/webmasters/answer/9008080); do not overwrite another owner's verification.

Once access is available, export the latest complete 28-day Web Search period and the preceding equivalent period, recording exact dates, property, country/device filters and export time. Save Page indexing totals/reasons and URL Inspection for the canonical landing pages; save Performance totals plus query and page tables. Keep query suppression and attribution differences visible. Track sitemap discovery separately from indexing. After authorized deployment, compare guide entries, first useful retrieval and week-two return using the existing measurement definitions; pageviews alone cannot establish value. Repeat monthly, with a specific post-release indexing check after new pages are deployed.

## Observed competitor coverage

The following are observations of public pages named in the project, read on 2026-12-30. Their product claims, dates and screenshots are vendor material, not independent tests. None of their accounts, plans, prices or implementations was exercised here.

| Observed page | Coverage and editorial structure seen | Implication for Reef |
| --- | --- | --- |
| [MemoryPlugin: syncing memory across assistants](https://blog.memoryplugin.com/sync-memory-across-chatgpt-claude-gemini-perplexity-grok/) | Broad multi-assistant tutorial; author and update date; distinguishes imports from a continuing shared store; promotes its own connection paths | Answer the specific task clearly, distinguish stored context from chat history, and verify any import/synchronization language |
| [SecondBrain: ChatGPT and Claude shared memory](https://secondbrainmemory.com/chatgpt-claude-shared-memory/) | A narrowly titled cross-assistant guide with named author, date, product action and setup/plan claims | A two-assistant result is a relevant topic, but Reef must demonstrate both directions rather than copy another product's time or plan claims |
| [MemoryRouter: AI memory](https://memoryrouter.ai/ai-memory) | Category explanation, native/portable distinction, saved-memory/chat-history distinction and a developer quickstart | Separate choosing a workflow from configuring one; Reef should lead its consumer path with a verifiable source instead of an API tutorial |

The August competitor document's exclusivity, adoption, pricing and plan assertions are historical. The newer pages above show why those assertions must be rechecked before reuse. This review establishes that the pages cover these topics; it does not establish their traffic, rankings, customer satisfaction or technical superiority.

## Candidate intent and product fit

These are editorial hypotheses inferred from the observed page subjects and Reef's working entry paths, not measured search demand.

| Reader task | Relevant work / entry | Evidence gate |
| --- | --- | --- |
| Connect Reef to Claude or ChatGPT | RUG-240; `guide-claude`, `guide-chatgpt` | Current clean-account, client/plan and first-retrieval tests |
| Carry a saved decision into another assistant | RUG-241; `guide-shared-context` | Two directions, an edit, later source-backed retrieval; no automatic private-chat sync claim |
| Upload a PDF and find an answer later | RUG-242; `guide-pdf` | Actual integrated upload/extraction limits, readable/scanned cases and later retrieval |
| Decide whether another memory layer helps | RUG-244; `compare-native-memory`, `compare-alternative` | Same task and dated conditions for each compared option; fair outcomes including unknowns |

The foundation includes only a vendor-neutral source-check guide and a comparison method. It deliberately does not pre-fill the later topics with empty indexable articles, list untested winners, create a public trip template, or assert current provider-plan availability.

## Public SEO requirements checked

- [Google's helpful-content guidance](https://developers.google.com/search/docs/fundamentals/creating-helpful-content) supports a clear reader purpose, evidence and attribution; it does not justify a generated keyword quota. Each article records who created/reviewed it and what was actually checked.
- [Canonical guidance](https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls) supports consistent canonical annotations, links and redirects. A canonical is a preference signal, not a guarantee of selection.
- [Sitemap guidance](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap) informs the canonical-only inventory and editorial modification dates. Sitemap inclusion is not proof of indexing.
- [Noindex guidance](https://developers.google.com/search/docs/crawling-indexing/block-indexing) explains why the app's existing noindex signal must remain readable rather than being replaced with a robots block. Authentication still protects private data; crawler instructions do not grant or enforce access.
