# Inviting from a useful note (RUG-188)

A person can choose **Invite a colleague from this note** on an ordinary source note, or after saying that the first answer from their saved fact matched the source and helped. Merely connecting an assistant or finding a passage does not trigger this offer in the first-answer flow.

The inviter chooses an existing shared space they own, an exact recipient email, and either the whole personal note or one exact passage with a new shared path. Existing shared notes can be invited from in their current space by its owner. Meta notes cannot be shared. Creating a shared space remains a separate explicit action, so cancelling this form cannot create a space.

## Consent and membership

The first POST to `/api/note-invitations` returns the exact text, destination, current members, original's movement, and access disclosure. A whole personal note moves through the existing promotion primitive and leaves a pointer. A selected passage moves and leaves its pointer in the original; other private text stays personal. A note already in the destination stays there.

This is a **space invitation**, not a note-only permission. New members can read and write all its notes, files and artifacts, past and future. Existing members retain their role, including viewer access. The preview says this before confirmation. Linked personal artifacts do not transfer with a note.

Confirmation binds the inviter, source ID/version, full selection and recipient, destination, and visible roster to a ten-minute staged token. The token carries a digest of request values rather than the note text or email. It reuses existing promotion confirmation, invitation budgets, exact verified-email identity binding, and row-level access rules. Destination and source locks protect confirmation; promotion, membership admission and token consumption commit in the API transaction together. Stale content, changed recipients or roster, expiry, destination conflicts, and exhausted invitation budget fail without partially moving the note.

Cancel sends no confirmation and changes no content or membership. Preparing a personal-note preview can leave the existing expiring promotion staging record. Repeating the same successful confirmation returns the existing result; it does not create another identity, note, or membership. A retry after membership removal cannot restore that membership.

## Passing the invitation

Reef sends no email. The inviter copies the existing invitation message/link controls and delivers the link themselves. A configured web base URL is needed to produce the link. The message names the inviter and exact sign-in email, but omits the private note title and text. Its URL is:

```
/app/invited/<space UUID>/note/<note UUID>?entry=invitation
```

The IDs and fixed entry token confer no authority. The existing validated return-path flow retains the exact source destination through sign-in, cancellation and retry. The recipient must sign in as the account with membership; an email-domain match grants nothing. Signed-out requests fail; wrong accounts, removed access and removed notes return an indistinguishable unavailable response. Every source read rechecks membership.

## Evidence and remaining work

Local tests use only `reef_plg_signup_test`. They exercise exact whole/passage previews, cancellation, stale/expired consent, atomic rollback, retries/concurrent confirmation, existing members and viewers, wrong accounts, source removal, revoked access, and verified sign-in preserving the source destination. Chromium checks cover both 1280px and 390px layouts, copy-ready handoff, cancellation, confirmation and recipient landing. See `tests/test_note_invitations.py` and `frontend/e2e/note-invitation.pw.ts`.

No new schema, mail service, referral field, acquisition event, or private-content analytics is introduced. Durable invitation sent/accepted and subsequent shared-use measurements are explicitly deferred to the coordinator's RUG-190 work; producing/copying a link is not proof of delivery. The explicit recipient POST is available as an integration seam, while a GET must never mean acceptance. File/artifact-specific sharing remains with its existing flows; this feature deliberately handles notes and passages. Live assistant behavior and a production second-person trial are still evidence gaps, as in RUG-124. Admission rollout stays off.
