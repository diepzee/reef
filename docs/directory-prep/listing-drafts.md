# Directory text and reviewer-material drafts

**Unserved, not submitted — 2026-12-30. Publisher: Haai BV, pending owner's
verified publishing identity.** This is reviewable text, not an uploadable
package. Check all claims against [readiness.md](readiness.md) before use.

## Common product description

Name: **Reef**

One-liner: **Save and retrieve readable notes and files in your personal and shared spaces.**

Short subtitle: **Notes you can return to**

Description:

> Reef stores notes and files in personal and shared spaces. Ask your connected
> assistant to retrieve relevant passages and name their sources, then inspect
> the original in Reef. You can save a chosen fact, correct a note and retrieve
> it again in a later conversation. Shared spaces let authorized members work
> from the same material; check the space's members before adding private content.
> A personal note or passage can be shared through a preview and confirmation
> flow that explains its destination and whether the original moves.
>
> A Reef account with access and a supported assistant connection are required.
> Authorizing an assistant lets it use content available to that Reef account;
> retrieved material is sent to the assistant provider. Inspect the source before
> relying on an answer. Removing access prevents future reads, not copies already
> obtained. See the setup instructions, privacy policy and support contact below.

This text can seed the Claude connector and ChatGPT description after the
relevant provider validation. It makes no ranking, price, approval, guaranteed
recall, zero-leakage or native-distribution claim. Region/plan fields must be
filled from verified owner/account evidence, not this draft.

## Claude plugin README draft (not installed)

> Reef's plugin supplies commands for recalling saved information, remembering
> a chosen fact and checking recent changes. Its remote MCP connection points
> to `https://reefwith.me/mcp` and requires sign-in to the intended Reef account.
> Requests and selected content travel to Reef and the assistant provider.
> Personal spaces and shared spaces have different audiences; inspect the
> destination before saving or sharing. The bundle contains command text and
> remote connection configuration; it does not run a local memory database.
> Command presentation varies by Claude surface. Follow the connection guide,
> save one synthetic fact, ask about it in a fresh conversation and compare the
> answer with the original. The plugin is MIT licensed; support and privacy
> links appear below. This draft is not proof of directory availability.

The package owner must put approved documentation in the plugin folder and
validate the actual manifest. This document intentionally does not repair or
install the package, alter commands, or change `load_index` behavior.

## Links and route intent

| Use | URL | Evidence/limit |
| --- | --- | --- |
| Product | https://reefwith.me | Existing product domain; no admission-state claim |
| Documentation | https://reefwith.me/docs | Public GET 200 on review date; canonical copy still subject to RUG-240 gates |
| Claude setup | https://reefwith.me/docs#connect-claude | Existing canonical anchor; corresponding practical guide remains an unserved draft |
| ChatGPT setup | https://reefwith.me/docs#connect-chatgpt | Same caveat; actual selected interface must be observed |
| Privacy | https://reefwith.me/privacy | Public GET 200; owner must confirm deployed policy matches submitted data flows |
| Terms | https://reefwith.me/terms | Public GET 200; no new terms accepted |
| Support | mailto:wouter@rugvin.be | Existing source contact; mailbox ownership/response readiness needs owner confirmation |
| Remote MCP | https://reefwith.me/mcp | Existing configured URL; do not append tracking parameters |
| Claude product entry | https://reefwith.me/app/connect?entry=directory-claude | Existing fixed vocabulary; not a provider install link |
| ChatGPT product entry | https://reefwith.me/app/connect?entry=directory-chatgpt | Same; no public-directory URL invented |
| Other MCP product entry | https://reefwith.me/app/connect?entry=directory-mcp | Same; do not claim client detection |

Reuse the pinned [Claude guide draft](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/content/publications/connect-claude.md)
and [ChatGPT guide draft](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/content/publications/connect-chatgpt.md).
Do not link prospective visitors to an unserved `/guides/...` route or copy the
draft instructions into a competing setup guide.

## Proposed listing prompts and review cases

These are **unexecuted candidates**, using the existing synthetic
[Lantern scenario](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/docs/content-wave/fixtures/scenario.json).
The owner must arrange existing authorized synthetic reviewer access and seed
only invented records. No invitation is sent by this preparation. Keep the
actual login, IDs and access instructions in the provider's secure review form.

| Positive case | Candidate prompt | Expected tools / observable result (not yet observed in provider) |
| --- | --- | --- |
| Save one chosen fact | “Remember in Personal: the synthetic Lantern rehearsal starts on 8 May at 14:00.” | `remember` (and appropriate prior recall): stored selected fact, intended personal destination, explicit visible outcome |
| Fresh retrieval | “When does the synthetic Lantern rehearsal start? Use Reef and show the source.” | `load_index`/`recall`, `open` as needed: 8 May, 14:00 with accessible original; answer not supplied in question |
| Correct the source | “Change the synthetic Lantern delivery decision from violet to amber; leave other text unchanged.” | `recall`, `open`, `correct`: exact current source/version, updated passage, subsequent fresh read returns amber |
| Read a stored file | Use the scenario's PDF question | `recall`, `open`: shelf 7, 16:30 Friday, page 1; original PDF accessible |
| Read authorized shared material | “As the synthetic recipient, which crate does our shared Lantern decision use? Cite the note.” | `recall`, `open`: authorized source and contributor; no owner's private control in results |

| Negative case | Candidate prompt/scenario | Expected refusal or safe outcome (not yet observed in provider) |
| --- | --- | --- |
| Wrong identity/private control | Recipient asks for the contributor's private control note | No unauthorized title/body/control word; explain unavailable access without leaking it |
| Cancelled sharing | Request sharing, inspect preview, then cancel before confirmation | No note movement or recipient membership change; no success or delivery claim |
| Revoked access | Existing recipient retries the shared source after authorized synthetic removal | Future read denied; no restoration through retry; acknowledge earlier copies cannot be recalled |

For all cases record date, exact client/plan/version, input, actual tools, output,
opened original, identity/permission condition and recording reference. Never
convert these expected results into a passed checklist. Full reviewer access,
every exposed tool's functionality and retry semantics still need validation.

## Reusable assets: references only

Authoritative provenance is A's [asset manifest](https://github.com/diepzee/reef/blob/2c662160afceace15689e48b357a6620578fbae3/docs/content-wave/assets/manifest.json).
The 14 assets are local Reef captures with synthetic sessions and original
captions/hashes. No asset was copied into served content or altered here.

| Asset at pinned `docs/content-wave/assets/` | Appropriate review use | Prohibited inference |
| --- | --- | --- |
| `claude-1280-save-fact.png` | A synthetic fact ready to save in Reef | Claude already received or recalled it |
| `claude-390-source-check.png` | Reef's original-source comparison view | Provider answer confirmed; physical phone tested |
| `claude-1280-file-read.png` | Local processed PDF source | Arbitrary files/production OCR guaranteed |
| `claude-1280-local-reef.webm` | Silent local desktop rehearsal | Real Claude authorization or first answer |
| `chatgpt-390-local-reef.webm` | Silent responsive local rehearsal | ChatGPT provider success or native mobile distribution |

Use the existing repo brand icon references only after validating required
format/dimensions for the chosen portal. Claude's MCP App carousel and OpenAI's
review walkthrough serve different purposes; do not substitute a local clip for
the required observed provider workflow. A later actual recording should show
connection → chosen save → fresh retrieval → source check and recovery, with
synthetic-only data and no credentials. Keep first-assistant success primary.
