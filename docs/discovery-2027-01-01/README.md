# Search and directory follow-up — 1 January 2027

Scope: RUG-239 and RUG-246. Based on freshly fetched main
`0c6b898af17cab50312f3ee0b47e45ed3b1dbb46`. This record supersedes the older
unknown-access/unknown-submission observations where it supplies new evidence.
It does not supersede the provider workflow tests still missing in
[directory readiness](../directory-prep/readiness.md).

## Search Console: access and sitemap completed

The established Orca browser opened the existing `sc-domain:reefwith.me`
property under Wouter's account. Settings explicitly reported **verified owner**;
the property was added on 11 August 2026. No account, DNS, ownership or permission
change was needed. No session or cookie extraction was used.

At 21:16 UTC the existing `https://reefwith.me/sitemap.xml` was resubmitted.
Google displayed **Sitemap submitted successfully**. The report read-back showed
**Success**, submitted and last read **1 January 2027**, **9 discovered pages**,
0 discovered videos. Before this action the report showed 18 August submission,
28 December last read and 5 discovered pages. This is a sitemap receipt and
discovery result, not a count of indexed pages or a ranking guarantee.

[Public HTTP evidence](public-discovery.json) at 21:16 UTC confirms nine
sitemap URLs, all HTTP 200, each with its matching canonical, one H1 and no
noindex directive. Robots allows ordinary search crawling and declares the
sitemap; `/api/` remains disallowed. The three fixed directory product-entry
URLs return the app shell with `noindex, follow`. This verifies the handoff URL,
not a completed sign-in or useful retrieval. Privacy, terms and docs return 200;
the support address remains in the source privacy page and plugin README.
Cloudflare obfuscates the public email markup, so literal mailto detection in
the HTTP probe is not a mailbox-availability test.

## Actual search baseline

Read from the property's Performance report and downloaded through its CSV
export on 1 January 2027. Search type is **Web (text-based)**, all countries and
devices, no query/page filter. The latest complete date exposed by the report
was 30 December; equal 28-day periods were selected explicitly.

| Period, inclusive | Clicks | Impressions | CTR shown | Average position shown |
| --- | ---: | ---: | ---: | ---: |
| 3–30 December 2026 | 1 | 223 | 0.4% | 9.7 |
| 5 November–2 December 2026 | 1 | 70 | 1.4% | 11.4 |

Both periods' single click is attributed to the homepage in the page export.
The latest period includes homepage 96 impressions, Docs 116, Privacy 11,
Changelog 5, Terms 1 and the HTTP homepage 1. Page-level impression sums can
differ from property totals; query rows omit suppressed data and are not a
complete decomposition. No conversion, visitor identity, retention or causal
effect is inferred. These periods precede the new article publication.

Page indexing (all known pages), last updated **28 December 2026**, reports
**5 indexed / 10 not indexed**. The six nonzero exclusion reasons are noindex
4; not found 1; robots block 1; redirect 1; unauthorized 401 1; crawled but not
indexed 2. Discovered but not indexed is 0 in this older aggregate report.
This is not a defect count: private/app and redirect exclusions can be intended.
Do not remove protections just to reduce it.

Canonical URL Inspection after sitemap submission reports the introductory
source-check guide as **Discovered — currently not indexed**, last crawl N/A,
and identifies the sitemap. A separate Google live test at about 21:21 UTC
reports **URL is available to Google / Page can be indexed**. Availability and
the indexed record are different observations; the aggregate indexing report
also predates these checks.

| Canonical inspected | Indexed-record result on 1 January | Sitemap shown by inspection |
| --- | --- | --- |
| `/guides/check-an-answer` | Discovered — currently not indexed | Current public sitemap |
| `/comparisons/evaluate-memory-tools` | Discovered — currently not indexed | Current public sitemap |
| `/comparisons` | Discovered — currently not indexed | Current public sitemap |
| `/guides` | URL is unknown to Google | No referring sitemap detected in this individual record |

The Guides hub is present in the successful nine-URL sitemap; the individual
inspection result has not caught up or does not yet report that association.
No missing sitemap entry or indexed status is inferred from this discrepancy.

Raw account screenshots, query/page CSV ZIP exports and portal captures are
retained only in the local handoff directory `/private/tmp/reef-next-wave/`.
The public PR contains this bounded summary and unauthenticated public probes,
not account exports or unrelated browser content. Repeat the same complete
28-day report after publication, preserving its actual filters and data dates.

