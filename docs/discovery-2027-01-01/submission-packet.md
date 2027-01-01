# Directory update packet — reviewed 1 January 2027

This is concrete proposed copy and a state ledger, not proof of submission or
approval. The [evidence report](README.md) records the current account and public
observations. Reuse the [existing reviewer cases](../directory-prep/listing-drafts.md)
and [runtime proposal](../directory-prep/runtime-proposal.md); do not change
protocol/persona or authentication to make a listing pass.

## Current state

| Destination | Publication/submission state | Access and eligibility | Next bounded action |
| --- | --- | --- | --- |
| Claude plugin | Existing submission `7b3ac17c-f6f8-4aec-8f2a-d0428e8bc587`; submitted 25 Sep 2026; **Needs changes**, nothing published | Signed-in Wouter account shows Ultra; portal permits existing submission inspection. Publisher shown as diepzee, source `diepzee/rif`, folder `plugins/reef`, default branch. The portal identifies the submitting organization as unverified. | Merge the license filename repair, then read the next automatic scan. Owner resolves name ownership/collision and reviews the exact field corrections below before changing portal representation. |
| Claude remote connector | No separate connector in the current portal's one-item submission list | This establishes only this selected account's visible list, not global absence or public-name availability | Keep separate from plugin; reviewer access, actual supported-client evidence and runtime wording review still required. |
| OpenAI ChatGPT/Codex directory plugin | **Unknown**; Plugins remains loading after reload | Personal organization / Default project visible; identity verification, permissions and correct Reef project not established | Owner opens the intended existing organization/project and obtains its real listing/status record. Do not upload into the default personal project by assumption. |
| MCP Registry `me.reefwith/reef` | **Published**, latest 1.0.1; local 3.16.0 has not been published by this worker | Public domain contains an existing MCP namespace proof; control of the corresponding existing signing credential is unverified | Authorized namespace owner can review the metadata-only candidate below and publish through the established identity. No new namespace, DNS record or key is needed based on current evidence. |
| Glama repository `diepzee/reef` | **Public listing**, current claim ownership unknown | Admin displays “Sign in with GitHub to claim”; GitHub repository belongs to organization diepzee; current GitHub user has repo admin permission, which alone is not Glama account ownership | Owner signs in to the existing Glama account; no new GitHub provider link was authorized. If an organizational maintainer declaration is actually needed, the reviewed proposal below requires owner approval before adding it. |

