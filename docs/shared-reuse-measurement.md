# Shared-note reuse measurement (RUG-190)

This optional pilot measures the explicit RUG-188/189 invitation/source flow. It is not a history of everybody's browsing, proof of message delivery, or proof that an assistant generated a correct answer. Collection defaults to off and requires all three existing/configured switches: `REEF_CALL_LOG`, `REEF_CALL_ONBOARDING`, and the separate `REEF_CALL_SHARED_REUSE`. No deployment settings are changed by this implementation.

## Events and attribution

A UTC week starts Monday at 00:00:00 UTC and ends at the next Monday, exclusively. The database supplies timestamps; callers cannot supply event dates, identity, contributor or arbitrary event labels.

- A successful, explicitly confirmed note invitation records one **offer** per recipient/note pair. Preparing or cancelling a preview, generating a link, copying it, and retrying an already consumed confirmation do not record acceptance or delivery. Repeated confirmed offers for the same pair coalesce while the record is retained.
- The recipient's **Open shared note** action may record acceptance of a known offer and an explicit open. Acceptance and the first reuse can therefore happen together. An authorized open without a measured offer still contributes to weekly reuse but does not invent an invitation or acceptance denominator.
- **Open original** explicitly records source navigation. Background GETs, focus refresh, clipboard revalidation, prefetches, MCP/tool reads, previews and search results never record opens. This signal describes an instrumented browser action, not bot detection or verified reading comprehension.
- Optional Yes/No feedback records the first response per reader/note/week, after an explicit measured open and for the current note version. A view or connector status is never helpfulness. A stale version, duplicate response or absent measured open cannot create a confirmation. The stored version freezes with the first response so a later edit cannot relabel that confirmation.

A note's contributor is the author of its first recorded revision, ordered by creation time and revision ID. Later edits, including an edit by the reader, do not transfer attribution. Personal-note promotion creates a new shared note: its first shared revision establishes its contributor. Unknown/deleted contributors, the contributor's own opens, and test accounts are excluded. Both the reader and contributor are checked; test inviters are also excluded from offers. Marking an account as a test account later also excludes its retained records from reports.

Authorization is checked independently of analytics. Each source request requires current access, and the database recording functions recheck membership/ownership. Removing membership stops new events but does not rewrite a previously authorized event. Re-inviting does not create another copy of a retained offer. There is no teammate-facing reading or acceptance receipt.

## Reports and denominators

Use the existing report entry point with a separate unit of analysis:

```
PYTHONPATH=src python scripts/onboarding_report.py --shared
```

`python scripts/shared_reuse_report.py` produces the same CSV when `PYTHONPATH=src` is set. Only fixed-window aggregates leave Postgres. There are no person, space or note identifiers, content fields, freeform values, or arbitrary date/filter arguments in the report. The output covers the current UTC week and eleven preceding weeks.

| Stage | Unit and denominator |
| --- | --- |
| `deliberate_reopen` | Distinct `(shared space, note)` pairs with a non-contributor open that week; multiple readers and repeated opens count once. No fabricated rate denominator. |
| `active_shared_spaces` | Distinct spaces with an eligible measured open that week. |
| `confirmed_helpful` / `not_helpful` | Reader/note/week confirmations or declines divided by measured reader/note/week opens. Each reader can answer once per note per week. These are explicit self-reports, not validated assistant answers. |
| `notes_with_confirmation` | Distinct space/note pairs with a Yes divided by the week's distinct opened space/note pairs. This aligns confirmations with the primary proxy's unit. |
| `invitation_offered` | Retained eligible recipient/note offers grouped by offer week. This is not a sent/delivered count. |
| `invite_accepted` | Explicit acceptance within `[offer, offer + 28 days)`, divided by offers in that cohort. |
| `first_reuse` | First deliberate open within `[offer, offer + 28 days)`, divided by offers. Median seconds runs from the offer to that first open. It is not time from the note's original creation. |
| `retained_recipient` | A later open on a different UTC date and strictly before first reuse + 28 days, among recipient/note pairs whose first reuse has already had the full 28 days. `pending` separately counts immature first reuses; an empty mature denominator gives no percentage. |

