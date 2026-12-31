# Pre-opening recovery evidence — 31 December 2026

RUG-185 remains **In Review** pending runbook review. The fresh external restore
passed. The `files/` lock missing at 15:23 UTC was added after explicit user
approval and verified at **16:22:02 UTC**. That retention blocker is cleared;
signup stays closed. This record authorizes no further retention change,
cleanup, notification or opening cohort.

Documentation base: `10965b779e175b602120e0a005c760259f7cca2d`. The fresh drill
used the canonical scripts from `77f6a7ac63b0f3c58a1d435c6f51e37ef516cc32`.
Only numeric/date metadata is retained here; no private document content,
object keys, credentials or restored database accompanies this record.

## Fresh external restore and isolated file recovery

At **15:18:53 UTC**, the newest plausible external dump was timestamped
**03:00:58.727 UTC**, size **31,422,763 bytes**, age **12h 17m 55s**. The prior
dump was **23h 57m 47s** earlier; one plausible dump occupied today's
03:00–04:00 UTC scheduled window. This proves observed freshness, not future
schedule reliability or a guaranteed recovery-point objective.

The established `railway run` injection targeted only Reef's production
`reef-backup` service. A reviewed local allowlist passed the four backup S3
settings and ordinary process/tool settings to `scripts/restore_drill.py`;
live database, migration and backup database DSNs were excluded. The archive
stayed in memory. PostgreSQL used pgvector 18, `--network=none`,
`--log-driver=none`, and a 2 GiB tmpfs; final cleanup left **zero**
`reef-drill-*` containers.

| Check | Result |
|---|---|
| Independent archive COPY counts versus restored tables | 5 persons, 12 memberships, 78 engrams, 558 attachments; equal |
| Anonymous restricted-role reads | Denied; numeric assertion 1 |
| Authorized member reads and unrelated membership/note reads | Allowed/denied respectively; numeric assertion 1 |
| Authorized file reads and unrelated file reads | Allowed/denied respectively; numeric assertion 1 |
| Download, restore, verification and cleanup | 5.5 seconds; excludes operational cutover |
| One external file copy into an empty local in-memory destination | 12,941 bytes; 0.361 seconds including readback/retry |
| File verification | HEAD size, key SHA-256 prefix and full SHA-256 against a separate backup readback all equal; retry made no write |
| Synthetic `tests/test_file_recovery.py` | 3 passed in 17.72 seconds against only local `reef_plg_entry_test` |

The file check used backup list/HEAD/GET and `reef.recovery.repair` against an
in-memory destination, discarded when the process exited. It did **not** read
a live private row, call `recover_file --restore` against production, delete
an original, or write to a live bucket. The separate synthetic tests cover
metadata recovery, permanent deletion and grace behavior. One recovered copy
does not establish original-versus-backup equality or coverage of all 558
attachments. No backfill or old-copy cleanup ran.

A file uploaded after the nightly run has no external copy until the next
successful copy run. A lost original without a copy is unrecoverable through
this path. Damaged existing originals are not overwritten by repair. A
permanently deleted row is not a valid recovery target; never use a stale
restored row to bypass that boundary. Everything remains in one Cloudflare
account, so this is not protection against loss of that account.

## Live EU retention readback

At **15:23 UTC**, ephemeral official Wrangler **4.177.0** used the existing
authorized OAuth login from a directory without project configuration. No
global install, new login, credential inspection or retention mutation occurred
during that initial read-only check.

```sh
WRANGLER_SEND_METRICS=false npx --yes --package=wrangler@4.177.0 \
  wrangler r2 bucket lock list reef-backups --jurisdiction eu
WRANGLER_SEND_METRICS=false npx --yes --package=wrangler@4.177.0 \
  wrangler r2 bucket lifecycle list reef-backups --jurisdiction eu
```

Initial observed rules at 15:23 UTC, before the approved correction:

