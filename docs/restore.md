# Restore

For the latest production drill, alert response, and file recovery, see the
[December runbook](runbook.md#backup-alerts-and-recovery-drills). The manual examples below use historical schema names.

Durability for the Postgres store: an observed off-platform dump path, a
managed-backup path whose current state still needs verification, and a
restore drill that proves the one thing that matters — the access model
survives. An untested backup is not a backup.

## Where backups live

**Railway's managed Postgres backups** — intended as the first line of
defense, with no code on our side. Their current PITR state, volume-backup
schedule, retention, and latest success were not verified in the 10 September
2026 review. Check the Railway dashboard (Postgres service → Backups) before
relying on them.

**Independent `pg_dump` to R2** — `scripts/backup.py`, intended to run as a
daily Railway cron service. The repository prescribes
`uv run python scripts/backup.py`; the live start command and schedule were
not reverified. This is a second, out-of-band copy that we can restore without
Railway support. Dumps land in the `backups/` prefix of the R2 bucket named by
`REEF_S3_BUCKET`, as `backups/reef-<UTC timestamp>.dump`, in `pg_dump
--format=custom` form. Logs show one successful upload and byte-count check
each day from 24 August through 10 September 2026. That proves the job ran and
the stored size matched the dump; the review retained no restore-test evidence
for dumps from this period.

Since 24 November 2026 the dumps land in the bucket `reef-backups`, which
locks `backups/` for 30 days and deletes it after 45 days; both rules were
verified that day. Dumps from before that date are in the old bucket `rif`
until they age out, by 8 January 2027. See Phase 4 of
[`runbook.md`](runbook.md).

## Required: the backup connection must bypass RLS

**This is not optional.** Successful production dumps show that the scheduled
path had a backup-capable credential during the observed runs; its current
variable inventory was not inspected. See Phase 4 of
[`runbook.md`](runbook.md). `pages`, `revisions`, and `attachments` all run
`FORCE ROW LEVEL SECURITY`, which — deliberately, per `docs/spec.md` and the
Task 2 migration — applies row security to the table *owner* too, not just
other roles. `pg_dump` issues `COPY <table> TO stdout` internally, and
Postgres refuses that outright on an RLS-protected table for any role that
is subject to the policy, superuser and BYPASSRLS roles excepted — it does
not silently dump zero rows, it errors:

```
pg_dump: error: query failed: ERROR:  query would be affected by row-level
security policy for table "attachments"
HINT:  To disable the policy for the table's owner, use ALTER TABLE NO
FORCE ROW LEVEL SECURITY.
```

Reproduced locally: `pg_dump` against the `reef` role (the app's own,
FORCE-RLS-bound role, matching how the app connects in production per
`docker/initdb/01-create-app-role-and-databases.sql`'s stated intent) fails
this way. `pg_dump` against the `postgres` bootstrap superuser succeeds and
produces a complete, restorable dump.

**Consequence:** `scripts/backup.py`'s `DATABASE_URL` must NOT be the same
connection string the `reef.server` app service runs with. The app's
connection is deliberately RLS-constrained — that is the entire point of
Task 2's design.

**Repository configuration since 7 Aug 2026.** `DATABASE_URL` is the
constrained app role, and the backup job is prescribed
`REEF_MIGRATION_DATABASE_URL` or a dedicated `REEF_BACKUP_DATABASE_URL`.
Successful dumps show that a suitable production credential was available
during the observed runs; the 10 September review did not inspect the live
variable names or inventory. Before 7 August the app itself ran as the
superuser, so this separation did not exist — see the header comment in
`docker/initdb/01-create-app-role-and-databases.sql`.

The alternative, if you ever rebuild this: a dedicated role created with
`BYPASSRLS` (not full
`SUPERUSER`) reserved for backups only, analogous to how local dev keeps
`postgres` (bootstrap, superuser) separate from `reef` (app, RLS-bound). A
role with plain `BYPASSRLS` is preferable to superuser for this: it is
enough to make `pg_dump` work and nothing more.

Locally this repo's `docker-compose.yml` already keeps these separate:
`postgres` (bootstrap superuser, used only for migrations/backups/admin)
vs. `reef` (the app's own role, created without `SUPERUSER` or `BYPASSRLS`
specifically so RLS is enforced against it the way it will be on Railway).
The backup cron's `DATABASE_URL` should be built the same way: a role
distinct from the app's.

## Restore invocation

```bash
# 1. Dump — must run as a role that bypasses RLS (see above). Locally:
docker compose exec db pg_dump --format=custom -U postgres -d reef > reef-<stamp>.dump
# In production this is scripts/backup.py, whose upload lands in R2 at
# backups/reef-<stamp>.dump — download that object first.

# 2. Target database, owned by reef — not created by reef. The reef role has
#    no CREATEDB privilege (deliberately: it is the RLS-constrained app
#    role, not an admin role), so this must run as the bypass-RLS role,
#    and the -O/OWNER matters: Postgres 15+ no longer grants CREATE on the
#    public schema to non-owners by default, so a database left owned by
#    whoever ran createdb (postgres) would make every CREATE TABLE in the
#    restore fail with "permission denied for schema public" once pg_restore
#    connects as reef.
docker compose exec db createdb -U postgres -O reef reef_restore

# 3. Restore — run through the same Postgres major version as the server
#    (here, via docker exec, so it uses the container's own pg_restore). A
#    host-installed pg_restore from a different major version will refuse
#    the dump outright ("unsupported version ... in file header") — on a
#    Mac with Homebrew's default (non-versioned) postgresql formula this is
#    likely, since that formula tends to lag the server's major version;
#    install/use postgresql@17 specifically, or just run pg_restore inside
#    the container as below.
docker compose exec db pg_restore --clean --if-exists \
  -U reef -d reef_restore reef-<stamp>.dump

# 4. Verify — the numbers that actually matter
docker compose exec db psql -U postgres -d reef_restore -c \
  "select (select count(*) from pages) pages, \
          (select count(*) from revisions) revisions, \
          (select count(*) from memberships) memberships;"
```

Expected: counts matching the source database. **If `memberships` is zero
the restore is useless** — the access model, not the content, is the part
that must survive. A restore with pages but no memberships silently drops
the entire privacy boundary: every cove would resolve to "no unique cove
for this principal" and every read/write would deny, or worse, a bug
downstream could reintroduce access to everyone.

Also worth checking after any real restore: connect as the app's own role
(`rif` locally) with no `app.person_id` set and confirm `pages` reads back
zero rows — proof RLS is still armed on the restored database, not
accidentally dropped or left `NO FORCE` by the restore process.

### Local rehearsal performed for this task

Ran the exact sequence above, verbatim, against local Postgres only
(`docker compose`, port 5433) — no Railway, no R2, no production data.
Source `rif` database held 13 pages / 26 revisions / 4 memberships (from
the `import_mark.py` rehearsal, run twice to also prove re-imports don't
duplicate pages). `pg_dump -U postgres` succeeded; `pg_dump -U rif`
reproduced the RLS error above. `createdb -U rif` (no `-O`) reproduced
"permission denied to create database" — `rif` has no `CREATEDB`. A
host-side `pg_restore` (Homebrew's default `postgresql` formula, v14)
against the v17-format dump reproduced "unsupported version (1.16) in file
header" — hence running `pg_restore` through `docker compose exec` above,
which uses the container's own matching-version client. With those three
fixes applied, the documented commands restored cleanly into a scratch
`rif_restore` database: counts matched exactly (13 / 26 / 4), and a
post-restore RLS check (connecting as `rif` with no principal set)
returned zero rows, confirming FORCE RLS survived the restore.
`rif_restore` was dropped afterward — it was a rehearsal database, not a
fixture to keep around.

This proves the restore *mechanics* (the exact commands above) are correct.
It does not add evidence about the production cron or newer dump contents;
those are tracked separately in Phase 4 of [`runbook.md`](runbook.md).

**Superseded 7 Aug 2026 — the drill has now run against production.** One
real backup was taken (`backups/rif-20260807T140148Z.dump`, 195,004 bytes),
downloaded from R2, and restored into a scratch `postgres:18` container.
Counts matched production exactly: 22 pages, 26 revisions, **2 memberships**,
1 person, 2 coves. RLS survived — as `rif_app` with no principal the restore
returned zero pages, and `FORCE` was still set on all four protected tables.

This 7 August drill remains the restore proof. Separately, archived notes date
the `reef-backup` setup to 24 August. Its first manual execution uploaded and
size-verified
`backups/reef-20260824T150406Z.dump` (1,055,181 bytes); logs show the same
successful size check near 03:00 UTC daily through 10 September. Size
verification is not a restore drill, and the review retained no evidence of a
restore test for any 24 August or newer dump.

**Version pinning matters in both directions.** The dump is v18 format:
`pg_dump` must be ≥ the server's major version to produce it, and
`pg_restore` must be ≥ that to read it. A Homebrew v14 or the v17 in this
repo's `docker-compose.yml` will refuse it outright.

## Attachment-byte retention — R2 has no versioning

Image bytes live in R2 as opaque-keyed objects (`attachments.object_key`,
never derived from `cove_id` — see `src/reef/attachments.py`), outside
Postgres entirely. `pg_dump`/`pg_restore` only ever covers the metadata row
(`attachments` table: key, mime, size, description, status) — never the
bytes themselves.

**An earlier version of this document said to enable R2 object versioning.
R2 does not have it** — `GetBucketVersioning` and `PutBucketVersioning` are
both unimplemented. The equivalent is a **bucket lock**, which prevents
deletion and overwriting rather than letting you recover afterwards. See
Phase 4 of [`runbook.md`](runbook.md) for the two prefix-scoped rules to
consider. Their live state was not verified in the 10 September review.

Reef writes each upload to a fresh `attachments/{uuid}-{hash}` key, but it
also deletes stored objects when files, images, or coves are deleted. The
database row is committed before object deletion. An indefinite lock can
therefore make deletion fail after the metadata is gone, leaving an
unreachable retained object. Verify the live rules and confirm that this
tradeoff is intended before treating a lock as an active safety control.

A restored Postgres database with attachment rows intact but a bucket with
no lock configured still has working object keys. Locks protect against
*loss*, not against restore working in the first place.

## Exports are portability, not a backup

The scoped Markdown export and the original `python -m reef.export` command
write the current page version with YAML frontmatter (`src/reef/export.py`,
import-compatible with `scripts/import_mark.py`'s `parse_markdown`). The JSON
option similarly carries current bodies and metadata.

The web app's **Dump my data** archive goes further: current Markdown pages,
the raw index, full visible revision history, stored file bytes and metadata,
membership display names, and the caller's sharing audits. Missing object
bytes are recorded explicitly in `data/file-errors.json`, never omitted
silently.

Even that full archive is a portability bundle, not a database restore. It
does not contain the database schema, RLS policies, every member's email and
identity binding, pending storage rows, or the complete multi-person access
topology. Use it to inspect or recover a person's visible content; use the
Postgres dump plus R2 for an operational restore.
