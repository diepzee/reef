# Bounded personal signup

RUG-186 extends the existing open door. Public rollout remains **off**. No
production settings, accounts, alerts or backup jobs were changed for this work.

## Admission controls

All four settings must be explicit before a stranger can create an account:

| Setting | Meaning | Default |
| --- | --- | --- |
| `REEF_OPEN_SEATS` | Total current accounts marked `joined_open_door`, including earlier cohorts | `0` (closed) |
| `REEF_OPEN_UNTIL` | Inclusive closing date, using the existing server-local date rule | Empty (closed) |
| `REEF_OPEN_COHORT` | Comma-separated exact verified email addresses, or a deliberate `*` for all verified addresses | Empty (closed) |
| `REEF_OPEN_PER_HOUR` | Maximum new open-door accounts in a rolling hour | `0` (closed) |

Choose these limits from the approved rollout and operating budget. This change
sets no growth target or positive production default. Setting seats or the hourly
cap to zero, clearing the cohort, or ending the date closes admission. Settings
are process configuration: apply the change to every running instance through the
normal configuration/restart procedure. This is not a database-backed live switch.

The cohort is checked both before offering consent and at the join POST. Domains
never match implicitly. The database takes the existing global advisory transaction
lock before checking the seat and hourly counts and writing an identity. Seats
include all current open-door accounts, not just the selected cohort; deleting an
account releases its seat, preserving the existing seat-count semantics. The
hourly allowance counts successful admissions in a separate anonymous timestamp
ledger with no person reference, so deleting and recreating an account cannot
reset that allowance. Expired timestamps are removed on the next new admission
attempt; members cannot read or change the ledger. Actual
invitations bind through the existing flow and do not spend open-door seats.

Admission creates no model calls or file uploads. It reuses existing account
storage allowances, file limits and embedding/reading/dream budgets rather than
adding a second cost system. The hourly cap limits successful account creation,
not HTTP attempts or provider traffic; this is not a general DDoS limiter. Exact
email cohorts provide the narrow initial rollout. Broader rollout still needs an
operator's review of aggregate costs and upstream/edge abuse controls.

## Identity, consent and destinations

An unknown subject needs a nonempty string subject and a usable email with
`email_verified` **exactly boolean true**. The admission wall rechecks this instead
of interpreting every authentication refusal as permission to join. Existing
subjects remain the durable identity even if the provider's email changes.

The join cookie holds the validated app return path and the verified identity for
ten minutes. A verification marker invalidates older consent cookies issued before
this fix; those visitors sign in again. The callback and join response use
`safe_return_path`, and the page navigates to the server's returned destination.
The fixed `entry` query survives alongside invitation destinations. No referral
fields, raw attribution storage or domain-based membership were added.

New sign-in clears old consent. Cancellation clears the browser's consent and
OAuth/signup cookies without creating an account. An expired or lost-response
attempt offers sign-in again at the same validated destination. Replayed consent
for an already bound identity is refused, including after session revocation;
recovery uses fresh provider authentication. Identity conflicts return refusal,
not a duplicate account or a subject rebound to another email. Personal-space,
session and admission writes share a transaction; a failed creation can retry.

Personal signup uses `ensure_personal_space` unchanged: exactly one private
personal space with its existing system Persona stub and no user content. This
preserves the application's onboarding contract rather than making a literally
zero-engram space. It creates no team memberships. A revoked invitation stays
revoked, and a different verified address cannot access the invited space—even
when it shares the same email domain. Removing a team invitation is not a global
account ban: the address may create a personal account if the cohort permits it.

The existing signup-start/verified measurement and admission audit event remain.
The integrated auth route passes the strict acquisition entry parser into the
existing `onboarding.start` call, preserving first touch and unknown/direct distinctions.

## Rollout evidence reviewed on 30 December 2026