## Pending public article and optional indexing requests

The content owner confirms the planned canonical
`https://reefwith.me/guides/pdf-later-answer` in PR #442. At the recorded probe it
is **404**, not in the live sitemap. It must not be used as a live listing guide
until deployment and a fresh HTTP/canonical/sitemap check succeed. The planned
synthetic PDF download is an attachment/noindex sample, not a sitemap target.

An individual **Request indexing** action was rejected before execution by
automatic approval review: the dispatch explicitly authorized sitemap
submission, not an individual URL request. The coordinator instructed that no
retry or bypass occur. Optional requests for the verified public
`/guides`, `/comparisons`, `/guides/check-an-answer` and
`/comparisons/evaluate-memory-tools` remain pending explicit user approval;
the PDF article joins that list only once verified live. No private, app,
draft, example-trip or sample-download URL should be requested.

## Directory findings and concrete package repair

The current [submission packet](submission-packet.md) separates observed
publication, existing submissions, eligibility and owner decisions. Current
official rules were rechecked; the prior local CLI success was never proof of
provider acceptance.

An existing Claude plugin submission is accessible, submitted 25 September
2026, status **Needs changes**, with **Nothing published yet**. Its source is
`diepzee/rif`, path `plugins/reef`, following the default branch. The current
portal reports two policy blockers: collision with another organization's
plugin name, and restricted files for an unverified organization. It also
initially recorded data transmission as off despite the plugin's remote MCP
connection. Following the coordinator's explicit bounded approval, the switch
was corrected to **on**. Its own helper text explicitly covers remote MCP
servers. The saved value was confirmed after full reload and navigation; status
remains Needs changes. Name, identity, source, automatic publication and runtime
behavior are unchanged. The other proposed metadata fields remain unsaved:
Edit opens Settings, and Listing contains read-only recorded details with no
ordinary editor for description/docs/support/terms. No resubmission was attempted.

The package has one extensionless nonstandard file, `ICON-LICENSE`. The portal's
finding explicitly rejects extensionless files except its named standard-file
allowlist, which does not include that name. This PR renames it to
`ICON-LICENSE.txt` and updates its notice link. All 34,523 license bytes and the
icon itself remain unchanged. This addresses an identified rule mismatch; only
a later provider scan can establish whether it clears that finding. The name
collision, ownership representation and data-disclosure decisions remain.

The MCP Registry still publishes versions 0.1.0, 0.6.0 and 1.0.1, with 1.0.1
latest (24 August 2026). Local manifest 3.16.0 is valid but unpublished there.
The domain has an existing public MCP namespace verification record; possession
of its publishing credential was not established. Glama's repository listing
is public in RAG Systems / Knowledge & Memory / Note Taking; its admin page is
signed out and offers an ownership claim. Current edit access is unverified.

OpenAI Platform displays Personal organization / Default project, but Plugins
remained **Loading plugins** after a reload and later reads. No empty list,
submission state, verified publisher or Reef ownership can be inferred. No
account creation, provider linking, DNS write, payment, new terms or outreach
was attempted. The native iPhone app is not presented as distributed.

## Validation and deviations

- Strict Claude plugin/directory and marketplace validation pass. The directory
  check still notes that the privacy URL is inferred from README; it is not an
  error or a substitute for provider review. The same local check passed before
  the rename, illustrating its limited policy coverage.
- `mcp-publisher validate server.json` passes without authentication/publication.
- The renamed license is byte-identical to main; SHA-256
  `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`.
- All 14 synthetic capture hashes/byte counts are checked against the manifest.
  Their captions and development-only/public-release restriction are preserved;
  none is uploaded as a provider walkthrough. The existing packaged icon is
  unchanged and already approved in the prior packaging work.
- No article inventory, generated page, site/index.html, auth, runtime, persona,
  billing, quota, signup or production setting was edited.

The earlier Search Console access gap is resolved. Directory work expanded
from preparation to this minimal package repair because a current portal
finding supplied concrete evidence. No plugin rename/withdrawal, new submission
or remote runtime change was made to force eligibility; these need their own
owner decision and provider evidence. Search traffic remains a small descriptive
baseline, not proof of product-led growth.
