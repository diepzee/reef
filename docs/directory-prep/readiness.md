# RUG-246 directory readiness audit

Current follow-up: [1 January 2027 evidence and submission packet](../discovery-2027-01-01/README.md)
records actual Claude changes requested, the package filename repair, current
Glama/Registry state and remaining owner decisions. The observations below are
the dated preparation baseline, not the current portal status.

**30 December 2026 — preparation only, no submission authorization.** Repository
Initial evidence baseline: PR #429 head `8179ad5bd979a93f8f20eaa04e527471c3f5be6f`.
Independent docs/packaging review now uses main
`80bd62bc622c566d2706a00c938c4527bf285a33`; no runtime PR was incorporated.
Rules below are public documentation observations, not provider approval.
Account ownership and eligibility have not been inspected in a signed-in portal.

## Current official routes

The four ticket source URLs were opened; their current destinations and linked
checklists were followed. A directory listing, custom connection, plugin bundle
and registry record are distinct things.

| Route | Current requirement observed | Reef preparation status |
| --- | --- | --- |
| [Claude publishing overview](https://claude.com/docs/directory/publish) | Developer portal is `claude.ai/directory/manage`. Paid individual plans can submit; Team/Enterprise need owner or permitted role. Listing ownership follows the submitting organization. Remote servers and plugin bundles have separate submissions; use the same owning organization when pairing. | Supersedes the August draft's Team-only connector/free Console-plugin assumptions. Current owner's plan, role, organization and existing portal records unknown. No purchase recommended. |
| [Claude plugin checklist](https://claude.com/docs/plugins/pre-submission-checklist) | Public repository by listing time; submit the plugin folder. Requires a plugin-folder README of at least 40 non-code words and license. CLI validation, including its directory profile, covers only part of the gates. Portal validation, security scanning and surface testing are separate. | The authorized follow-up adds `plugins/reef/README.md` to the existing manifest, remote configuration, commands and license. Local strict manifest and strict directory-profile checks now pass after the authorized existing-icon addition. No portal action occurred. |
| [Claude connector checklist](https://claude.com/docs/connectors/building/review-criteria) | Narrow tool descriptions, separate reads/writes, titles/hints, bounded useful results, actionable errors and first-party scope. Descriptions must not direct external behavioral instructions. Public documentation/privacy and functioning review access are prerequisites. | Wording and annotations need review below; no claim that all tools or review accounts pass. |
| [Claude connector submission](https://claude.com/docs/connectors/building/submission) | Portal collects endpoint, tools, listing, use cases, company and auth. Name ≤100 characters, one-liner ≤200, description ≤2,000. MCP App carousel uses screenshots; video/GIF is not accepted for that carousel. | Draft copy in [listing-drafts.md](listing-drafts.md). Reef's external web app is not automatically an embedded MCP App. Local clips are rehearsal evidence, not carousel/provider results. |
| [OpenAI app announcement](https://openai.com/index/developers-can-now-submit-apps-to-chatgpt/) → [current plugin guidelines](https://developers.openai.com/plugins/plugin-guidelines) | The ticket's old Apps SDK guidelines URL now redirects to plugin guidelines. Verified publisher, support/privacy disclosures, accurate narrow tools, reliable desktop/mobile behavior and useful functionality beyond built-in features are required. No pricing/promotional copy in listing text. Broad context collection and tool-selection manipulation conflict with the rules. | A remote MCP endpoint alone does not establish app/plugin eligibility. No native-app claim. Review returned protocol/persona behavior and data scope before applying. |
| [OpenAI submission workflow](https://developers.openai.com/plugins/deploy/submission) | Current route uploads a package ZIP through Platform Plugins. Owner or Apps Management Write permission and verified identity; MCP ownership verification, synthetic reviewer credentials, five positive/three negative cases, accessible walkthrough and release notes. Approval and publication are separate actions. | No current OpenAI package or portal status established here. Candidate cases are drafted, not executed. Credentials must remain outside public files; reviewer sign-in cannot depend on inaccessible MFA/magic-link steps. |
| [MCP Registry remote servers](https://modelcontextprotocol.org/registry/remote-servers) | Remote `server.json` may omit packages; public endpoint and Streamable HTTP supported. Namespace verification differs from remote URL ownership. GitHub/DNS/HTTP identity routes exist; registry presence is not provider endorsement. Registry remains described as preview. | Existing public records found, see below. Keep reserved namespace and history; no DNS, authentication or publish command run. |

## Listing state: evidence, not inference

“Local package state” is separate from “provider submission state.” An unknown
provider state does not mean never submitted. A public page does not establish
who can edit it.

| Destination | Local package state | Provider/public state as observed | Evidence / next record needed |
| --- | --- | --- | --- |
| Claude plugin bundle | Draft | **Unknown** | Existing repo package and August copy; no current portal ID, receipt, decision or listing URL supplied. Owner should provide a dated portal record for the correct organization. |
| Claude remote connector | Draft | **Unknown** | August account-access denial is historical, not a current rejection. Need distinct connector submission/listing ID and status. |
| ChatGPT directory app/plugin | Draft descriptions/cases | **Unknown** | No authorized Platform record or public Reef listing evidenced. Need verified developer/organization/project identity, package ID and review status. |
| MCP Registry `me.reefwith/reef` | Existing manifest, version 3.15.0 at baseline | **Published** | Public registry returned active records; exact versions/timestamps in [registry-observation.json](registry-observation.json). Local manifest version is not publication evidence for that version. Publishing identity/control remains unknown. |
| Glama `diepzee/reef` | Historical enrichment draft | **Published public page; claim status unknown** | [Public page](https://glama.ai/mcp/servers/diepzee/reef) returned HTTP 200, title “Reef by diepzee \| Glama”, on 2026-12-30. Not evidence of maintainer claim, health or provider validation. |
| mcp.so / awesome-mcp-servers / HN / X / Lobsters / Reddit | Checklist or draft copy only | **Unknown** | No direct submission/published record supplied; do not mark posted or absent from unchecked boxes. These are not new outreach tasks. |

The Registry response contained three versions: `0.1.0`, `0.6.0`, and `1.0.1`;
`1.0.1` was marked latest, published 2026-08-24. This is a concrete metadata
refresh gap relative to local `server.json` version `3.15.0`, not authority to
publish an update. The oldest record refers to the former `diepzee/rif` repository.

Read-only fallback HTTP checks returned 200 for `https://reefwith.me/docs`,
`/privacy` and `/terms`; titles matched Reef. Initial web-tool access failed, so
the public URLs were checked with an unauthenticated GET. This verifies link
availability only, not current operational settings, policy sufficiency or
successful sign-in. No production baseline or settings query ran.

## Existing materials audit

- `docs/marketing/directory-submissions.md`: historical draft. Do not paste its
  free Console/Team-only instructions, exclusivity/ranking claims, old tool names,
  guaranteed privacy claims or assumed open-door availability. Its referenced
  `tests/test_tool_annotations.py` is no longer present; current coverage is in
  `tests/test_tool_surface.py`. Registry submission is no longer wholly pending.
- `docs/marketing/operator-checklist.md`: unchecked boxes are not a status ledger;
  earlier publication/account/setup assumptions require owner evidence.
- `docs/marketing/launch-drafts.md`: copy targets an older release. Claims about
  every conversation knowing, current admission and all-client support exceed
  available evidence. Do not reuse as the listing description.
- `server.json`: current local name/remote URL are suitable inputs to a later
  owner review, not proof of namespace control. `plugins/reef/.mcp.json` has a
  fixed HTTPS remote and no embedded credentials. No provider package was uploaded.
- A's RUG-240 drafts, gates and assets are pinned at **`2c662160afceace15689e48b357a6620578fbae3`**,
  not copied or modified. See the [provider matrix](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/docs/content-wave/provider-sources.md),
  [validation procedure](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/docs/content-wave/validation.md)
  and [completion](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/docs/content-wave/RUG-240-completion.md).
  All practical guides remain unserved. Publishing is a sibling, not a dependency
  to merge into this preparation branch.

## Wording/package findings; no behavior changed

| Observation at baseline | Why review is needed | Separate follow-up |
| --- | --- | --- |
| `src/reef/server.py` tool `load_index` says “Returns protocol and persona (follow both)”; server instructions require a call every conversation. | Returned behavioral instructions conflict with Claude's narrow-description requirement. Blanket startup behavior also warrants OpenAI task-scope review. This is a source-level concern, not a claimed provider rejection. | Runtime owner designs and tests task-scoped tool descriptions and any protocol delivery change; do not remove behavior silently in a docs task. |
| `src/reef/protocol.md` says to treat Reef as the record, raise conflicts and write outcomes; catch-up can be proactive. `protocol.py` combines packaged text with the person's persona. | Useful source guidance is mixed with broad behavioral and write instructions. Memory/profile data should not be fetched or rewritten merely to promote the service. Persona is caller data, not platform authority. | Review user intent, read/write boundaries and what context each requested action actually needs; keep consent and existing authorization protections. |
| `_register` supplies title/read-only/destructive; some append operations are non-destructive. No explicit `openWorldHint`/`idempotentHint` here. | Claude's current wording describes modifying tools as destructive; OpenAI guidance evaluates hints by actual behavior. Blanket “annotations pass” is unjustified. | Inventory every exposed tool and SDK defaults against each provider; document disagreements and safe retry semantics before any code change. |
| Plugin folder originally had no README. | **Resolved** by this authorized packaging follow-up: setup, scope, data flow, consent, client limits and support/license links. | **Resolved:** authorized follow-up packages an unchanged existing icon through the supported presentation field, with source license/provenance. Privacy URL inference is informational; runtime behavior remains unchanged. |
| Live provider review identity/endpoint and review sign-in method unknown. | Local seeded sessions do not give external reviewers usable access. | Owner supplies existing approved synthetic account and reachable endpoint, then verifies supported auth and sample data without changing production admission. |

The audit does not certify every endpoint, annotation or policy. Existing
source/permission tests are relevant evidence, not a provider security review.

The [bounded runtime proposal](runtime-proposal.md) now inventories all 20 tools,
locked SDK defaults, exact clause mappings, alternatives and required tests.
It separates the completed README fix from unresolved runtime decisions.

## Supported-client and availability matrix

All live Reef consumer-provider results below are **unknown**. These are
documented routes, not verified compatibility promises.

| Surface | Official route/availability observed 2026-12-30 | Remaining Reef evidence |
| --- | --- | --- |
| Claude custom remote, web/Desktop/Cowork | [Custom connector help](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp): Free has one slot; paid and managed accounts supported with role controls. Remote traffic originates from Anthropic; endpoint must be reachable there. | Exact plan/role, slot, OAuth, save, fresh recall, original and cancel/expiry recovery. Loopback screenshots cannot satisfy this. |
| Claude plugin chat/Cowork/Code | [Platform matrix](https://claude.com/docs/plugins/platform-support): components differ. Commands become skills in chat; fixed remote references connect separately. CLI install does not establish account-level installation. | Install/load each claimed surface and observe actual tool/answer. No slash-command parity promise across clients. |
| Claude mobile | Remote-client behavior is described by official connector help; plugin chat matrix includes mobile. | Actual device/client authorization or connection reuse and first-answer recording, not 390px Chromium. |
| ChatGPT custom MCP web | [Official help](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt): Business/Enterprise/Edu with role restrictions; current Plugins setup does not require the old Developer Mode toggle. | Correct workspace/permission, actual OAuth/tool discovery, fresh answer, wrong-account and expiry recovery. No inferred Plus/Pro entitlement. |
| ChatGPT custom MCP mobile setup | Same official help says unsupported. | Do not advertise custom setup here. A published-directory install is a separate path requiring its own evidence. |
| ChatGPT public-directory desktop/mobile | Publication guidelines require functioning supported clients. | Listing, installation and task behavior unknown; the local desktop MCP form is not proof of public-directory eligibility. |
| Other MCP clients / Codex | Remote manifest exists. | Test each actual client/version independently; current worker host access is not this consumer test. |
| Reef web / native iPhone | Local web source and responsive checks exist. Native app is **not distributed**. | No native download, App Store, physical-phone or provider-success claim. |

## Required owner evidence before submission or publication

1. Dated portal records for each listing, with ID/status/version and intended
   long-term owner. Confirm Claude plan/role/org, OpenAI verified identity and
   organization/project permissions, and Registry namespace publishing control.
   Keep credentials and reviewer logins out of Git and public descriptions.
2. Resolve the package/wording gaps through their owners. Confirm hosted tools,
   privacy/terms/support, allowed regions and authentication match the package.
   Do not infer jurisdictional eligibility or verify domain ownership by writing DNS.
3. Execute A's exact RUG-240 gates using existing authorized synthetic accounts,
   a reachable approved endpoint and actual claimed devices. Record installation,
   authorization, save, fresh answer, source comparison and recovery continuously.
4. Execute the candidate positive/negative cases in [listing-drafts.md](listing-drafts.md),
   retain failures, then produce the required actual provider walkthrough. Current
   local assets can illustrate Reef only, with their original captions.
5. Root obtains explicit submission/publication authorization, records review
   outcome and later live listing URL. This preparation grants none of those steps.

Directory entry/install is observable only where a provider actually supplies
it. Existing fixed `directory-claude`, `directory-chatgpt`, `directory-mcp` hints
can identify product entries; don't place arbitrary referrals in auth or MCP
URLs. Connection alone is not useful retrieval. Use the existing optional
cohort/report definitions for confirmation and return; do not infer acceptance,
delivery, real users or retention from synthetic sessions. Unknown stages remain
unavailable, never zero. No analytics, auth, sharing or settings changed here.