| Kind | Name | Enabled | Prefix | Condition/action |
|---|---|---|---|---|
| Lock | `lock-backups-30d` | Yes | `backups/` | after 30 days |
| Lifecycle | `expire-backups-45d` | Yes | `backups/` | expire after 45 days |
| Lifecycle | `Default Multipart Abort Rule` | Yes | all prefixes | abort incomplete uploads after 7 days |

There was **no `files/` lock**, and no completed-object expiry for `files/`
or `pending-delete/`. The incomplete-upload rule is not file-copy expiry.
This supersedes the older runbook assertion and RUG-203's unverified lock report.

### Approved files lock correction

After explicit user approval, both lists were re-read and still matched the
initial observation. The established Reef account and configuration-free
directory were used to add exactly one rule: `lock-files-30d`, **enabled**,
prefix exactly **`files/`**, condition `Age` / `maxAgeSeconds: 2592000`.
The reviewed official Wrangler command returned exit **0** and confirmed the
rule was added; no retry or duplicate add was needed:

```sh
# Historical execution record; do not rerun without checking current rules.
WRANGLER_SEND_METRICS=false WRANGLER_HIDE_BANNER=true CI=true \
  npx --yes --package=wrangler@4.177.0 wrangler r2 bucket lock add \
  reef-backups lock-files-30d files/ --retention-days 30 --jurisdiction eu --force
```

`--force` skipped the CLI confirmation only after explicit user approval.
Post-write readback at **16:22:02 UTC** returned exactly these locks:

| Name | Enabled | Prefix | Condition |
|---|---|---|---|
| `lock-backups-30d` | Yes | `backups/` | after 30 days |
| `lock-files-30d` | Yes | `files/` | after 30 days |

The original lock matched the pre-write listing. The complete lifecycle
listing was **byte-for-byte unchanged**: `expire-backups-45d` and the default
7-day incomplete-multipart abort, both enabled. No `pending-delete/` rule,
blank-prefix lock, indefinite lock or whole-configuration replacement was
added. No objects were uploaded, overwritten or deleted. The original `reef`
bucket, signup and all other settings were untouched. This clears the observed
missing-lock blocker, without extending the task to cleanup or opening signup.

