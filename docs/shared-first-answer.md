# A first answer from a shared source (RUG-189)

A note invitation lands at the selected source, rather than a generic space overview. After sign-in, the authorized recipient sees the note title, original contributor and space, then explicitly chooses **Open shared note**. They can decline with **Not now**. Neither viewing the landing page nor an account-level connector status is treated as acceptance or useful retrieval.

After opening, the full authorized note is available for inspection before connecting an assistant. The page keeps the original-source link and a suggested question alongside the connection and answer steps. The question asks the chosen assistant to recall within the recipient's own space alias, open the exact note, quote supporting text, and cite that source. It includes no copied source body or private control answer.

An existing connection can be used after the recipient explicitly confirms they have connected the selected assistant. The page does not infer a provider-specific connection from the account-wide connected flag; changing assistants resets the question step and offers setup again. A new connection reuses the established assistant-specific setup instructions and tells the recipient to sign in with the same Reef account. It also discloses that the assistant can read everything this account can access and that material reaches its provider. No import or payment step gates this first shared success.

The recipient asks in a new assistant conversation and compares its answer with the displayed source: matching citation, supporting quote, and no unrelated private information. **I have an answer to compare** reveals the existing optional Yes/No helpfulness UI. A negative answer offers a retry. This is self-report, not automated verification of an assistant's output.

## Access and attribution

The invitation URL grants no permissions. API metadata, explicit open and subsequent source reads independently require current membership in the named shared space and the exact selected note. Wrong accounts and removed notes/access reveal neither title nor body. The contributor comes from the source's first recorded revision, with a neutral fallback for a missing contributor. Recipient-specific aliases avoid collisions with their other spaces.

The page rechecks access when focused and before copying a question, and clears displayed content after refusal. A source change while copying refreshes the source and requires comparison again. Changing invitation routes resets the acceptance and feedback state. Revocation prevents future reads; as with existing sharing, it cannot erase content somebody already read or copied.

## Validation and limits

The database tests use two synthetic accounts and distinct assistant client/session identities: one owner with a private control note, and one recipient with only the selected shared passage. Actual Reef recall/open calls return the shared passage with its source reference and author, exclude the owner's private control, and deny the shared reference after membership removal. HTTP tests also cover the verified-email sign-in destination and each private-source endpoint. No live person, provider assistant, or production data is used.

Frontend units and Chromium desktop/mobile journeys validate explicit opening, source-before-setup, existing/new connection paths, source comparison, optional feedback, wrong-account recovery, cancellation through sign-in, and clearing content after revocation. Screenshots are local review artifacts, not proof of a real assistant answer.

Optional durable shared-use, acceptance and helpfulness measurement is described in [shared-reuse-measurement.md](shared-reuse-measurement.md). The shared feedback component keeps the local flow usable when measurement is off or unavailable, and never writes the personal-onboarding signal. Analytics contain no note text, email, title, prompt or answer. A real-assistant exercise and the RUG-124 production second-person trial remain required evidence; automated retrieval is not equivalent to either.

## Ordered source refreshes — review follow-up

Focus refreshes and copy-time source checks now share a monotonically increasing
request generation. Only the newest request may apply a source/version, refusal
or copy completion; effect cleanup invalidates pending checks. Copy-time edits
also update the remembered version and require a fresh answer comparison.
An earlier successful response cannot restore content after a newer refusal or
replace a newer edit, and an earlier error cannot clear a newer successful read.
This fixes stale client state, not a bypass of backend membership enforcement.
Already completed reads or clipboard writes cannot be recalled.

Focused evidence: 22 recipient unit tests and two invitation tests pass, including
focus/copy overlap in both orders, revocation, edit ordering, obsolete failures,
clipboard completion and cleanup. The new revocation regression fails against
the archived pre-fix `8179ad5b` source. All ten Chromium invitation journeys pass
at 1280/390 CSS pixels, with delayed focus/revocation and copy/edit responses.
TypeScript and the production build pass. The first sandboxed browser attempt
could not bind its local port; the rerun used the existing isolated ephemeral-port
harness with permission. No backend, migration, production or live-provider
exercise was added; the trip `Source.note` integration remains a separate task.