- [RUG-107](https://linear.app/rugvin/issue/RUG-107) is **Done**. Its 23 December
  completion comment confirms both alert email receipt and the first scheduled
  production verification event. The older description's unconfirmed-delivery
  caveat is stale.
- [RUG-185](https://linear.app/rugvin/issue/RUG-185) remains **In Review**. The
  22 December isolated dump restore verified counts and membership isolation;
  download through cleanup took 5.8 seconds and the observed dump interval was
  24h 03m 31s. Its older same-bucket and missing-copy caveats were superseded by
  RUG-203. The ticket still calls for a drill before opening signup, monthly,
  and after recovery changes. This work performed none.
- [RUG-203](https://linear.app/rugvin/issue/RUG-203) is **Done**. The 28 December
  completion comment reports 543 ready files with 543 correctly sized copies,
  no remaining same-bucket copies, and a byte-identical 1.5 MB PDF restore into
  an empty local bucket. Wouter set the 30-day lock; it was not independently
  read back. Restoring into the live primary bucket was not tested. Recovery
  still depends on one Cloudflare account.
- [RUG-124](https://linear.app/rugvin/issue/RUG-124) remains open for sending
  invitation email. Link-based invitations are shipped; a full second-person
  production invitation trial remains unrecorded. This change preserves the
  existing link and exact-address permissions without sending mail.

Before enabling admission, reconcile RUG-185's remaining review with the newer
recovery evidence, obtain the required pre-opening backup check, and select the
cohort, ceilings and end date. Do not treat this implementation or ticket states
as permission to open rollout. Live primary-bucket restore, lock readback and
second-person invitation verification remain explicit evidence limits.

## Local verification and integration

Use `REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_plg_signup_test`.
The tests never use the shared `reef_test` database. Coverage includes closed and
full admission, cohort changes, hourly exhaustion and recovery, concurrent final
seats and duplicate identities, invalid claims, spent/revoked consent, cancellation,
expiry, validated destinations, wrong-address and revoked invitations, transaction
rollback, measurement and the frozen migration's upgrade/rollback/reapplication.

The migration is `2026-12-30T16:10:00:000000`. It adds the bounded five-argument
admission function and replaces the four-argument body with a restricted function
that always returns zero rows. Both retain Reef definer ownership, fixed search
paths and grants to the app roles only.

The Dockerfile runs `scripts/migrate.py` before starting the new server. The
migration lock serializes migrations, not requests from a previous app container;
`migrate.py` explicitly anticipates overlapping rolling deployments. Closed defaults
and the rollout-off instruction are not proof that every running old build has its
legacy settings unset. No live production configuration was queried for this work.
The old-call overload therefore makes a previous app's join request refuse normally,
without a missing-function error or a route around the new hourly/cohort controls.

An **app-only rollback** keeps that fail-closed overload: old builds cannot admit
new users, while normal existing-account sign-in remains available. A **coordinated
schema rollback** explicitly restores the former four-argument admission behavior
and drops the hourly ledger; it removes the new limits. Close admission on all app
instances first (zero the legacy seat setting or clear the closing date), then
coordinate the matching app/schema rollback. Do not rely on new cohort/hourly flags
to close an old build that does not read them. Rolling forward reinstalls both the
safe compatibility function and the bounded current function.
No model or shared fixture change is needed; admission test fixtures reset their
own ledger. The migration takes no production rollout action. Browser checks use a rendered consent page with local stub responses;
they do not exercise real AuthKit or production. The complete combined migration chain was also rebuilt in the dedicated
`reef_plg_measure_test` database. Integrated backend tests exercise real local
admission, sessions, source writes, PDF extraction, retrieval and attribution.
OIDC and object storage are test doubles; external WorkOS, real assistant answers
and uncoached real-user trials remain outside this validation.

## Landing copy and public eligibility

The landing sentence distinguishes an exact-email cohort from the deliberate
`*` public cohort. Public copy says verified email addresses may sign up, with
limited places and hourly signups, and asks visitors to check availability.
It does not query seat occupancy or the admission ledger, so a full seat/hour
window must never be advertised as guaranteed capacity. The join transaction
remains authoritative. Missing bounds and expired dates use the existing closed
copy; HTML is revalidated so stale public copy is not retained. The next step
remains `/app/connect?entry=home`. This copy change enables no signup setting.