Cloudflare documents that rules cover existing and new matching objects once
an update succeeds. Protected overwrites, deletes and lifecycle removals fail;
new objects can still be created. The longest applicable lock wins. Single
S3 deletion refusal is `409 ObjectLockedByBucketPolicy`. The API permits
removing or shortening rules, which can allow deletion again: this is reversible
configuration, not irreversible compliance-mode retention. Any early removal
needs separate approval and weakens protection. [Bucket-lock behavior](https://developers.cloudflare.com/r2/buckets/bucket-locks/),
[configuration API](https://developers.cloudflare.com/api/r2/buckets/locks/methods/replace/),
[Wrangler syntax](https://developers.cloudflare.com/workers/wrangler/commands/r2/).

The approved condition is **object age**, separate from the application's
30-day pending-delete timer. An existing object's age is not reset by adding
the rule; an old copy past that age is not promised a fresh 30-day lock. The
precise existing-object expiry boundary was not empirically tested here.
The rule cannot repair a past unprotected interval or prove copy completeness.

In shipped `src/reef/recovery.py`, the nightly job marks a missing ready row,
waits 30 days from the marker, then deletes the copy before its marker. Copies
normally predate markers, so the approved age lock should not extend this
grace. A refusal retains the marker, reports failure and retries. The expected
cleanup is within 32 days of forgetting under successful nightly operation,
below the public 45-day ceiling; outages or repeated failures can breach it
and require intervention, not a longer lock. The lock itself is a minimum,
not an automatic deletion deadline.

No existing lifecycle rule conflicts with the approved prefix. Do not add a
`files/` expiry: it would delete old copies of still-live files after the lock
expires. Leave markers unlocked so the job can cancel them when a row returns.
Locks take priority over conflicting lifecycle deletion. [Lifecycle behavior](https://developers.cloudflare.com/r2/buckets/object-lifecycles/).

## Alert evidence reconciled

RUG-107's later comments supersede its stale unconfirmed-receipt wording:
Wouter confirmed inbox receipt on **22 December** (comment
`152b9090-2d65-4e34-8d05-9e0fac960acb`). Its **23 December** completion
(`ff8cda6c-7db3-4779-a2c5-9becd5e1d6b8`) records scheduled production
`reef.backup.verified` at **03:03:24 UTC**, with no alert firing. Earlier
isolated failure/missing-run drills each recorded a notification; the restore
audit detected the missing 10 December window. [RUG-107](https://linear.app/rugvin/issue/RUG-107).

The historical delivery gate is satisfied. No new email, alert rule or
injected production failure was used today. Historical delivery does not prove
that every future failure will be delivered.

## Managed recovery metadata (additional defense)

Read-only Railway targeting was explicit throughout:

- Project Reef: `38815b4a-12b2-4615-bc88-28ed15747941`.
- Production: `f7e32fa4-6088-4d66-b6a7-8fcc3f5f2464`.
- Postgres: `0d6b670a-4ce8-4f60-a688-5674a345a96d`.
- External backup service: `e7b27205-782f-4c88-b4cf-d1faa0e01f4c`.

No local CLI link changed. `railway postgres pitr status`, `schedule list`
and `backup list` with those explicit selectors showed PITR enabled/bucket
wired and a daily **04:50 UTC** snapshot schedule with **518400 seconds
(six days)** retention. Six snapshots span **26–31 December**; the newest was
created **31 December 04:50:08 UTC**, expiring **6 January 04:50:08 UTC**.
The volume was Ready. These are control-plane records, not restored snapshots.

The CLI's default live probe lacked an offered SSH key. Root then authorized
its existing operator identity explicitly; no key was generated or discovered.
`railway ssh --identity-file <existing-operator-identity>` with the same project,
environment and Postgres selectors succeeded. Read-only
`runuser -u postgres -- pgbackrest --output=json --log-level-file=off info`
returned status **0**, **16** full/differential backup records and **one**
archive metadata entry at **15:28:56 UTC**. The oldest listed full backup
completed **10 December 07:55:08 UTC**; the latest full ran **31 December
07:58:55–07:59:43 UTC**. Running the info command as root had been refused;
using the existing service user resolved that without configuration changes.

A `BEGIN READ ONLY` query of `pg_stat_archiver` returned **100096** archived
segments and **47** historical failures; latest success **31 December
15:28:45 UTC**, latest failure **22 December 10:12:28 UTC**, counters reset
**22 October 07:48:31 UTC**. Only counts/timestamps were emitted, no WAL or
private rows. Current archive activity and catalog entries do not prove an
unbroken PITR window or a successful managed restore. No restore was requested
from Railway. [Railway PITR](https://docs.railway.com/volumes/point-in-time-recovery),
[volume backups](https://docs.railway.com/volumes/backups).

## Remaining gates and next checks

1. **Missing-lock blocker cleared:** the user-approved file-prefix lock was
   applied and verified at 16:22:02 UTC, with all other rules unchanged.
   Signup remains closed; neither this correction nor a successful drill
   selects a cohort or authorizes opening it.
2. Merge the reviewed runbook evidence. Keep monthly, after-storage/access-change
   and pre-opening drills; report actual snapshot age and uncovered intervals.
3. For managed recovery assurance, separately authorize an isolated managed
   restore and continuity check. This additional defense is not substituted
   for the already exercised external dump, nor asserted as a new mandatory
   opening requirement.
4. Full file-copy inventory/original equality and actual expired-copy cleanup
   are not established by one sample. Any broader production inspection or
   cleanup needs its own authorized scope. Do not claim all 558 files covered.

No private bytes, database dump, auth log or raw service configuration is
committed. The evidence combines a real backup in a destroyed local restore,
a real backup-file read into a discarded local destination, separate synthetic
tests, read-only live metadata and one explicitly approved retention-rule
addition. It is not a production recovery exercise.