Repeated opens on the same UTC date do not establish return use. The weekly metric can count opens in several weeks, while the 28-day recipient return records only its first qualifying return. The primary metric is bounded to notes opened in the instrumented flow; ordinary direct note navigation elsewhere in the app is not silently inferred from GET traffic.

Weekly rows become calendar-complete after the week ends; offer/acceptance cohorts after the week end plus 28 days; recipient-return cohorts after the week end plus 56 days (up to 28 days to first reuse, then 28 days for return). These labels describe elapsed observation windows, not proof that collection was continuously enabled or that all product surfaces were instrumented. A report week without measurements has blank counts and `no_observations`, not a guessed zero. Supported observed rows say `instrumented_flow_only`. Delivery, snippet-only helpful answers and all-app shared-note navigation are explicitly `not_instrumented` with blank counts.

The signup report's original stages/denominators remain unchanged. Its shared-use placeholders continue to be unavailable for *signup cohorts*; `--shared` reports the separate shared-space/recipient units rather than dividing them by signup starts or fabricating an entry-attribution join.

## Proxy comparison and misses

Compare `deliberate_reopen` with `notes_with_confirmation`, and reader-level confirmations with their own denominators. A nonzero open does not imply a helpful answer. Answers obtained entirely from recall snippets, cached assistant context, uninstrumented direct navigation, or a person declining optional feedback are systematic misses. A snippet-only answer has no instrumented open/feedback path here and remains unavailable, never classified as unsuccessful. Network errors, disabled collection and failed best-effort writes also undercount; this report cannot turn those gaps into a product baseline or real-user retention claim.

## Privacy, deletion and isolation

Two bounded private tables hold UUID foreign keys and milestone timestamps/version numbers: `shared_invitations` and `shared_note_weeks`. They store no prompts, answers, titles, filenames, email addresses, raw URLs, session identifiers or freeform analytics fields. One reader/note/week row replaces an event stream. The original contributor is retained only as an internal UUID for attribution, exclusion and deletion.

Row-level security permits a person to read only their own recipient/reader records. Space owners and contributors cannot read others' acceptance or reading histories. The full personal export includes `data/shared-reuse.json` with the person's own source/space UUIDs and milestones; it omits actor/contributor/inviter identities. There is no shared-space export of reading histories.

Invitation milestones expire 90 days after the offer. Weekly rows expire 90 days after the UTC week begins, so their contained events live no longer than 90 days. The existing hourly maintenance loop purges both even when collection is disabled. Account/recipient, contributor, inviter (offers), note and space deletion cascade to the associated rows. Retained aggregate results can therefore shrink after deletion; no permanent aggregate cache survives those erasures.

The existing savepoint pattern isolates optional measurement failures from functional sharing/open transactions. Consent and permission failures still fail normally; analytics errors log only their exception class and do not prevent opening a source or acknowledging optional feedback. No delivery provider, production baseline query, migration of production data or settings change is part of this work.

## Reproducing synthetic evidence

Run against a disposable test database, never a production or another worker's database:

```
REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_signup_test \
REEF_SYNTHETIC_REPORT=/private/tmp/reef-plg-plan/RUG-190-synthetic.csv \
python -m pytest tests/test_shared_reuse.py::test_synthetic_report_denominators_and_privacy -q
```

The fixture creates synthetic accounts and measurements and exercises the real aggregate SQL. Weeks are relative to the run's current UTC week. It produces two mature first-reuse pairs, one qualifying return (50%), a pending pair excluded from the return denominator, and separate confirmation/open counts. This is a reproducible synthetic example, not real customer adoption or retention evidence. The test suite also covers access, opt-out, automatic-read exclusion, repeated/concurrent opens, edits, week/28-day boundaries, failure isolation, account deletion, export, retention, test-account exclusion and reversible migration shape.

The report test loads `scripts/shared_reuse_report.py` by its repository file
path, matching the first-wave report tests. This supports both the `pytest`
console entry point used in hosted CI and `python -m pytest`; it does not depend
on the repository root being added to Python's import path. A hosted failure was
reproduced locally with the console entry point before this fixture correction.
No report calculation, denominator, privacy assertion or runtime behavior changed.