The [Claude publishing overview](https://claude.com/docs/directory/publish)
currently allows paid individual accounts, with role controls on managed plans.
It uses `claude.ai/directory/manage`; plugin and remote connector are separate
records. The earlier Team-only assumption is obsolete. Organization identity
matters because it owns the submission.

## Exact Claude update proposal

Existing record:
<https://claude.ai/directory/manage/plugins/7b3ac17c-f6f8-4aec-8f2a-d0428e8bc587>.
Review and Settings were read without editing. The review detail references
v3.16.0 / `799fdb7`; Overview activity also records a later refusal at `19ae72c`.
Preserve both observations instead of presenting the older detail as a freshly
scanned branch head.

| Field | Observed record | Proposed value / owner decision |
| --- | --- | --- |
| Name/display name | reef; collision with another organization's plugin | **Do not rename yet.** Determine whether the conflicting name belongs to the same product/owner or a different publisher. The portal recommends directory-team resolution for an owned name/repository move. No email was sent and no submission withdrawn. |
| Short description | No value | Save and retrieve readable notes and files in your personal and shared spaces. |
| Documentation | No value | `https://reefwith.me/docs` |
| Support | No value | `mailto:wouter@rugvin.be`; if the form only accepts HTTPS, use `https://reefwith.me/privacy`, which supplies that contact |
| Privacy | `https://reefwith.me/privacy` | Retain |
| Terms | No value | `https://reefwith.me/terms` |
| Data collection/transmission disclosure | Initially off; **saved on** after bounded coordinator approval | Field helper explicitly says remote MCP plugins should say yes. Confirmed checked=true after a full reload and navigation; no legal attestation or resubmission step appeared. |
| Author | Fallback diepzee | Use Haai BV only after owner confirms that this is the intended verified publishing identity; source manifest alone is not company verification |
| Icon | Recorded details fall back to GitHub avatar | Existing packaged Reef PNG, unchanged, provenance in `plugins/reef/ICON-NOTICE.md`; new versions' visible presentation may differ from stored submission details |
| Source | Historical `diepzee/rif`, `plugins/reef`, default branch | Keep the current record pending name/migration decision. Do not create a duplicate `diepzee/reef` submission to bypass collision. |
| Automatic publication | Settings on; Overview says it does not apply for now | Leave unchanged. Merge can trigger a scheduled scan; scan acceptance is not permission to claim publication. |

**Saved versus proposed:** only the data-transmission disclosure was changed.
The coordinator also approved ordinary draft edits for short description, docs,
support and terms while retaining privacy. However, the observed Edit button
opens Settings; Listing is read-only recorded metadata, and expanding
Documentation shows only that no value is recorded. No ordinary editor/Save
for those values was available. They remain proposed; no new submission,
package-metadata workaround or legal attestation was attempted. Contact email,
privacy, automatic publication, identity, name, source and permissions remain
as observed before the disclosure correction.

The package repair changes only `ICON-LICENSE` → `ICON-LICENSE.txt` and its
notice link. The actual portal finding allows `.txt` and specifically excludes
nonstandard extensionless files for this organization. The repository's sole
such plugin file is the icon license. The license text, image, commands and MCP
configuration remain identical. [Claude's checklist](https://claude.com/docs/plugins/pre-submission-checklist)
distinguishes local validation from provider checks and requires a distinct name;
this repair cannot resolve the name conflict or certify the complete package.

## Common listing copy

**Name:** Reef (subject to each provider's name check).

**One-liner:** Save and retrieve readable notes and files in your personal and shared spaces.

**Description:**

> Reef stores notes and files in personal and shared spaces. Use a supported
> assistant connection to save a chosen fact or retrieve relevant source material,
> then open the original in Reef to check it. Shared spaces give authorized
> members access to the same material; check the members before adding private
> content. A Reef account with access and a supported connection are required.
> Retrieved content is sent to the assistant provider. Removing access prevents
> future reads, not copies already obtained. See the documentation and privacy
> policy for setup, limits and data handling.

**Product:** <https://reefwith.me>.
**Documentation:** <https://reefwith.me/docs>.
**Privacy:** <https://reefwith.me/privacy>.
**Terms:** <https://reefwith.me/terms>.
**Support:** <mailto:wouter@rugvin.be>.
**Endpoint:** `https://reefwith.me/mcp` (do not add referral parameters).

| Listing context | Product CTA | Meaning |
| --- | --- | --- |
| Claude | `https://reefwith.me/app/connect?entry=directory-claude` | Reef connection flow, not a provider installation URL |
| ChatGPT | `https://reefwith.me/app/connect?entry=directory-chatgpt` | Same; no public-directory availability claim |
| Registry / Glama | `https://reefwith.me/app/connect?entry=directory-mcp` | Same; supported-client behavior must be tested separately |

All three CTA shells return 200/noindex. Do not claim completion of signup,
connection or first answer from an HTTP response. Existing setup sections are
`/docs#connect-claude` and `/docs#connect-chatgpt`; the practical provider guides
are still gated by their actual client tests. A desktop web viewport is not a
physical phone. A Claude Code repository plugin, Claude remote connector,
ChatGPT directory plugin and native iPhone app are different distribution paths.
No native iPhone release or automatic synchronization of private chats is claimed.

The PDF article's candidate URL is `https://reefwith.me/guides/pdf-later-answer`.
**Do not put it in a submission until root verifies it live after PR #442.**
Its prepared description is: “Upload a practice PDF in Reef, check whether its
text was read, and open the original to verify a retrieved passage.” It is a
Reef workflow illustration, not proof of a model answer. The synthetic sample
download is not a replacement documentation or sitemap URL.

## MCP Registry and Glama proposals

The local `server.json` is the metadata candidate for an authorized Registry
refresh: retain `me.reefwith/reef`, version 3.16.0, HTTPS Streamable HTTP endpoint,
current repository `diepzee/reef`, homepage and existing public icons. The proposed
description is the common one-liner above; do not change endpoint/auth/namespace.
`mcp-publisher validate server.json` passes. Its public latest record still says
1.0.1; local version changes are not registry publication.

[Registry rules](https://modelcontextprotocol.org/registry/remote-servers)
require public remote reachability and namespace authorization. Namespace proof
does not validate the remote endpoint or confer control on another listing.
No publish/login/status command or credential access was performed.

For Glama, retain the observed RAG Systems / Knowledge & Memory / Note Taking
categories and use the common description, docs/support/privacy and fixed MCP
CTA after edit access is verified. Request a repository sync only after the
relevant source update is merged and ownership confirmed. The current public
README includes a native-iPhone development section; listing copy must not turn
that into a released-app claim.

The [current Glama claim guide](https://glama.ai/mcp/faq) says organizational
repositories use `glama.json` to identify GitHub maintainers. If the owner elects
this route, the concrete candidate is below; it is deliberately not installed
at repository root because that would grant a named account directory control.

```json
{
  "$schema": "https://glama.ai/mcp/schemas/server.json",
  "maintainers": ["WouterDurnez"]
}
```

GitHub identifies the current user as WouterDurnez and the repository owner as
organization diepzee; repository admin access was checked. The owner must still
confirm the intended existing Glama identity. Connecting a new GitHub provider,
accepting terms or creating an account is outside this work.

## OpenAI and reviewer assets

The old Apps SDK submission-guidelines URL redirects to the current
[plugin guidelines](https://developers.openai.com/plugins/plugin-guidelines).
They require verified publishing identity, accurate scope/data handling and
working claimed clients; a remote endpoint alone is not approval. The
[submission flow](https://developers.openai.com/plugins/deploy/submission)
uses a package ZIP under an intended organization/project, then checks and review;
approval and publication are distinct. Do not upload the Claude package as an
OpenAI package by assumption. Existing five positive/three negative test-case
drafts remain useful, but they have not become actual provider test results.

Candidate synthetic material is recorded in
`docs/content-wave/assets/manifest.json`, preserving each caption, hash and
1280/390 viewport distinction. Candidate web-flow stills are
`claude-1280-file-read.png`, `claude-390-source-check.png` and
`upload-link-390-scan-read.png`. These illustrate Reef's local synthetic UI;
they do not depict a successful Claude/ChatGPT answer or an embedded MCP App.
The manifest still labels these captures development-only and not authorized
for public release. They are references for owner review, not attached submission
assets; obtain approval for the particular capture and caption before uploading.
The existing 1024px PNG icon is the approved packaged mark. Actual provider
walkthroughs/reviewer access remain a separate gate; no credentials belong in
this packet or a public upload.

## Owner handoff

1. Review/merge the byte-preserving license filename repair; inspect the next
   Claude scan for that finding, leaving the name collision outcome distinct.
2. Resolve Claude's publisher/name ownership before any rename, withdrawal or
   duplicate submission. Missing metadata is approved in principle but the
   current UI has no ordinary editor; determine the supported update route
   before any resubmission. Data disclosure is now corrected and verified;
   company identity and privacy policy scope still need their owner.
3. Use the existing Glama account to establish edit access. Decide explicitly
   whether the maintainer declaration is appropriate before committing it.
4. Confirm the existing Registry publisher credential/identity before refreshing
   version and copy. A public DNS key alone does not establish possession.
5. Recover the intended OpenAI organization/project's actual Plugins record;
   the stalled Personal/default page supplies no submission status.
6. After PR #442 is live, verify canonical/200/sitemap and then replace the
   candidate PDF-guide reference in any actual submission. Keep provider tests,
   review access and runtime wording decisions separate from publication copy.

No outreach, new provider links, accounts, terms, fees or directory submission
occurred. The sole external directory mutation was the explicitly approved
data-transmission disclosure correction on the existing Claude record.
Submitted, accepted, live and growth validated remain separate outcomes.
