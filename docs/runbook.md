# reef — go-live runbook

Dreaming is off by default (`REEF_DREAM_ENABLED=0`). The journal and undo
are available, but this release has no dream planning job or model call. The checked
apply path allows at most `REEF_DREAM_MAX_ACTIONS=200` changes per space;
below 200 search/use pairs it allows `REEF_DREAM_SMALL_CAP=10` rewrites.
Turning the switch off stops new applies and leaves existing history and
undo available. The existing embedding worker calls `reef.dreams.after_embedding`
after success. With dreaming off, this hook does no queries. Once every
changed section has its current vector, it queues `check_dream`; that job
runs `late_check` as the dream's person in its own transaction. Check failures
retry without rolling back vectors or their charge. With no embedding service, the future
dream caller must call `late_check` directly; search replay is not built yet.

Reef went live on **6 Aug 2026**. This document is now two things: a record of
how it got there, and the list of what is still open. Each phase explains what
it does, why it exists, and what "done" looks like. The completed phases keep
their instructions rather than being deleted — they are what you would follow
to stand the service up again.

| Phase | State |
|---|---|
| 1 — Prove the connection works | **Done** on desktop, 6 Aug 2026. Phones untested |
| 2 — Who is allowed in | **Partly done** — one person seeded; invitation completion remains unverified |
| 3 — Deploy the real service | **Done**, 6 Aug 2026 |
| 4 — Storage and safety nets | **Partly verified** — fresh isolated restore passed 31 Dec 2026; managed backup/PITR metadata read back; `files/` lock corrected after approval and verified at 16:22 UTC ([evidence](restore-readiness-2026-12-31.md)) |
| 5 — Content: the import | **Done**, 6 Aug 2026 |
| 6 — Protocol and personas | **Redesigned 9 Aug 2026** — the protocol ships with the product (`src/reef/protocol.md`), no longer an engram; `meta/persona.md` is still the smoke-test placeholder |
| 7 — Measure the context ceiling | **Open** |

## Artifact viewer host

`REEF_VIEW_ORIGIN` is empty by default. In that state the app shows artifact
source. To turn previews on, the operator:

1. Deploys the server and viewer build together. The image must hold
   `frontend/dist-view/index.html` and `frontend/dist-view/lib/`, beside the
   main app build. With a custom `REEF_STATIC_DIR`, keep `dist-view` beside it.
   The viewer's meta tag keeps `__REEF_APP_ORIGIN__` until `/frame` replaces it
   with the origin of `REEF_BASE_URL`.
2. Adds `view.reefwith.me` to the same Railway service and configures its
   Cloudflare DNS record and TLS. Keep the main site's host unchanged.
3. Sets `REEF_VIEW_ORIGIN=https://view.reefwith.me` and checks that
   `REEF_BASE_URL` names the main site. Use a separate hostname. Keep
   `REEF_DEV_INSECURE` off: session-family cookies then use `__Host-` names,
   `Secure`, `Path=/` and no `Domain`.
4. Checks that `/frame` and `/lib/<file>` work on the view host, with the
   frame policy and no cookies. `/api/me`, `/mcp`, `/app`, `/` and
   `/.well-known/oauth-authorization-server` must answer 404 there. `/frame`
   must answer 404 on the main host. `/api/me` on the main host reports
   `view_origin` to the app.
5. Checks the viewer in the browser in light and dark. Clearing
   `REEF_VIEW_ORIGIN` returns the app to source only.

The host check uses `Host`, never the upstream request scheme: Railway
terminates TLS before the app. `/frame` has `Cache-Control: no-cache`.
Library files allow `Access-Control-Allow-Origin: *` for the opaque inner
frame and revalidate with ETag or Last-Modified.

Old session names are still read and renewed under `__Host-reef_session`.
Remove the production fallback seven days after release in a follow-up
ticket: 31 December 2026 for a 24 December release; move that date if the
release moves. Keep plain names for local HTTP development. Clearing a
cookie clears both names. The React migration widens the kind constraint;
its rollback refuses while React artifacts exist so no source is lost.
Rolling the code back to 3.7.0 or older has two effects: people signed in since
must sign in again, and an export fails for a space that holds a React artifact.

## Artifact sharing storage

The sharing migrations add `artifact_shares`, narrow database functions and
the report lookup. Public links use `<REEF_BASE_URL>/a#<token>`. The fragment
stays in the browser; the page sends the token in a POST body, never in the
path or query. Deploy `frontend/dist-share/index.html` and its `assets/`
directory beside the main build. A missing build answers 404. The public
page forbids framing and third-party scripts, styles and images. SVG previews
may use data images. It frames only `REEF_VIEW_ORIGIN`, and sends no-store,
no-referrer and noindex.

A link allows viewing only. Its 256-bit token is returned once; only its
hash is stored. Never put a token or hash in a log, report, tracing field or
error. The app role cannot read stored hashes. Named shares match the signed-in
person's verified address on each request. They return only the covered
version and its level, plus the share id. They grant no space membership.
Existing recall, search, engram index and history queries stay member-only.
`load_index` names at most ten received shares from makers who currently
share a space with the reader, in `shared_with_you`, outside its budget.
`shared_by_others` counts every other live share without its title or ref.
The database checks that connection on each request; leaving the common
space hides the title on the next call. A supplied `share:<id>` still opens.
The web list has at most 200 summaries, known makers first, then newest,
and loads no source. The membership flag never leaves that boundary.
Each artifact allows at most 100 live grants, including concurrent creates.
Recipients can permanently remove their own grant with
`DELETE /api/shared/<id>` and the usual CSRF header. Members see it as stopped.
Exports read each covered source separately and include all live grants.
All dates from sharing carry an explicit UTC offset.
`share_artifact` stages making or
stopping a grant and requires the person's yes before a matching second
call. The private call log stores no returned link, and this tool's free-text
reason is omitted as well.

A fixed-version question names that version's title. A following share
explicitly covers the current version and every later one. Normal refusals
stay 404; unexpected database faults keep their error class for the operator
and answer 500 to signed-in callers, or 503 `unavailable` to link readers.
Only the route and error class are recorded, never exception text or tokens.

View and comment grants may name a fixed version. Otherwise they show only
the current version. Edit grants must follow the current version and require
the expected version when saving. Editing through a share cannot delete,
move, share on, or read earlier versions. Comment storage comes later.

Stopping, expiry, an operator block, deletion of the artifact or space, or
loss of the maker's write access closes a share on the next request. Leaving
or losing write access also stops the maker's grants permanently; rejoining
does not revive them. Account deletion removes grants made by that person
and named grants to their verified address. A later account at that address
inherits none. Exports include safe grant metadata for members and only the
covered versions for named recipients, without tokens or hashes.

**Public request limits.** The server trusts no client-address header:
neither `CF-Connecting-IP`, `X-Real-IP` nor `X-Forwarded-For`. The socket peer
is Railway's proxy, not the visitor. Two constant-memory windows in
`web/public_shares.py` admit 120 link reads and five reports per minute per
process. Each endpoint has its own budget. A full window answers 429 with
`Retry-After`, for every token, before reading its body or using the
database. Public JSON bodies are capped at 1,024 bytes. These limits do not
gate the signed-in app, named-share routes or MCP. They limit load, not who
may read an artifact. Limits per visitor belong in a Cloudflare rule on
`/api/shared/link` and its report path; direct traffic to the Railway
hostname bypasses that rule. No proxy setting is changed by this feature.

**Reports.** In Logfire, match the message template `reef.artifact.reported`
for an alert. The event has `artifact_id`, `share_kind` (`link` or `named`)
and `report_reason` (`deception`, `harmful`, `private` or `other`). It holds
no token, hash, address or free text. Inspect the artifact by its id, then
block it with the script below if needed. Unknown, closed and malformed
public reports return the same empty 204 without an event; only the load
limit returns 429. Public endpoints bypass session and automatic request
tracing middleware, and contain parse and unexpected errors without logging
their message or body. Configure the alert in Logfire separately.

To block all shares of an artifact, use an operator environment with
`REEF_MIGRATION_DATABASE_URL`, then run:

```sh
uv run --frozen python scripts/block_artifact_shares.py <artifact-id> block
```

The connection must have row-security bypass rights. The app role cannot
change the block, including when inserting an artifact. The block lives on
the artifact, so making another share cannot get around it. Members may see
that sharing is blocked. To lift the block, run the same command with
`unblock`. This restores only grants that are otherwise still valid; stopped
or expired grants stay closed. The script prints the artifact id and the
result, never a link or credential.

The migration rollback removes all grants and sharing functions, but keeps
the artifacts and their versions. Roll back only if discarding those grants
is intended.

## Open items

The single list. Grouped by what each one is waiting on, because that is what
determines when it can happen — not by priority.

**Waiting on the operator's Web frontend setup**

- [x] **Web frontend environment and redirect.** Done 2026-08-09. The working
      configuration was non-obvious — see "Web frontend → Setup" for the full
      picture. Short version: `WORKOS_CLIENT_ID` must be the client id of a
      **WorkOS Connect OAuth application** ("Reef Web", PKCE, managed-by-you),
      not the environment/default application's client id — the AuthKit
      domain's `/oauth2/authorize` only resolves Connect applications, and
      anything else 302s to `oauth2/error?error=application_not_found`. The
      redirect URI lives on that Connect app (Connect → Applications → Reef
      Web → Sign-in callback).

**Waiting on a dashboard** (Railway's CLI cannot do these — verified, not
assumed: it has no command for cron schedules or start commands)

- [x] **Daily backup job observed.** Archived notes date setup to 24 Aug 2026.
      Logs show one successful upload and byte-count check near 03:00 UTC each
      day through 10 Sep 2026; this is not a restore drill. The exact command
      and schedule below are prescribed settings, not reverified live state.
- [ ] **Railway managed Postgres recovery.** On 31 Dec 2026, read-only metadata
      confirmed daily snapshots with six-day retention, PITR enabled, a successful
      recent base backup and archiver activity. A managed restore and continuous
      PITR window remain untested; these are additional defenses beyond the
      exercised external dump. See [fresh evidence](restore-readiness-2026-12-31.md).
- [x] **R2 bucket locks.** Verified 24 Nov 2026, after the move to two
      buckets: `reef-backups` locks `backups/` for 30 days, and `reef` (stored
      files) has no lock, so forgetting a file deletes it. Phase 4.

**Waiting on information or a decision**

- [ ] **Nathalie's invite.** Completion remains unverified. Check both the
      membership and first-sign-in subject binding; Phase 2 describes both
      states without recording the email.
- [ ] **`meta/persona.md`.** Still the 157-byte placeholder from the first
      smoke test, while every other engram got real content. `mark.md` already
      holds much of what belongs in it. Phase 6, step 2.

**Waiting on a phone**

- [ ] **Connector on a phone**, then on her account and tier. Phase 1,
      steps 5–6. The mobile app is the whole reason for the remote-MCP design.
- [x] **Context ceiling measurement.** Phase 7. Replaced by the spike of
      20 Nov 2026 (RUG-47), which measured the index and where Claude Code
      cuts a tool's answer. The phone is still not measured: that is part of
      RUG-81.

- [x] **`reefwith.me` cutover.** Done 2026-08-11. Domain live behind
      Cloudflare, WorkOS callback registered, `REEF_BASE_URL` flipped, and
      all three auth surfaces verified naming the same host. Every
      connector must be removed and re-added at `https://reefwith.me/mcp`.

**Known gaps, no external blocker**

- [ ] **`promotions` RLS is done, but check the pattern elsewhere.** The
      table shipped unprotected and was caught on 7 Aug. Worth a sweep for
      other tables added later without a policy.
- [ ] **Local dev database cannot migrate.** `reef` (local, port 5433) has the
      schema but zero rows in `migration`, so `scripts/migrate.py` tries to
      re-run the first migration and fails on `relation "persons" already
      exists`. Tests are unaffected — `conftest` builds `reef_test` directly.
- [x] **R2 lifecycle rule for `backups/`.** Verified 24 Nov 2026:
      `reef-backups` deletes `backups/` after 45 days, later than its 30-day
      lock, as it must be or the delete will not happen. See `docs/restore.md`.
- [x] **Remove the temporary rule on `reef`.** Done 25 Nov 2026. The move
      copied old dumps into `reef/backups/`, and the rule
      `remove-copied-backups` deleted them after one day. The folder was empty
      on 25 Nov, and the rule is removed.
- [x] **Delete the objects in `reef` that no file record points to.** Done
      24 Nov 2026: 110 objects, files that were forgotten while `rif`'s lock
      refused the delete, copied along in the move. Recount: 641 objects for
      641 file records.
- [x] **Revoke the key `reef-app` used for `rif`.** Done 24 Nov 2026: the
      token is deleted in Cloudflare. No other project used it.
- [ ] **Re-check the `postgresql-client-18` pin** whenever Railway upgrades
      its Postgres. `pg_dump` aborts against a newer server, so a server
      upgrade silently breaks every backup until the image catches up.
- [ ] **Post-quantum security: five checks still open (RUG-110).** The
      connections to R2, WorkOS and Logfire, whether Railway encrypts the
      database disk, and a real connector signing in after #262. See "Not yet
      verified" in `docs/security/post-quantum.md`.
- [ ] **Take away the app role's right to make temporary tables (RUG-95).**
      One script, run once with the `postgres` superuser credential. See "No
      temporary tables for the app role".

---

**Where the risk sits now.** RLS is enforced in production as of 7 Aug, and
the separate 7 Aug dump restored with `memberships` intact. Daily off-platform
dumps were observed through 10 Sep, with uploaded size checks only, and a
manual run on 24 Nov 2026 landed in the new backups bucket. R2 locks and expiry
were verified that day. The nightly run of 25 Nov 2026 failed on an empty
storage address (see "Storage variables are plain values" below); it was fixed
that morning and a manual run landed. The nightly runs of 10, 11 and 12 Dec
2026 failed on an empty database credential (same section); there are no dumps
for those three nights. It was fixed on 12 Dec and a manual run landed. See [backup monitoring and the December restore](#backup-alerts-and-recovery-drills). Railway managed backups remain
unverified.

---

## Phase 1 — Prove the connection works

> **Done, 6 Aug 2026 — for his account, on desktop.** The connector is
> configured against the real service and answers tool calls from Claude
> Code. The endpoint was `https://rif-app-production.up.railway.app/mcp` at
> the time; since 11 Aug 2026 it is **`https://reefwith.me/mcp`** — configure
> new connectors against that one, and see "Custom domain: `reefwith.me`"
> for why the old URL cannot simply be left in place. Claude registered itself with no client id or secret entered
> anywhere, so Dynamic Client Registration works. Identity binding works too:
> `principal_from_claims` requires a verified email to bind an unknown
> subject, and it succeeded, so AuthKit's **access token does carry `email`
> and `email_verified`** — the open question flagged in `spike/NOTES.md`.
>
> **Desktop is confirmed (7 Aug 2026). Steps 5 and 6 are not:** the connector
> has not been tried on a phone, and her account and tier have not been tried
> at all. Step 6 is blocked behind Phase 2 regardless — an authenticated
> stranger is denied until she has been invited.
>
> The phone check still matters even though desktop works. The mobile app is
> the whole reason for the remote-MCP design, and mobile hosts are the ones
> that may truncate large tool results — see Phase 7.

### Why this came first

Her assistant is meant to live in the Claude mobile app. That plan rested on
two things nobody had tested:

- Claude's connector sign-in completes against WorkOS AuthKit. Claude
  registers itself as a client automatically, so the identity provider has to
  support Dynamic Client Registration. **Settled — it does.**
- A custom MCP connector works on her plan, on her phone. **Still open.**

The spike tests both with no real data at stake. It is a server with one
tool, `whoami`, which returns who you are. That is all it needs to do.

If the test fails, nothing you have built is wasted. The store, the tools and
the tests all survive. Only the choice of surface reopens, and the fallback is
a web app instead of the Claude app.

### Step 1 — Create the WorkOS account

WorkOS runs the login page and tells your server who signed in. It is free up
to a million users a month. You need two.

1. Sign up at workos.com and create an application.
2. Turn on AuthKit. Copy the domain it shows you. It looks like
   `https://something.authkit.app`.
3. Open **Applications → Configuration** and turn on **Dynamic Client
   Registration**. This is the setting the whole test depends on.

**Done when:** you have the AuthKit domain written down and Dynamic Client
Registration is on.

### Step 2 — Deploy the spike

Railway builds the `Dockerfile`, which starts the real server by default. The
spike ships in the same image, so you point one throwaway service at it by
overriding the start command.

```bash
cd ~/Repositories/haai/rif
railway init --name rif-spike
railway up
railway domain
```

Copy the domain Railway gives you. Then set the two variables the spike needs
and tell it to run the spike instead of the real server:

```bash
railway variables \
  --set WORKOS_AUTHKIT_DOMAIN=<your-authkit-domain> \
  --set REEF_BASE_URL=https://<your-railway-domain>
```

In the Railway dashboard, open the service, go to **Settings → Deploy**, and
set the start command to:

```
uv run python spike/server.py
```

Then redeploy:

```bash
railway up
```

**Done when:** the deploy logs show the FastMCP banner and a line reading
`AuthKit tokens will be validated against aud=https://<your-domain>/mcp`.

### Step 3 — Set the Resource Indicator in WorkOS

The log line above is an instruction, not a status. AuthKit has to stamp its
tokens with an audience that matches what your server checks, or every call
will be rejected.

Go back to the WorkOS dashboard, turn on **Resource Indicators**, and add
`https://<your-railway-domain>/mcp` as a resource. Use the exact URL from the
log line.

**Done when:** the resource is saved and matches the log line character for
character.

### Step 4 — Connect from your own account

1. Open claude.ai in a browser.
2. Go to **Settings → Connectors** and add `https://<your-railway-domain>/mcp`.
3. You should be sent to an AuthKit login page. Sign in.
4. In a conversation, ask Claude to call the `whoami` tool.

**Done when:** your email address appears in what `whoami` returns.

**Look closely at that output.** Write down exactly which fields come back.
The real server needs both `email` and `email_verified` to match you to your
row. If either is missing, stop and say so — the fix is either a WorkOS
setting or a different FastMCP provider, and it is much cheaper to find out
here than in Phase 3.

### Step 5 — Connect from your phone

Open the Claude mobile app on your phone. Check the connector is there and
`whoami` still works.

**Done when:** `whoami` returns your email on the phone, not just the browser.

### Step 6 — Connect from her account, on her phone

This is the real test. Her plan, her device.

1. On her account, add the same connector.
2. She signs up through the AuthKit page. Use the email she will keep — it is
   how the real server will recognise her later.
3. Ask for `whoami`.

**Done when:** her email comes back on her phone.

### Step 7 — Write down what you learned

`spike/NOTES.md` now records what was observed: the WorkOS dashboard's real
layout (DCR lives under Connect → Configuration → MCP Auth, and ships
disabled), the corrected route table, that Claude registers itself with no
manual client id, and that `email` / `email_verified` do arrive in the access
token.

One gap left deliberately: **the field-by-field `claims` dict was never
captured.** The spike's `whoami` output went unrecorded before the real
server took over, so what is known about the claims is inferred from binding
succeeding. If that ever matters, log the dict once from the real server
rather than re-deploying the spike.

Still to fill in, after Step 4 above: any limit hit on her plan.

### If Step 6 fails

Her surface reopens; nothing else does. Everything in `src/reef/` survives
untouched, and his own connector keeps working over the same deploy — the
fallback is a web app for her, not a redesign.

---

## Phase 2 — Who is allowed in

**Why this matters:** WorkOS authenticates anyone who signs up. Something else
has to turn "authenticated" into "allowed", and that something is now an
invitation made on the Reef website, not a hand-edited migration. Inviting an email address creates
the person's row (if new) and their membership row *before* they have ever
signed in; an authenticated stranger nobody invited is denied by
`principal_from_claims`, and RLS denies them rows even if that check were
bypassed.

**Already done.** The seed migrations create one person — Wouter — his personal
space, and the `household` shared space he owns (slug `school` until the 9 Aug 2026 cleanup renamed it). You can deploy and use the system
solo today.

### Bringing anyone else in

As the space's owner, on the Reef website: open the space, choose to invite
someone, and enter their email and name. (Assistants cannot invite: the
tools have no administration.)

Then the person signs in to AuthKit with that exact address. On that first
sign-in Reef binds their provider subject, creates their own personal space,
and seeds `meta/persona.md` there for them. Nothing else is needed — no
migration, no restart. (The operating protocol is not seeded: since 9 Aug
2026 it ships with the product in `src/reef/protocol.md`, versioned with the
code so improvements reach every member on deploy. `instruct`
takes no space and replaces only `meta/persona.md` in the personal space; the web UI hides `meta/*` from listings.
One-time cleanup after that deploy: the now-dead `meta/protocol.md` rows in
Wouter's personal space and the shared space were deleted, and the shared
space's stale `school` slug was renamed to `household` — backup first, via
`REEF_MIGRATION_DATABASE_URL`.)

Two things to get right:

- **The address must match exactly**, including which Gmail if they have more
  than one, and the provider must report it verified. Reef binds to the
  provider's subject on first login, so changing their account afterwards means
  clearing their `subject` column by hand.
- **Say out loud what an invite grants** before you send it. Inviting happens
  on the website, not through an assistant tool. The invitee will permanently
  see everything in that space, past and future. Removal (also on the website)
  stops future access — it cannot unshare what was read.

If you typo an address, remove that member on the website. Removing someone
who never signed in also erases the orphaned person row, so the mistake leaves
nothing behind.

---

## Phase 3 — Deploy the real service

> **Done, 6 Aug 2026.** The real service runs at
> `rif-app-production.up.railway.app` — since 11 Aug 2026 also, and by
> preference, at `reefwith.me` — and step 3's check passes: `load_index`
> returned exactly `personal` and the shared space (then aliased `household`,
> briefly the slug `school`, renamed back to `household` on 9 Aug 2026), with no internal space identifiers
> and nothing belonging to anyone else.

**Why it's safe now:** the server *refuses to boot* HTTP without auth
configured (a final-review fix — misconfiguration is a crash, not an open
endpoint), and the store is empty anyway until Phase 5.

**How deploys actually happen.** Railway has `main` connected to the
production environment with *"Auto deploys when pushed to GitHub"* enabled.
**Merging to `main` ships to production.** There is no CI in this repo — no
`.github/workflows`, no tests gating the merge — so the merge button is the
deploy button, and nothing checks the build first.

Two consequences worth internalising:

- A pull request that looks harmless (a docs tweak, a copy change) still
  rebuilds and redeploys the live service. Check that it *builds*, not just
  that the diff reads well.
- The setting lives in the Railway dashboard, not in this repo, so nothing in
  the codebase reveals it. Railway → `reef-app` → Settings → Source shows the
  connected branch and lets you disconnect or disable it.

The `railway up` commands throughout this runbook are the *manual* path —
they upload your working directory directly, bypassing git. Useful for the
spike service and for recovering when a bad commit is already on `main`.

1. ```bash
   railway add --database postgres
   railway up
   ```
   The Dockerfile runs `scripts/migrate.py` on boot (advisory-locked), which
   applies the schema, RLS policies, and your Phase 2 seed.
2. **Verify the shared-space owner the multi-user-coves migration backfilled**
   (`rif_2026_08_08t10_00_00_000000`). For a space that predates ownership it
   assigns `owner_person_id` to the member with the lowest person id — an
   arbitrary pick, not necessarily the right one. Check it:

   ```sql
   SELECT s.slug, p.email
   FROM spaces s JOIN persons p ON p.id = s.owner_person_id
   WHERE s.kind = 'shared';
   ```

   If the wrong person came out owner, reassign before anyone relies on
   owner-only actions (inviting and removing members):

   ```sql
   UPDATE spaces SET owner_person_id = (SELECT id FROM persons WHERE email = '<the-owner>')
   WHERE slug = '<the-space>';
   ```
3. **Swap the connector** on both accounts from the spike URL to the real
   `/mcp` URL (same domain if you reused the service — then nothing to swap).
4. **Verify, on each phone:** `load_index` lists that person's `personal`
   space plus every shared space they belong to, with each space's member list
   — never a space they were never invited to, never anyone else's `personal`
   space (addressing is `personal` or a slug, and membership decides the rest;
   that's a tested invariant, but see it once with your own eyes).
5. **Verify the lock:** `curl -i https://<domain>/mcp` from anywhere →
   rejected, not a tool listing.
6. Commit ticking Task 6's deploy checkboxes — the code commit deliberately
   didn't claim the deploy was live.

---

## Phase 4 — Storage and safety nets

> **Partly verified, 10 Sep 2026.** Logs attributed to `reef-backup` show its
> first manual execution on 24 Aug uploaded and size-verified
> `backups/reef-20260824T150406Z.dump` (1,055,181 bytes), and logs show one
> successful size-checked upload near 03:00 UTC each day through 10 Sep. The
> separate `backups/rif-20260807T140148Z.dump` passed a restore drill. See also the
> [December drills](#backup-alerts-and-recovery-drills). Those September checks
> did not verify managed recovery or retention settings; the
> [31 December readback](restore-readiness-2026-12-31.md) supersedes that evidence gap
> and records the approved correction of the missing file-copy lock.

**R2 (stored files and backups):**

> **Verified, 24 Nov 2026.** Storage moved from the single bucket `rif` to two
> buckets, each service got its own key, and every rule below was read back
> with `wrangler`. The checks that day: each of the 641 file records had its
> object in `reef`; the app's key could read, write and delete there; the
> worker's key could read and was refused a write; and a manual run of
> `reef-backup` uploaded and size-verified
> `backups/reef-20261124T122345Z.dump` (6,216,313 bytes) in `reef-backups`.

All three buckets are in Cloudflare's EU jurisdiction. Commands need
`--jurisdiction eu`, and the S3 address is
`https://<account-id>.eu.r2.cloudflarestorage.com`.

| Bucket | Holds | Rules |
|---|---|---|
| `reef` | Stored files, under `attachments/` | No lock, so forgetting a file deletes its object. |
| `reef-backups` | Daily dumps, under `backups/`; recovery copies of stored files, under `files/`; markers for copies of forgotten files, under `pending-delete/` | Live EU readback 31 Dec, 16:22 UTC: `backups/` and `files/` locked for 30 days; `backups/` expires after 45. The `files/` lock was added after explicit approval; no file lifecycle expiry. The job deletes a copy 30 days after first marking its file absent. `pending-delete/` has no lock/expiry rule. See [approved correction](restore-readiness-2026-12-31.md#approved-files-lock-correction). |
| `rif` | Closed archive: files and dumps up to 24 Nov 2026 | `attachments/` locked indefinitely; `backups/` locked for 30 days and deleted after 45 days. No service uses it. |

Each service has its own account API token, limited to one bucket:

| Service | Token name in Cloudflare | May |
|---|---|---|
| `reef-app` | `reef-app (files in reef, read and write)` | read, write and delete in `reef` |
| `reef-worker` | `reef-worker (files in reef, read only)` | read in `reef` |
| `reef-backup` | `reef-backup (backups in reef-backups, read and write)` | read, write and delete in `reef-backups` |
| `reef-backup` | `reef-backup-files (files in reef, read only)` | read in `reef`, to copy files into `reef-backups` |

Each service reads four variables: `REEF_S3_ENDPOINT`, `REEF_S3_BUCKET`,
`REEF_S3_ACCESS_KEY` and `REEF_S3_SECRET_KEY`. To replace a key, create a new
token with the same limits, set the two key variables on that one service,
redeploy it, then delete the old token.

**Account allowance (RUG-227).** The default is 5,000,000,000 decimal bytes
per account, stored in `account_storage.limit_bytes`. Only the migration/operator
role can change this value; the application can read only the signed-in owner's
row and cannot change counters or allowances. To make an explicit account
exception, use a parameterized operator query updating `limit_bytes` by
`person_id`; do not edit `used_bytes`, `spaces.storage_bytes`, or
`items.storage_bytes`. These counters are maintained by database triggers.
Lowering a limit never deletes content. It prevents growth until usage fits;
reads, deletion and shrinking edits continue to work. A transfer of shared-space
ownership requires enough capacity in the receiving account (including transfers
made during account deletion).

The migration backfills current content under the same transaction as the
schema changes, without enforcing the ceiling on existing content. It uses
64-bit counters. Rolling it back removes accounting only, preserving content.
The hourly worker purge releases pending upload reservations older than 24 hours;
late completion rechecks capacity. Object-store orphans and internal backups are
not billed as live content. See `docs/memory/files.md` for exact byte accounting.

**Storage variables are plain values.** Set all four on each service as plain
text, never as a reference to another service (`${{reef-app.NAME}}`). Before
you remove any variable from a service:

1. Open each other service's variables in the Railway dashboard and look for
   a reference to it. The `railway` command shows the resolved value, so a
   reference looks like plain text there.
2. Remove the variable.
3. Run each job that could depend on it once. For `reef-backup`: "Run now" on
   its Cron Runs page.

Why: on 24 Nov 2026 the old `RIF_S3_*` variables were removed from `reef-app`.
`reef-backup`'s `REEF_S3_ENDPOINT` was a reference to one of them. A reference
to a removed variable becomes empty text, without an error. The nightly backup
of 25 Nov failed with `Invalid endpoint:` and made no dump. The check run of
24 Nov had been done before the removal, so it did not catch this.

It happened again on 9 Dec 2026, with a different variable. The old `RIF_*`
variables were removed from `reef-app`, and `reef-backup`'s
`REEF_MIGRATION_DATABASE_URL` resolved to empty from that moment, most likely
because it referred to one of them. The nightly backups of 10, 11 and 12 Dec
failed with `No backup credential` and made no dump. Step 3 above was skipped,
and nobody was told, because nothing alerts on a failed run (RUG-107).

Since 12 Dec 2026, `reef-backup`'s `REEF_MIGRATION_DATABASE_URL` is a reference
to `reef-app`'s variable of the same name
(`${{reef-app.REEF_MIGRATION_DATABASE_URL}}`). So the three steps above apply
to that variable on `reef-app` too: removing or renaming it there empties the
backup's credential. To end that dependency, set the value on `reef-backup` as
plain text.

**Why files and backups are apart.** A lock and "forget" cannot share a
prefix. `rif` locked `attachments/` indefinitely, because file bytes are never
in `pg_dump`. Reef does delete objects, so every forgotten file left an object
nobody could reach or remove: 751 objects for 641 records on 24 Nov 2026.
Deleting a lock rule does not release objects already inside their retention
window, so `rif` can never be emptied or deleted. Its dumps age out by
8 Jan 2027; its files stay. In `reef`, files have no lock and the dumps live
in a bucket of their own, where a lock costs nothing.

**Not object versioning — R2 has none.** `GetBucketVersioning` and
`PutBucketVersioning` are both in R2's unimplemented-operations table. An
earlier draft of this runbook said to enable it; there is no such setting
to find. The feature R2 does have is **bucket locks**, which prevent
deletion and overwriting for a fixed period or indefinitely.

**Do not set a rule without a prefix.** Cloudflare's docs are explicit
that such a rule covers every object in the bucket, that lock rules beat
lifecycle rules, and that *a bucket cannot be emptied while lock rules
remain configured*. A bucket-wide indefinite lock would therefore trap every
object forever, and the mistake is effectively irreversible.

Any lifecycle expiry for `backups/` must be **longer** than that prefix's
lock, or the delete simply will not happen. The two rules on `reef-backups`:

```bash
npx wrangler r2 bucket lock add reef-backups lock-backups-30d backups/ --retention-days 30 -J eu
npx wrangler r2 bucket lifecycle add reef-backups expire-backups-45d backups/ --expire-days 45 -J eu
npx wrangler r2 bucket lock list reef-backups -J eu
npx wrangler r2 bucket lifecycle list reef-backups -J eu
```

**Backups — read this part, it has a trap:**

`FORCE ROW LEVEL SECURITY` means even the table owner sees zero content rows
without a principal set — and `pg_dump` connects with no principal. **A backup
run as the app role fails outright** (`query would be affected by row-level
security policy`); it does not silently dump zero rows. Reproduced locally,
not theorized. The backup connection needs a role with `BYPASSRLS`.

**The repository prescribes a split credential.** Since 7 Aug 2026,
`DATABASE_URL` is the constrained app role and the backup code requires
`REEF_BACKUP_DATABASE_URL` or `REEF_MIGRATION_DATABASE_URL`. Successful dumps
show a suitable credential was present during the observed runs, but the
10 September review did not inspect the live variable names or inventory.
Before 7 August the app itself ran as the superuser, so this trap could not
fire — and neither could RLS.

### The privileged-act trail (12 Aug 2026)

Four operations reach past the row policies, inside `SECURITY DEFINER`
functions owned by `reef_authz`: minting an invitation, admitting a member,
removing one, transferring a space, and erasing an account. No row policy can
express those without permitting a great deal more, so what they carry is
**accountability, not prevention** — and `src/reef/audit.py` is the
accountability half.

Each one emits a Logfire record naming the actor, the space, and the effect.
**Identifiers only** — no address, no display name, no engram path, no body. A
trail carrying those would be a second copy of the corpus in a third party's
database, which is the exposure the row-level-security work exists to shrink.

To read it, filter `service_name = reef` and `action` starting `invite.` or
`space.` or `account.`. To answer "what happened to my invitation", the actor
and invitee ids are there; the address is deliberately not, and has to come
from the database.

It is inert without `LOGFIRE_TOKEN`, like the rest of telemetry — an audit
trail that can refuse an account deletion is worse than one that occasionally
misses an entry. That is a real limitation, not a hedge: records are best
effort, and losing telemetry loses the trail for that period.

**What this does not do.** It does not make reef secure from whoever can
deploy it. A build can be shipped that does not call `audit.record` at all.
The property bought is narrower and still worth having: administrative acts
leave a mark outside the database, promptly, on a service the application
cannot rewrite — so erasing them takes a second and different kind of access.

### A third role: `reef_authz` (12 Aug 2026)

There is now a **third** role, and it is not a credential — nothing can log in
as it. `reef_authz` owns the `SECURITY DEFINER` helper functions that every RLS
policy calls (`reef_space_ids()`, `reef_member_space_ids()`), and it holds
`BYPASSRLS` because nothing else can.

The reason is worth keeping, because it is not obvious and it killed two
earlier designs: a policy on `memberships` whose predicate reads `memberships`
is evaluated by running that same policy, forever — the server dies with
*stack depth limit exceeded*. `FORCE ROW LEVEL SECURITY` closes the usual
escape hatch, since it subjects the table **owner** to policies too, so a
definer function owned by the table owner recurses just the same. Only a
`BYPASSRLS` owner breaks the cycle. Verified against a live server both ways
before it was relied on.

**Provisioning is a one-time manual step**, because creating a `BYPASSRLS`
role needs superuser and the boot migration deliberately runs as the
non-superuser admin role.

**On an existing database** (which production is), run the standalone SQL —
it touches nothing but this role:

```bash
railway link          # interactive: pick reef / production / reef-app
railway run --service reef-app -- sh -c \
  'psql "$REEF_MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 \
     -f scripts/provision_authz_role.sql'
```

`railway run` injects the service's own variables, so the credential never
leaves Railway — no copying a DSN anywhere. The script is idempotent,
re-asserts the attributes if the role already exists, and raises if the end
state is wrong.

**Do not** reach for `scripts/provision_app_role.py` here. It does the same
thing plus more, but it also runs `ALTER ROLE reef_app ... PASSWORD`, so
running it with a fresh password rotates the credential `DATABASE_URL` still
holds and the app stops being able to connect. That script is for standing up
a *new* environment.

Either path grants `reef_authz` to the migration role (Postgres requires the
executing role to be a *member* of a role it hands function ownership to) and
grants it `CREATE ON SCHEMA public` (required of the **new** owner whenever a
function's ownership is reassigned — without it every
`ALTER FUNCTION ... OWNER TO` fails with *permission denied for schema
public*).

**The migration refuses to run if the role is missing or lacks `BYPASSRLS`**,
rather than installing policies that would recurse on the first request. If a
deploy fails with that error, run the provisioning script and redeploy.

Granting `CREATE` to `reef_authz` is not the widening it looks like: the role
cannot log in, so the privilege is reachable only through a definer function
this repo wrote and owns.

**Two traps found the first time this was run for real (7 Aug 2026), either
of which alone meant no backup:**

- **`pg_dump` must be at least the server's major version.** Railway's
  Postgres is **18.7** (18.4 until the redeploy of 13 Dec 2026); Debian trixie's default `postgresql-client` is 17.x,
  and `pg_dump` aborts outright against a newer server. The `Dockerfile` now
  installs `postgresql-client-18` from PGDG. **Re-check this pin whenever
  Railway upgrades the server** — the failure is a hard abort, not a
  degraded dump.
- **The credential must not be `DATABASE_URL`.** That is the constrained
  `reef_app` role, and `pg_dump` fails against it. `scripts/backup.py` reads
  `REEF_BACKUP_DATABASE_URL` or `REEF_MIGRATION_DATABASE_URL` and refuses to
  start without one.

**Status: the daily dump runs, and the separate 7 Aug drill passed.**

1. The repository requires `REEF_BACKUP_DATABASE_URL` or
   `REEF_MIGRATION_DATABASE_URL`, distinct from the app's `DATABASE_URL`.
   The observed runs succeeded, but the live variable inventory remains
   unverified.
2. Railway's **managed Postgres backups** are intended as the belt. Their
   current PITR state, volume-backup cadence, retention, and latest success
   remain unverified; check the Postgres service's Backups view.
3. ✅ **The daily job was observed running.** Archived notes identify it as
   `reef-backup` and date setup to 24 Aug 2026. Its first manual run uploaded
   and size-verified
   `backups/reef-20260824T150406Z.dump` (1,055,181 bytes); daily logs through
   10 Sep show the same upload-size check succeeding. This proves execution
   and stored byte count, not restorability.

   The exact live command and schedule were not reverified. To recreate the
   prescribed configuration, do not use a root `railway.json`: `reef-app`
   would pick it up and turn the live server into a cron job. In the dashboard
   choose **New Service → deploy from this repo**, then Settings →
   - Start command: `uv run python scripts/backup.py`
   - Cron schedule: `0 3 * * *`
   - Variables: `REEF_MIGRATION_DATABASE_URL`, `REEF_S3_ENDPOINT`,
     `REEF_S3_BUCKET`, `REEF_S3_ACCESS_KEY`, `REEF_S3_SECRET_KEY`

   It needs no `PORT` — and must not have one, or `reef.server` would boot a
   second instance. The current variable inventory was not verified in the
   10 Sep review.
4. ✅ **The drill — passed 7 Aug 2026.** One real backup taken
   (`backups/rif-20260807T140148Z.dump`, 195,004 bytes), downloaded from R2,
   restored into a scratch `postgres:18` container, counts compared against
   production:

   | | production | restored |
   |---|---|---|
   | pages | 22 | 22 |
   | revisions | 26 | 26 |
   | **memberships** | **2** | **2** |
   | persons / coves | 1 / 2 | 1 / 2 |

   RLS survived the restore: connecting as `rif_app` with no principal
   returned zero pages, and `FORCE` was still set on `pages`, `revisions`,
   `attachments` and `promotions`. If `memberships` is ever 0, the backup is
   decorative — an untested backup is not a backup.

   Note the drill needs a **matching major version** locally too: a v17
   `pg_restore` cannot read an 18-format dump.

---


### Tool failure alert (RUG-207)

On 22 December 2026 `load_index` failed for everyone for about 17 hours and
nobody was told. Now each unexpected failure of a tool sends the event
`reef.tool.failed` to Logfire, with the tool's name and the class of the
error, and nothing else. A refusal, such as a stale version, does not count.

The alert runs every ten minutes, looks back 40 minutes and mails the
“Reef backups · Wouter” channel when one tool failed at least twice. One
stray error stays silent. The threshold is low because few people use Reef:
during the outage a broken tool was called only a few times an hour.

```sql
SELECT attributes->>'tool' AS tool, attributes->>'error_type' AS error_type,
  count(*) AS failures, max(start_timestamp) AS latest
FROM records
WHERE service_name = 'reef' AND message = 'reef.tool.failed'
  AND deployment_environment = 'production'
GROUP BY 1, 2
HAVING count(*) >= 2
```

It counts per tool and error class. It stays silent when nobody calls a tool,
so after a production deploy also call `load_index` and `recall` once.

On an alert:

1. Call the tool yourself. If it fails, everybody is affected.
2. Read `railway logs --service reef-app`: `<tool> failed (<class>)`.
3. `InsufficientPrivilegeError` means that the app's database role lacks a
   right on a table. Check the newest migration's grants: production connects
   as `reef_app`.
4. If it started with a deploy and a fix takes long, redeploy the previous
   version in Railway. First check that its code works with the migrated
   database.

### Owner signup alerts (RUG-251)

**Deployment/configuration status:** the code adds `reef.signup.completed`;
the new alert and delivery drill still need to be configured and verified in
Logfire after merge/deployment. No signup alert is enabled by this PR. Existing
backup and tool-failure alerts are unchanged.

One anonymous event is queued for a successful public admission or an invited
person's first identity binding. It is emitted only after the enclosing
transaction commits, including personal-space and browser-device setup where
applicable. Pending invitations, subsequent sign-ins, membership additions,
refusals, flagged test accounts and rolled-back attempts do not emit it.
Deadlock retries discard the failed attempt's callback. The event carries no
custom fields: only its timestamp and normal service metadata. It is independent
of optional onboarding/call analytics and does not change their switches.

In EU project `wouterdurnez/reef`, create only this new alert:

- Name: **Reef completed signups · owner**.
- Check every **10 minutes**, look back **10 minutes**.
- Notify **on every check with rows**, not only when rows first match.
- Send to the existing **Reef backups · Wouter** email channel.
- Description: **Completed signups in the last 10 minutes. Grouped count and
  signup times only; no names or emails. Best-effort telemetry, not exactly once.**

```sql
SELECT count(*) AS completed_signups,
  min(start_timestamp) AS first_signup_at,
  max(start_timestamp) AS latest_signup_at
FROM records
WHERE service_name = 'reef' AND message = 'reef.signup.completed'
  AND deployment_environment = 'production'
HAVING count(*) > 0
```

The aggregate counts every matching event, including multiple signups in the
same check. Every-check mode keeps notifying while more people join; a
first-match incident alert would hide later arrivals until it cleared. Expect
grouped emails, not one email per person. With timely ingestion and normal
scheduling, a signup appears at the next check without deliberately overlapping
windows. This is **best effort, not exactly once or durable delivery**:
late ingestion, gaps between actual check windows, telemetry loss, a process
crash between commit and export, or an alert/channel outage can lose a
notification. Scheduler jitter or provider retries can still duplicate one.
The ten-minute lookback avoids intentionally repeating an ordinary signup in
four emails; it does not provide delayed-event catch-up. Export failure never
rolls back a successful signup. If
the test-account exclusion check fails, signup continues but notification is
skipped; `reef.signup.notification_skipped` records that without identity or
exception content. Accounts must be flagged as tests before first sign-in;
later reclassification cannot retract an already exported event.

**Isolated delivery verification, still pending:** first read back all existing
alert settings. Create a temporary, clearly labelled **TEST — Reef signup
notification drill** alert using the same cadence, window and existing owner
channel, with this isolated query:

```sql
SELECT count(*) AS test_events,
  min(start_timestamp) AS first_test_at,
  max(start_timestamp) AS latest_test_at
FROM records
WHERE service_name = 'reef' AND message = 'reef.signup.alert_drill'
  AND deployment_environment = 'signup-alert-drill'
HAVING count(*) > 0
```

Emit two fixed `reef.signup.alert_drill` records a few seconds apart using the
existing project telemetry configuration, overridden to the
`signup-alert-drill` environment; never manufacture a production account or
`reef.signup.completed` record. After the first scheduled check, verify the
run has `test_events = 2`, a delivery to **Reef backups · Wouter**, and inbox
receipt. Read back the every-check notification mode, which keeps future
nonempty checks notifying instead of suppressing them as one continuing
incident. Disable only this temporary test alert after the first observed
delivery, read it back, and confirm the
production and pre-existing alerts are unchanged. Record the new alert URL,
query, mode, cadence, channel, readback and evidence in RUG-251. Until then,
report configuration and delivery as pending, not completed.

### Backup alerts and recovery drills

**Logfire alerts (RUG-107).** In the EU project `wouterdurnez/reef`, set up a
private email channel for Wouter. Set `LOGFIRE_TOKEN` on Railway's `reef-backup`
to a reference to the app's project write token. Missing credentials warn
without blocking a backup. The cron sends only a fixed event name and standard
service metadata. A verified upload means its stored size matched the dump.

Both production alerts use the “Reef backups · Wouter” channel and notify
on the first match. Logfire's plan requires at least ten minutes between
checks and limits lookback to four times the cadence. The failure alert
runs every ten minutes with a 15-minute lookback.

```sql
SELECT start_timestamp, deployment_environment FROM records
WHERE service_name = 'reef' AND message = 'reef.backup.failed'
  AND deployment_environment = 'production'
```

The missing-backup alert runs every two hours with a six-hour lookback.
It can fire from 04:00 until just before 09:00 UTC, so every eligible check
covers the entire window since the 03:00 run. Expect the first check between
04:00 and 06:00 UTC. Missing telemetry also fires this alert. A clear state
outside that window does not prove that the backup recovered.

```sql
SELECT count(*) AS verified FROM records
WHERE service_name = 'reef' AND message = 'reef.backup.verified'
  AND deployment_environment = 'production'
  AND start_timestamp >= date_trunc('day', now()) + interval '3 hours'
HAVING count(*) = 0 AND now() >= date_trunc('day', now()) + interval '4 hours'
  AND now() < date_trunc('day', now()) + interval '9 hours'
```

Use a separate `backup-drill` environment for an intentionally unreachable
local database and a missed-success test. Verify both notifications and record
receipt in RUG-107. Never disable a real scheduled backup for testing.
A failure alert clearing only means the event aged out. Verify a fresh dump.

On an alert, inspect Railway's latest `reef-backup` run and its redacted logs.
Verify the 03:00 UTC schedule, nonempty admin DSN and all four S3 settings.
Check the pg_dump version and bucket permissions. With the backup service's
R2 environment, run `uv run python scripts/restore_drill.py --check-date YYYY-MM-DD`
to check for a plausible object in that day's 03:00–04:00 UTC window. A late
manual dump cannot satisfy that audit. If a verified object exists, also check
Logfire ingestion and alert configuration. Fix the cause, run the backup once, verify the stored
size and verified event, and record the uncovered interval.

**Restore (RUG-185).** Monthly, after access or storage changes and before
opening signup, run `uv run python scripts/restore_drill.py` with only the four
backup S3 settings and Docker. Use a trusted operator machine with room for
the archive and a 2 GiB tmpfs. The script downloads the newest plausible
dump into memory, restores into network-isolated pgvector 18, preserves
owners and grants, compares four table counts against COPY records and tests
the actual restricted role. It requires two populated, unrelated spaces.
Check that no `reef-drill-*` container remains after a host interruption.
Run the file drill in `tests/test_file_recovery.py` against a test DB too.

**22 Dec 2026 drill.** The 03:03:39 UTC dump (30,671,971 bytes) restored
and passed all checks in 5.8 seconds including download and cleanup. The
archive and restored tables both had 5 people, 12 memberships, 79 engrams
and 543 attachments. Anonymous reads returned nothing. Members could read
their own data and could not read unrelated personal memberships, engrams
or files. This measures a scratch restore, excluding cutover. The interval
since the previous dump at 03:00:08 UTC on 21 Dec was 24h 03m 31s. Changes
after the last snapshot are at risk until the next successful dump, longer
across missed nights. The bucket audit detected the missing 10 Dec run and
passed for 22 Dec. A forced pg_dump failure reached the initial local HTTP receiver before the switch to Logfire.
Logfire recorded one notification for each isolated drill. RUG-107 subsequently
records Wouter confirming inbox receipt on **22 Dec**; its **23 Dec** completion
confirms scheduled production `reef.backup.verified` telemetry at 03:03:24 UTC.
This closes the historical delivery-evidence gap; no new notification was sent
in the 31 Dec read-only checks.

**24 Dec 2026 drill.** The first nightly dump after the login was renamed to
`reef_app` (RUG-209), from 03:01:20 UTC (30,979,952 bytes), restored and passed
all checks in 5.8 seconds. Counts were again 5 people, 12 memberships, 79
engrams and 543 attachments.

**31 Dec 2026 pre-opening drill.** The 03:00:58.727 UTC dump (31,422,763 bytes)
restored through the canonical network-isolated pgvector 18/tmpfs drill in
**5.5 seconds**, including download and cleanup, excluding operational cutover.
Archive and restored counts matched: **5 people, 12 memberships, 78 engrams,
558 attachments**. All three numeric isolation assertions passed; cleanup
found zero scratch containers. At 15:18:53 UTC the backup was **12h 17m 55s**
old; the previous interval was **23h 57m 47s** and today's scheduled window
contained one plausible dump. One external **12,941-byte** file copy recovered
into local memory in **0.361 seconds**, with size/key-hash/full-hash checks
and idempotent retry; three synthetic local recovery tests also passed.
No production objects or roles changed. This does not prove original-copy
equality, recovery of all 558 files, or a live-row repair. See
[methods, limits and remaining gates](restore-readiness-2026-12-31.md).
Continue monthly, after-change and pre-opening drills; signup stays closed.

**File recovery (RUG-203).** Original bytes are outside the dump. After each
nightly dump, `scripts/backup.py` copies every ready file that has no copy yet
from `reef` to `files/` in `reef-backups`. It checks size and the key's
SHA-256 prefix before the write and the stored size after it, and never
overwrites. The app holds no credential for `reef-backups`, so a bug in its
delete code or a misused `reef-app` token cannot remove a copy. A new upload
has no copy until the next 03:00 UTC run.

A copy whose file is gone gets a marker under `pending-delete/` on the first
run that sees it. The job deletes the copy once the marker is 30 days old.
Counting the nightly cadence, a forgotten file's copy is gone within 32 days;
the privacy page promises 45, the same as the dumps. A marker is removed when
its file's row is back, for example after restoring a dump. So a wrong delete
by the app leaves 30 days to restore the row and then the file.

A failed copy or expiry prints the file's ID and makes the run report
`reef.backup.failed`. `reef.backup.verified` now means: dump verified and file
copies complete. Until `REEF_FILES_S3_BUCKET` is set, the job warns, skips the
copies and still reports verified.

Everything is still in one Cloudflare account. Loss of the account needs a
copy at a second provider, which does not exist.

**External copies in use since 23 Dec 2026; lock verified 31 Dec.** The
15:23 UTC EU readback found no `files/` lock, correcting the earlier claim
that it was already active. After explicit user approval, `lock-files-30d`
was added for exactly `files/`, with 30-day age retention. Readback at
**16:22:02 UTC** confirmed it enabled, the existing `backups/` lock preserved
and lifecycle unchanged. The missing-lock blocker is cleared; signup stays
closed. See the [observed rules, executed command and limits](restore-readiness-2026-12-31.md#approved-files-lock-correction).
Do not add lifecycle expiry for live file copies or lock `pending-delete/`.
`reef-backup` reads `reef` with its own read-only key, in
`REEF_FILES_S3_BUCKET`, `REEF_FILES_S3_ACCESS_KEY` and `REEF_FILES_S3_SECRET_KEY`.

The bucket sweep in RUG-116 must skip `files/` and `pending-delete/` in
`reef-backups`.

**Restoring one file.** Confirm a current ready row. In an operator process
with the app's file settings, a migration DSN, and `REEF_BACKUP_S3_BUCKET`,
`REEF_BACKUP_S3_ACCESS_KEY` and `REEF_BACKUP_S3_SECRET_KEY` for a key that can
read `reef-backups`, run
`uv run python scripts/recover_file.py --restore ATTACHMENT_UUID`. The command
locks the live row, checks size and the key's SHA-256 prefix, creates only a
missing object and verifies readback. It does not overwrite damaged objects.
Investigate these separately. Never repair from stale restored rows. To bring
back a wrongly deleted file, first restore its row from a dump, then run the
command. Do not give the running server or worker these permissions.

**28 Dec 2026 drill.** All 543 ready files had a copy of the right size, and
none lacked its original. One of them (a PDF of 1.5 MB) was restored from its
copy in `reef-backups` with `reef.recovery.repair`, into an empty local bucket,
in 0.4 seconds. Its bytes were the same as the original's, and a second run
changed nothing. Production was only read: no original was deleted for the
drill, so writing a restored file into `reef` itself is not proven there. The
key's rights and the no-overwrite write are the same as for an upload and for
the nightly copy. `reef` held no old copies under `recovery/`.

`tests/test_file_recovery.py` covers the whole cycle, including that a forgotten
file's copy goes after the grace period.

### pgvector (17 Nov 2026)

reef stores embeddings in the same Postgres as the engrams they describe, so
they sit inside the same row security boundary. That needs the `vector`
extension.

**Provisioning is a one-time manual step**, for the same reason as
`reef_authz` above: the extension is not marked "trusted", so creating it
needs superuser, and neither the app role nor the migration role is one.
Migrations assume the extension exists and never try to create it.

**Local and CI clusters** get it from `docker/initdb`, on the
`pgvector/pgvector:pg18` image. A cluster created before 17 Nov 2026 runs
plain `postgres:17` and cannot be upgraded in place:

```bash
just db-recreate     # deletes local development data
just migrate
```

**Production**, as a superuser, before deploying the first migration that
adds a vector column:

```bash
psql "$SUPERUSER_DATABASE_URL" -v ON_ERROR_STOP=1 \
  -f scripts/provision_pgvector.sql
```

The script first prints what the server offers. An empty result there means
the running Postgres image ships no pgvector, and the `CREATE EXTENSION`
after it fails without changing anything. Railway's
`ghcr.io/railwayapp-templates/postgres-ssl:18` image ships pgvector 0.8.7 as
of 17 Nov 2026, checked by inspecting the image. Whether the *running*
container was started from a build that has it is not yet confirmed: it may
predate that build, in which case redeploying the Postgres service picks it
up. The database has no public address, so this has to be run from inside
Railway's network.

---

### No temporary tables for the app role (RUG-95)

**Not yet done in production.** This is an operator step, not a migration.

Postgres lets every role make temporary tables in a new database, through a
grant to `PUBLIC`. Reef makes none: not its code, its migrations, Piccolo,
asyncpg or `pg_dump`. A temporary table is also the one object the app role
can create at all, and a session's own temporary table is found before the
real table of the same name. So the right goes.

**Who can do it.** Only the role that owns the database, or a superuser.
For any other role Postgres prints a warning and changes nothing.

In production the database is owned by `postgres`. The app connects as
`reef_app`, which does not own it and holds the right only through `PUBLIC`
(read from the catalogue on 13 Dec 2026). So the operator runs the script
with the `postgres` superuser credential, as for pgvector above. Neither
the app's credential nor a deploy can do it.

**1. Check first**, with the credential you are about to use:

```sql
SELECT current_user,
       pg_get_userbyid(d.datdba) AS database_owner,
       pg_has_role(current_user, d.datdba, 'USAGE') AS acts_as_owner,
       (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS superuser
FROM pg_database d WHERE d.datname = current_database();
```

Go on only when `acts_as_owner` or `superuser` is true. If both are false,
stop: this is the wrong credential.

**2. Run the script:**

```bash
psql "$SUPERUSER_DATABASE_URL" -v ON_ERROR_STOP=1 \
  -f scripts/provision_temp_right.sql
```

The script revokes the right from `PUBLIC` in the database it is connected
to, and grants it back to nobody. It then checks its own work and fails if
`PUBLIC` or an app role still holds the right. It reads and writes no table
and is safe to run again.

**3. Verify afterwards**, with any credential. Do not skip this:

```sql
SELECT r.rolname,
       has_database_privilege(r.rolname, current_database(), 'TEMPORARY') AS may_make_temporary_tables
FROM pg_roles r
WHERE r.rolname IN ('reef_app', 'reef_authz')
ORDER BY 1;
```

Every row must say `f`. The owner of the database and superusers keep the
right without a grant; that is expected.

**Undo:** `GRANT TEMPORARY ON DATABASE <name> TO PUBLIC;` as the same role.

**After a restore.** A privilege on a database is not in a `pg_dump` of it.
Run the script again on a database that was restored or created anew.

The helper functions keep `pg_temp` last in their search path all the same.
A role that still holds the right, such as the owner, can have a temporary
table, and without that entry Postgres would look there first.

The test suite runs this same file on the test database at the start of
every session (`tests/conftest.py`), and `tests/test_temp_right.py` checks
the result.

---

### The worker (17 Nov 2026)

reef does background work in a second process, the worker. It takes jobs
from the `jobs` table and does them one at a time. Today the only job
brings the stored index fields of older engrams up to date.

**What it may do.** The worker connects with the same app-role credential
as the server and holds no other. It cannot read anything on its own. For
each job it becomes the job's person, exactly as a request does, and row
security decides what it may touch. It finds the next job through one
database function, `reef_claim_job`, which returns ids and nothing else.

**Locally:**

```bash
just worker
```

**Production:** the Railway service `reef-worker`, running since 18 Nov
2026. It is built from the same repository and branch as `reef-app` and
redeploys on every merge. If it is ever stopped, jobs queue up and wait.
Nothing breaks: the index derives the fields it needs on every load. To
rebuild the service, these are its settings:

- **Start command:** `tini -- uv run --frozen --no-dev python -m reef.worker`.
  This replaces the image's own command on purpose. The worker must not
  run migrations; the server does that at boot. `tini` is the init process
  (RUG-86): as the first process it collects ended processes that have lost
  their parent, which `uv` never does. The image's own command names it
  too, but a start command set in Railway replaces that command, and
  according to Railway's documentation an image's `ENTRYPOINT` as well. So
  every start command that should have an init must name `tini` itself.
  Check with `railway ssh -s reef-worker -- cat /proc/1/comm`: it prints
  `tini`. The command without `tini --` still works; it only leaves `uv`
  as the first process.
- **Variables:** `DATABASE_URL` for the app role and `LOGFIRE_TOKEN`. Both
  are references to `reef-app`'s values (`${{reef-app.DATABASE_URL}}`), so a
  rotation there reaches the worker too. **Not** the
  migration or backup credentials, the session secret or the signing key.
  Once file reading is on (see "Reading files (RUG-37)"), it also needs the
  four storage variables, with a **read-only** token. Never the app's keys.
- **No public domain and no volume.** It listens on nothing.
- **Run one replica.** Two workers never take the same job, but replicas
  on one machine share the reading child's process count. See "The process
  cap" under "Reading files (RUG-37)".

**What it reports.** With `LOGFIRE_TOKEN` set, each job is one span in
Logfire named `job <kind>`, with the job's id, the attempt number, the
outcome (`done`, `retry`, `failed`, `dropped` or `crashed`) and the class of
any error. The worker's own log lines arrive there too, each with the file
and line in reef's code that wrote it. No person, no error message and no
traceback is sent.

**Account memory settings.** Each person can open **Memory** from the account
menu at `/app/memory`. Choices apply to their searches across Reef clients,
including shared spaces. They do not change another person's searches.
`GET /api/me/memory` reads the choices and service availability;
`PATCH /api/me/memory` saves only supplied boolean fields. A null value clears
that choice and follows the deployment default again.

Priming and spreading remain off by default. `REEF_SEARCH_PRIMING` and
`REEF_SEARCH_SPREADING` now set defaults, not global kill switches: an account
can explicitly opt in or out. The two mechanisms are experimental; the eval
world does not yet establish their broader benefit. Priming needs a logged
assistant session and never primes `brief`.

Search by meaning still needs the embedding service. Reranking still needs
its service, global enable switch and minimum engram count. Searching inside
files still needs `REEF_FILE_TEXT`. Turning these account choices off skips
their search stages; it does not stop background indexing or delete stored
text, vectors or logs. Exact searches and explicit caller restrictions still
apply. Preferences add one small, self-only database read per search, with
no cross-request cache or changes to process settings.

Before a process-flag measurement, use **Use Reef defaults** on the evaluation
account. `scripts/measure_recall.py` refuses accounts with saved overrides,
so its baseline and variants cannot silently use different account choices.

**Embeddings (18 Nov 2026).** The worker embeds each engram's pieces for
search by meaning. **On in production since 19 November 2026:**
`REEF_EMBEDDING_URL=http://reef-embed.railway.internal:11434` on both
`reef-app` and `reef-worker`. The service is described under "Model
services" below. Where the address is not set, nothing is queued and the
tables `engram_embeddings` and `embedding_spend` stay empty.

- **The address must be ours.** Engram text is sent there. Point it only at
  a service this deployment runs itself, on Railway's private network.
  Never at a hosted embedding API: the privacy page says reef sends engrams
  nowhere on its own.
- **The protocol** is `POST /v1/embeddings`, as Ollama,
  text-embeddings-inference, llama.cpp and vLLM answer it.
- **The model** is `REEF_EMBEDDING_MODEL`, by default
  `embeddinggemma:300m`. Set the same value on `reef-app` and
  `reef-worker`: if they differ, the app keeps asking for a backfill that
  the worker considers done. Every vector stores its model. Change the
  model and each engram is embedded again by the next backfill; an engram's old
  vectors are deleted when its new ones are stored.
- **What limits the cost.** Unchanged text is never sent again. One job
  waits per engram and person. A save is embedded after
  `REEF_EMBEDDING_DELAY_SECONDS` (120). At most `REEF_EMBEDDING_DAILY_CAP`
  (2000) pieces are sent per person per day, and pieces the service failed
  on count too. In a shared space each member has their own cap, so a space's
  ceiling is the cap times its writing members.
- **When the service fails** on an engram, that engram is tried again after 30
  minutes, and each try counts against the cap. One engram may take at most
  five minutes. The worker logs the class of the error, never the text.
- **Old engrams** are embedded after an assistant of somebody who may write
  to their space next loads the index.
- **Search uses the vectors** as soon as the address is set on `reef-app`.
  Each search sends its query to the service, waits at most
  `REEF_EMBEDDING_SECONDS` (2),
  and merges the engrams closest in meaning with the engrams found by words.
  A query with a quoted phrase or a `-word` is not sent: it stays exact.
- **When the service is slow or down**, search answers with keywords
  alone. After three failures in a row it leaves the service alone for a
  minute, then lets one search try again. `reef-app` logs
  `search answers by keywords alone` with the class of the error, never
  the query. Search itself never fails because of the service.
- **Keyword hits keep their place.** A file, an engram that is not embedded
  yet, and an engram that holds every word of the query are not pushed down
  for being absent from the ranking by meaning.
- **A vector is as private as its engram.** Do not copy `engram_embeddings`
  anywhere an engram may not go: text can be recovered from vectors.
- **Switching it off** stops new embedding, and search goes back to
  keywords alone. The vectors already stored
  stay, also of text since edited out of an engram. To remove them:
  `TRUNCATE engram_embeddings;` as a superuser. Engrams are embedded again as
  they are saved or backfilled once the address is set again.

**Model services (19 Nov 2026).** The models run as their own Railway
services, on the private network only. Neither has a public address. Their
images are built from `deploy/` in this repository, and they are deployed
by hand, not from git, so merging app changes never rebuilds them:

```bash
railway up deploy/embed --path-as-root --service reef-embed --environment production
railway up deploy/rerank --path-as-root --service reef-rerank --environment production
```

| Service | Model | Image | Memory |
|---|---|---|---|
| `reef-embed` | EmbeddingGemma 300m, built into the image | Ollama 0.40.14 | about 0.8 GB |
| `reef-rerank` | BAAI bge-reranker-v2-m3, official weights at a pinned revision, converted to 8-bit during the build | llama.cpp `b12464` | about 0.6 GB |

- **Threads are fixed.** Railway's hosts have 96 cores. Left alone,
  llama.cpp, inside Ollama too, starts 48 threads on a 24-core allowance,
  and they stall each other: an 11-token request took over a minute.
  `reef-embed` sets `num_thread` 8 on the model, `reef-rerank` sets
  `LLAMA_ARG_THREADS` 16, the fastest of 8, 16 and 24.
- **The first request after a deploy loads the model**, about a second
  for `reef-embed`. Searches meanwhile answer by keywords.
- **Measured from `reef-app`:** a query vector takes 23 ms.
- **`reef-rerank` sleeps** until a search needs it: sleeping is on, and
  only memories of at least `REEF_RERANK_MIN_ENGRAMS` engrams are reranked.
  See "Reranking".
- **Checking one by hand** from inside `reef-app`, with a made-up sentence,
  never with engram text:
  `railway ssh -s reef-app -- python3 -c "..."` posting to
  `http://reef-embed.railway.internal:11434/v1/embeddings`.

**Reranking (19 Nov 2026).** A reranker reads the first results of each
search next to the query and puts them in a better order. It is **on by
default** and runs as soon as `REEF_RERANK_URL` is set on `reef-app`. The
worker does not use it.

- **The address must be ours**, as for embeddings. Each search sends the
  query, passages of engrams the person can already read, and the names and
  descriptions of their stored files.
- **The protocol** is `POST /v1/rerank` with a model, a query and a list
  of documents, as llama.cpp (`--reranking`), vLLM and Infinity answer it.
  The plain-list answer of text-embeddings-inference is read too.
- **The model** is `REEF_RERANK_MODEL`, by default
  `BAAI/bge-reranker-v2-m3`. It is sent with each request; most servers
  serve one model and ignore it.
- **How much it reads:** the first `REEF_RERANK_CANDIDATES` (15) results,
  and of each engram its `REEF_RERANK_PASSAGES` (2) pieces closest to the
  query. Without vectors it reads the start of each engram.
- **The time limit** is `REEF_RERANK_SECONDS` (3). Past it, the search
  keeps the order it had. After three failures in a row searches leave
  the service alone for a minute, then one search tries again. A query
  the service refuses does not count. `reef-app` logs
  `search keeps its order` with the class of the error and any HTTP
  status, never text. A status of 400, 413 or 422 is the service refusing
  one query and does not count as a failure; any other does, a redirect,
  401, 404 or 429 included.
- **In production since 19 November 2026,** set on `reef-app`:
  `REEF_RERANK_URL=http://reef-rerank.railway.internal:8080`,
  `REEF_RERANK_PASSAGES=1`, `REEF_RERANK_PASSAGE_CHARS=1000` and
  `REEF_RERANK_SECONDS=5`. Without a graphics chip the default of 2
  passages of 2,000 characters is too slow: 32 seconds on Railway with 8
  threads, 7 seconds on a laptop's 8 cores. One passage of 1,000
  characters takes 2 to 3 seconds on Railway with 16 threads and found
  51.5% of benchmark questions, against 46.8% for hybrid alone.
- **Only large memories are reranked.** A search is reranked only when
  the memory searched holds at least `REEF_RERANK_MIN_ENGRAMS` (1,000)
  engrams: in the one space searched, or in all the caller can see. A small
  memory is found well without it and skips its wait. The value is a
  judgement: hybrid found 95% of real questions over 37 engrams and 47% of
  benchmark questions over 18,000, with nothing measured in between.
- **`reef-rerank` sleeps while nobody needs it.** With sleeping on, Railway
  stops it after about ten minutes without traffic, and a request over the
  private network wakes it. Measured on 19 November 2026: it was asleep ten
  minutes after a deploy, and a request woke it. For about 13 seconds it
  refused connections, then answered "loading"; the first answer came after
  16 seconds, the next took 2.8. Those first searches fail fast and answer
  in the hybrid order.
- **Sleeping belongs to each deploy, not only to the service.**
  `railway service redeploy` copies the configuration of the deploy it
  repeats, so a setting changed since, such as sleeping, does not reach the
  service. After changing a service setting, deploy afresh with `railway up`.
  To check, read the deploy's `meta.serviceManifest.deploy.sleepApplication`
  with `railway api`. So the threshold is the automatic
  switch: nothing calls the service, and it costs next to nothing, until a
  memory crosses it.
- **The off switch** is `REEF_RERANK_ENABLED=0`. It stops reranking at once
  without removing the address.
- **No model call holds a database connection.** A search embeds its
  query, reads in one short transaction, asks the reranker, then reads the
  results in a second short transaction.

**Priming and spreading (28 Nov 2026).** Both switches are off by default.
Since PR #211 they are only defaults: each person can turn them on in
Memory settings. Measure before switching either on; the method
and empty results table are in `scripts/eval/README.md`.

- `REEF_SEARCH_PRIMING=0`: earlier results in the same MCP session can lift
  a match. Live priming needs `REEF_SEARCH_LOG=1`; without a session or with
  logging off it does nothing. It reads the person's last hour of searches.
- `REEF_SEARCH_SPREADING=0`: readable links from good matches can lift
  another match, over two rounds. With priming on, earlier results can be
  sources too. Replaced engrams pass and receive no linked weight.
- `REEF_SEARCH_PRIMING_LIFT=0.3` and `REEF_SEARCH_SPREADING_LIFT=0.3`:
  the starting bounds, each at least zero. Measure 0.3, 0.5 and 1.0 before
  choosing either one.
- `REEF_SEARCH_ACTIVATION=0` (14 Dec 2026, RUG-155): the reader's own recent
  and frequent use of an engram can lift it in `recall` and `search`, never
  in `brief`. A server switch for everyone, with no choice per account.
  `REEF_SEARCH_ACTIVATION_LIFT=0.3` is its bound. Not measured.

Before priming is switched on, add a sentence to the privacy page saying
that a session's earlier search results help rank later searches, and that
this effect ends with the session. Search-log retention stays the same;
priming stores nothing and does not count as use. Switching on is a separate
decision under RUG-38. With both switches off, search keeps its old statements
and cuts. A question with a phrase or an exclusion never gets a lift.

**The search log (18 Nov 2026).** reef can log each search: the query
text, the engrams returned and the time. It is **off** until `REEF_SEARCH_LOG=1`
is set on `reef-app`. Do not set it before people have been told: the
privacy page promises that.

- **Private to the person.** Row security hides every other person's rows,
  as for the usage log. Do not read `search_log` as a superuser. A query is
  what somebody asked their own memory.
- **Ninety days.** About once an hour the worker calls
  `reef_purge_search_log()`, which deletes older rows for everybody. It
  takes no argument and returns a count. The worker logs that count and
  nothing else.
- **To switch it off again,** unset the variable. Rows already stored age
  out. To remove them at once: `TRUNCATE search_log;` as a superuser.
- **To count misses across everybody,** use `just search-totals [days]`
  (30 by default), through the app's own role. See **Search totals, never
  rows** beside the call log's totals below. Do not read either private log
  as a superuser.

**Stopping it** is safe at any moment. On a deploy it finishes the job in
hand and exits. If it is killed mid-job, that job's work rolls back and
the job is taken again after five minutes.

**Looking at the queue.** A person can see only their own jobs, so the app
cannot list the queue, and neither can the app role. An operator reads it
as a superuser:

```sql
SELECT kind, status, attempts, error, count(*)
FROM jobs GROUP BY 1, 2, 3, 4 ORDER BY 1, 2;
```

`error` holds the name of an exception class, never its message, because a
message can quote the content a job was working on. A job is tried five
times, waiting longer each time, and then marked `failed`. To try failed
jobs again after fixing the cause:

```sql
UPDATE jobs SET status = 'queued', attempts = 0, error = NULL,
       run_after = LOCALTIMESTAMP, finished_at = NULL
WHERE status = 'failed' AND kind = 'backfill_index_fields';
```

## Phase 5 — Content: the import

> **Done, 6 Aug 2026.** The store holds 16 personal engrams and 5 in the shared
> space (now slugged `household`; called `school` at the time).
 The final disposition differs from the sketch in step 2 below: the
> shared layer came out as `house.md`, `future-home.md` and `travel.md`
> rather than the `money.md` / `family-film.md` split proposed here, and
> `health.md` and `finances.md` both stayed personal.
>
> **Step 4's cross-check has not happened** — verifying from her phone that
> the shared space's engrams are visible and personal ones are not needs an
> invited second person first.
> That check is the moment the privacy design faces reality, and it is still
> outstanding.

**Why the ceremony:** this is the one step that moves your actual life into
the system, and the disposition (what's shared vs private) is a set of
judgment calls only you can make. The importer takes explicit filename lists —
nothing moves by inference.

1. **Finalize the disposition** in `mark/meta/architecture.md` (branch
   `forest-leech`). Two calls are still open, flagged since the first draft:
   - `health.md` — private by default, but this is the engram where the default
     deserves an actual decision (a shared summary is possible without moving
     the investigation notes).
   - `finances.md` — the proposed split sends joint account/2034 plan/family
     loan to the shared space and keeps pension+insurance private (it
     references the
     cardiac story).
2. **Prepare the split files** by hand in a scratch directory: `money.md`,
   `family-film.md`, trimmed `finances.md`/`film-taste.md`. Check
   `scripts/import_mark.py`'s `HOUSEHOLD`/`PERSONAL` lists match your final
   disposition — and confirm the files it doesn't list are intentionally
   excluded.
3. **Import against production:**

   ```bash
   railway run uv run python scripts/import_mark.py <scratch-dir> wouter@rugvin.be
   ```

4. **Verify from both sides:** your phone — `load_index` and `open` show
   everything; her phone — the shared space's engrams visible, none of yours.
   This is the
   moment the privacy design faces reality; look at it directly.

---

## Phase 6 — Protocol and personas

> **Step 1 is obsolete.** It wrote the operating protocol as an engram. The
> protocol now ships with the product (`src/reef/protocol.md`) and cannot be
> edited as content. **Step 2 is not done:**
> `meta/persona.md` is still the 157-byte placeholder from the first end-to-end
> test, while every other engram got real content. It is the engram that steers the
> assistant's voice, and `mark.md` in the personal space already holds much of
> what belongs in it. Step 3 waits on Phase 2.

The protocol ships with the product. Only the persona is content:

1. **The operating protocol is not content.** `load_index` returns the copy in
   `src/reef/protocol.md` to every person. Change it by changing the code.
   `instruct` cannot write it: `instruct` replaces only the persona.
2. Write your own `meta/persona.md` in your **personal** space (Mark's
   tone lives in `mark/wiki/mark.md` today — port it).
3. **Hers is not yours to write.** Her first conversation, via the onboarding
   behavior, fills in the `meta/persona.md` waiting in her own personal space.
   She names her own assistant.

---

## Phase 7 — Measure the context ceiling

> **Replaced, 25 Nov 2026.** The steps that stood here measured
> `load_all_context`, a tool that no longer exists (RUG-40 retired it). The
> question they asked is answered in
> `docs/research/2026-11-20-fast-index-spike.md` (RUG-47).

**What is known**

- Claude Code replaces a tool's answer of more than about 50,000 characters
  with a short preview.
- `load_index` is the call that grows with a memory. On 25 Nov 2026 the
  owner's whole answer was 19,600 characters: 13,300 for the protocol and the
  persona, and 5,500 for 37 engram lines. The largest memory had 37 engrams;
  the cut comes near 240.
- The protocol comes first in the answer, so a client that cuts keeps it.

**What is still open**

- The Claude app on a phone has not been measured. A phone may cut earlier
  than Claude Code.
- Nothing stops the index from growing past the cut. RUG-81 gives it a fixed
  size, and has the phone measurement as a condition for done. It is planned
  right before dreaming, which is what makes an index grow fast.

`scripts/measure_context.py` pads a real memory to a given size. It is kept
for that measurement. It changes real data: run it only after a backup, and
clean up with size `0`.

---

## Web frontend

A browser UI ships in the same Docker image, served at `/app` by the same
service. Members can browse and edit engrams; owners can create and manage
spaces. Built with React and Bun, compiled to `frontend/dist` during the
image build. The frontend redirects unauthenticated requests to
`/api/auth/login`, which requires two environment variables and a redirect
URI configuration.

**Setup** (done 2026-08-09; kept for rebuild-from-scratch):

The WorkOS account layout, established the hard way: everything lives in the
WorkOS **Production** environment of the "Reef" project — the AuthKit domain
`thankful-origami-62.authkit.app`, the user records, and the Claude
connector's DCR-registered clients. The **Staging** environment is empty and
unused (0 users; its similarly-named client ids are a trap). Sign-in method
in Production is Google OAuth; Email+Password is disabled.

Google sign-in uses our own Google OAuth client, not WorkOS's demo
credentials. It lives in the Google Cloud project `reef-auth` (organization
rugvin.be; it replaced `rif-auth` on 9 Dec 2026, because a project ID cannot
be renamed): Google Auth Platform → app name `reef`, user type External, web
client `workos-authkit-reef`
(`1031211140102-4hr2i8qkter8hk9a0rm8do80g8o3l50j.apps.googleusercontent.com`).
Its redirect URIs are the two WorkOS shows under Authentication → Providers →
Google: `…/google/0lpMl3nrO2oiuQzrVISq5isa0/callback` (Production) and
`…/google/fEN4plmAg7rOsABv0eQW6vXFE/callback` (Staging). Only Production uses
the client; Staging runs on WorkOS's demo credentials. The publishing
status must be **In production**: in **Testing**, Google refuses everyone who
is not a listed test user.

The AuthKit domain's `/oauth2/*` endpoints are WorkOS **Connect** (the OAuth
server MCP clients register against via DCR). Its `/oauth2/authorize` only
resolves **Connect applications** — the environment/default application's
client id is not one, and using it 302s to
`oauth2/error?error=application_not_found`. So the browser login needs its
own static Connect app:

1. **Connect application.** WorkOS → Production → Connect → Applications →
   Create application → OAuth application, "Managed by you" (no consent
   screen), **Use PKCE** checked (Reef's web login is a public client — no
   secret). Ours is "Reef Web", `client_01KZK71Z2R7PYWWS9WBNG9BEBD`.
2. **Redirect URI.** On that Connect app → Sign-in callback → add
   `{REEF_BASE_URL}/api/auth/callback`.
3. **Environment variables:**
   - `WORKOS_CLIENT_ID` — the Connect app's client id (see above).
   - `REEF_SESSION_SECRET` — a 64-character hex string, generated with:
     ```bash
     python -c "import secrets; print(secrets.token_hex(32))"
     ```
   Until these are set, `/api/auth/login` returns 503 and the MCP surface
   is unaffected. The MCP path never reads `WORKOS_CLIENT_ID` (only
   `WORKOS_AUTHKIT_DOMAIN` + `REEF_BASE_URL`), so changing it cannot break
   connectors.
4. **Development caveat.** `REEF_DEV_INSECURE=1` lets the server start without
   a strong session secret, so the signed session cookie can be forged. It is
   for local testing only. Never set it in production.

**Sign-out:** clearing Reef's own cookie is not enough — the SPA bounces any
unauthenticated visit into `/api/auth/login`, and a live AuthKit session
silently re-issues a code, signing the user straight back in. So the
callback stores the access token's `sid` claim in the sealed session, and
`POST /api/auth/logout` returns a `logout_url`
(`https://api.workos.com/user_management/sessions/logout?session_id=…&return_to=…/app/signed-out`)
that the frontend navigates to, ending the AuthKit session too, before
landing on `/app/signed-out`. Sessions sealed before this change carry no
sid; those sign out locally and land on `/app/signed-out` directly. If the
WorkOS hop ever refuses the `return_to`, configure the sign-out /
homepage URI on the WorkOS side to allow it.

**Remembered devices (RUG-225).** Settings → Device access opts the current
browser/PWA into a 90-day inactivity limit and 365-day absolute limit. Off
retains 7/30 days. Both are enforced by the stored `browser_sessions` row;
cookie renewal and preference changes never reset the original sign-in.
These longer limits are an explicit convenience choice for trusted personal
devices, paired with server-side revocation, following the [OWASP session
management guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

Every API request checks the person epoch and the browser row before reading
or writing protected data. The account menu's Sign out and a device's Sign out
revoke that browser only. Settings' Sign out everywhere bumps the person epoch,
including for legacy browsers not yet seen. These controls do not revoke MCP
or CLI credentials. An ended session stops on the signed-out screen; the
login endpoint also stops cached clients from silently reusing provider SSO.
The Sign in link explicitly starts a fresh authentication. The current browser also follows the AuthKit logout URL
when a `sid` is available. Remote revocation ends Reef access; it does not
remove the person's identity-provider account or prevent a new sign-in there.

New sign-ins get a random row ID sealed in the HttpOnly, Secure, host-only
cookie. Existing cookies are adopted on use, using a stable identifier derived
from their signed person/epoch/issued-at fields, so a pre-adoption copy meets
the same revoked row. Legacy browsers appear in Settings only after their
next request. Device rows keep only coarse browser/platform labels and
sign-in/activity timestamps, never raw user agents or IP addresses. Revoked
rows are retained to reject old copies; account deletion cascades them.
Clearing browser data or removing its cookies still ends remembered access.

**Rollback:** old application code cannot enforce individual device revocations.
Do not roll the app back past this feature while retaining live cookies. The
schema rollback increments every person's session epoch before dropping the
table, deliberately requiring everyone to sign in again; perform that rollback
before restoring old app code. A normal deploy does not sign people out.

**Custom domain: `reefwith.me`**

The branded domain serves the marketing page at `/`, the app at `/app`,
and MCP at `/mcp` — the same service as the railway.app hostname, which
keeps answering. The zone lives on Cloudflare under the `wouter@rugvin.be`
account; the Railway project lives under the same account, so
`railway login` must be that identity, not `wouter@ringtime.ai`.

Order matters — the base URL drives the OAuth audience, so flip it last.

*Done (2026-08-11):*

1. Railway → `rif-app` → custom domain `reefwith.me`. Railway detects the
   Cloudflare CDN in front and verifies ownership via a TXT record rather
   than an ACME challenge, so **the orange cloud can stay on** — no need
   for the DNS-only step other Railway guides describe.
2. Cloudflare DNS for `reefwith.me`:
   - `CNAME @ → 8dw8uxk0.up.railway.app`, proxied. Cloudflare flattens the
     apex CNAME, so `dig reefwith.me` still answers with Cloudflare A
     records — that is expected, not a misconfiguration.
   - `TXT _railway-verify → railway-verify=<token from Railway>`.
   - `CNAME www → reefwith.me`, proxied, plus a redirect rule
     ("Redirect from WWW to root", wildcard `https://www.*` → `https://${1}`,
     301, preserve query string). Railway does not redirect, it would just
     serve the app on both names, so the redirect belongs at the edge.
   - The two apex `A` records the registrar had parked there
     (`54.149.79.189`, `34.216.117.25`) were deleted. While they were
     live Cloudflare returned **522** after ~40s.
3. SSL/TLS encryption mode → **Full (strict)**. Safe because Railway
   serves a real Let's Encrypt cert for `reefwith.me` at the origin;
   verify before switching with:
   ```bash
   RIP=$(dig +short 8dw8uxk0.up.railway.app | head -1)
   curl -sSIv --resolve "reefwith.me:443:$RIP" https://reefwith.me/
   ```
   "Flexible" would cause a redirect loop; plain "Full" leaves the origin
   hop unvalidated.

4. WorkOS dashboard → Production → Connect → Applications → Reef Web →
   Sign-in callback → added `https://reefwith.me/api/auth/callback`. The
   railway.app callback is still listed and still marked **Default**;
   retiring it later means reassigning Default first, since WorkOS
   requires one.
5. `REEF_BASE_URL=https://reefwith.me`. From here the MCP resource is
   advertised under the new domain and access tokens are audience-bound
   to `{REEF_BASE_URL}/mcp`, so connectors added against the old URL must
   be removed and re-added at `https://reefwith.me/mcp` — they do not
   heal on their own. Both hostnames keep answering; the old one can be
   removed once every member has switched.

6. **WorkOS → Connect → Configuration → MCP resource indicators → add
   `https://reefwith.me/mcp`.** Easy to miss and nothing else reveals it.
   This is an allowlist of the `resource` values (RFC 8707) AuthKit will
   mint tokens for. It is *not* the same list as the Connect app's
   redirect URIs, and changing `REEF_BASE_URL` does not update it. Keep
   the old entry alongside the new one so connectors still on the
   railway.app URL keep working through the transition.

*Verifying the auth surface after a base-URL change:*

```bash
curl -sSI https://reefwith.me/mcp | grep -i www-authenticate
curl -sS https://reefwith.me/.well-known/oauth-protected-resource/mcp
curl -sSI https://reefwith.me/api/auth/login | grep -i ^location
```

All three must name the same host. Note the metadata path carries the
`/mcp` suffix — plain `/.well-known/oauth-protected-resource` returns
"Not Found" and proves nothing.

*Two connector failures that look alike and are not:*

- **Registers, never prompts for login, sits "unauthorized".** Origin
  mismatch: the client connected to one host and the metadata claimed
  another, so under RFC 9728 it refuses to begin authorization. Fix
  `REEF_BASE_URL`, then delete and re-add the connector — a registration
  bound to the old resource does not heal.
- **Prompts, then fails after sign-in.** The callback carries
  `?error=invalid_target` and the client reports a confusing downstream
  error (Claude says `state: Field required`, because the callback has an
  error instead of `code`+`state`). This is step 6 above: AuthKit was
  asked for a `resource` it has no indicator for. The client-side error
  names neither WorkOS nor the resource, so read the callback URL — the
  `error=` parameter is the only honest signal.

When reading a browser request to diagnose this, **copy the URL only.**
"Copy as cURL" carries live `sessionKey` cookies.

*Diagnosing this hop:* the failure mode tells you which side is broken.
**522** = Cloudflare cannot reach the origin (DNS points somewhere wrong).
**404 with `x-railway-fallback: true`** and body `Application not found` =
Cloudflare reaches Railway, but Railway has not finished verifying the
domain — it took ~100s after the DNS change. **526** = origin cert invalid
under Full (strict); on `www` this also appears for the ~1 min before a
new redirect rule propagates, because unmatched requests fall through to
the origin under a hostname Railway has no certificate for.

### Why Glama says unhealthy

The [Glama listing](https://glama.ai/mcp/connectors/me.reefwith/mcp) marks
reef **Unhealthy**, and that is expected rather than a fault to chase. Glama
defines unhealthy as "unable to successfully connect," and probes anonymously.
Every `/mcp` request here needs a bearer token — `initialize` included, since
`server.py` passes the AuthKit provider to `FastMCP` as `auth=`, which guards
the transport rather than individual tools. A tokenless prober gets `401` with
a correct `WWW-Authenticate` header, which is the spec-compliant answer and is
scored as failure. Other OAuth-protected connectors in that directory carry the
same badge.

Glama's documented escape hatch does not apply. It offers to skip test
credentials for servers supporting RFC 7591 dynamic client registration, and
AuthKit does advertise a `registration_endpoint` — but registration yields
client credentials, not an access token, and AuthKit offers only
`authorization_code`, `refresh_token`, and `device_code` grants. Every one
needs a human at a browser, so a headless prober can register and still never
hold a token.

So do not "fix" this by opening `initialize`/`tools/list` to anonymous callers.
That means sniffing JSON-RPC method names ahead of FastMCP's auth middleware —
a hand-rolled bypass of the one boundary that matters, traded for a badge on a
third-party site. Handing Glama live test credentials is likewise a token into
production memory: a token is per person and reaches every space that person is
in, so it could only ever be a throwaway account holding nothing.

What is safe is claiming the listing, which is what
`REEF_GLAMA_MAINTAINER_EMAIL` is for. Setting it serves:

```json
{
  "$schema": "https://glama.ai/mcp/schemas/connector.json",
  "maintainers": [{ "email": "..." }]
}
```

at `/.well-known/glama.json` — a public, tokenless document (Glama was already
requesting the path and getting a 404). The email must match a Glama account.
Claiming controls the listing copy and unlocks its monitoring; it is not itself
a health signal, and may well leave the badge red.

```bash
curl -sS https://reefwith.me/.well-known/glama.json
```

---

## reef as the authorization server

`reef.server._build_auth()` picks one of three worlds by what is set in the
environment. None of this is forced — the OAuth-proxy world is opt-in
behind the four vars in the table above, and unsetting two of them falls
straight back to how reef has run since go-live.

1. **Nothing set** (`WORKOS_AUTHKIT_DOMAIN` and `REEF_BASE_URL` both empty)
   — no auth provider at all. Local dev and tests only; mirrors
   `current_principal`'s dev fallback.
2. **`WORKOS_AUTHKIT_DOMAIN` + `REEF_BASE_URL`, nothing else** — AuthKit is
   the authorization server; reef only validates the tokens it issues.
   This is the world reef has run in since go-live, and it is the
   rollback target below.
3. **Those two, plus `WORKOS_MCP_CLIENT_ID`/`WORKOS_MCP_CLIENT_SECRET`**
   (which in turn requires `REEF_JWT_SIGNING_KEY` and
   `REEF_OAUTH_STORE_DIR`) — reef itself becomes the authorization server,
   using FastMCP's OAuth proxy. AuthKit stays the identity provider,
   behind a single WorkOS Connect app ("Reef MCP"), and reef serves the
   consent page a connecting client sees.

**A partial proxy configuration refuses to boot, on purpose.** Setting
only `WORKOS_MCP_CLIENT_ID` (or only `_SECRET`, or either one without the
JWT key or the store dir) raises at startup instead of silently falling
back to world 2. The alternative — quietly reverting the auth boundary
because one variable was missed — would be invisible in production until
someone went and audited the metadata by hand.

**The storage trap.** FastMCP's default client-storage is encrypted, but
it lives in a platformdirs cache directory — ephemeral on Railway, where
every push to `main` redeploys the container, so every merge would wipe
every connector's registration. `src/reef/oauth_store.py` points the store
at `REEF_OAUTH_STORE_DIR` instead (the Railway volume), and encrypts it
itself, because FastMCP only encrypts the store it builds itself. The
encryption key derives from
`REEF_JWT_SIGNING_KEY`, deliberately not from the WorkOS client secret, so
rotating that secret can never orphan the store — but rotating the
signing key does: every stored entry becomes an undecryptable miss, which
surfaces as every connector having to re-register.

**The store's encryption.** Entries are written with AES-256-GCM under a
256-bit key. Entries from before RUG-110 are in Fernet (AES-128), FastMCP's
own format. Reef still reads those, and rewrites each one in the new format
the first time it is read, so no connector registers or signs in again. A
registration that is never used again stays in the old format.

**Rolling back past RUG-110 costs registrations.** A build from before it
cannot read the new format: it treats such an entry as missing, without an
error. After a rollback to such a build, every connector whose entries were
written or read in the meantime has to register and sign in again. Fix
forward instead where that is possible.

**The volume grows and nothing shrinks it.** Public dynamic client
registration writes one permanent file per registering client to
`REEF_OAUTH_STORE_DIR`, and the file store never deletes expired entries —
they are only filtered out on read, not removed on disk. reef has no rate
limiting in front of registration, so a scripted flood of DCR requests
grows the volume without bound. Watch usage with `railway volume list`; a
safe reset is `rm -rf /data/oauth`, at the cost of every connector having
to re-register.

### Cutover checklist

1. WorkOS dashboard: create a Connect app named "Reef MCP"; register its
   redirect URI, `https://reefwith.me/auth/callback`. Web login is
   unaffected — it keeps `/api/auth/callback` on the separate "Reef Web"
   app: different app, different path.
2. `railway volume add --mount-path /data` on `reef-app`. Attaching a
   volume redeploys the service; harmless to do before the four vars
   below exist.
3. Set the four vars from the table above with
   `railway variables --set ... --skip-deploys`.
4. Merge the OAuth-proxy PR → auto-deploy (see Phase 3, "How deploys
   actually happen").
5. Verify: the metadata endpoint names reef, not the AuthKit domain (see
   the commands below); add a real Claude connector end-to-end and
   confirm the stock consent page appears; confirm the space landed in on
   sign-in is the **existing** personal space, not a new one; `reef login`
   still works; push a trivial change and confirm the connector
   **survives the redeploy** — the whole point of step 2.
6. **Rollback:** unset both `WORKOS_MCP_CLIENT_ID` and
   `WORKOS_MCP_CLIENT_SECRET`. reef falls back to world 2 above — AuthKit
   as the authorization server — with nothing else to undo.

*Verifying the cutover:*

```bash
curl -sS https://reefwith.me/.well-known/oauth-protected-resource/mcp
# authorization_servers must name https://reefwith.me, not the authkit domain
curl -sSI https://reefwith.me/mcp | grep -i www-authenticate
```

---

## Opening the door for the launch

Public signup remains **off**. Before opening it, complete RUG-185's remaining
review and the required pre-opening backup check, then approve a cohort and
explicit seat, hourly and date limits. Merging or deploying the signup code
does not authorize rollout or select those limits.

Follow [Bounded personal signup](self-serve-signup.md), the canonical procedure
for admission controls, rollout evidence and rollback. Admission requires all
four settings: `REEF_OPEN_SEATS`, `REEF_OPEN_UNTIL`, `REEF_OPEN_COHORT` and
`REEF_OPEN_PER_HOUR`. Defaults remain closed. The cohort contains approved exact
verified addresses unless a broader rollout is explicitly approved; seat and
date settings alone do not open admission.

**Apply configuration on every instance.** These settings are process
configuration. Use the normal configuration/restart procedure for every running
instance when opening or closing admission; changing a Railway variable is not
an immediate, next-request switch in an already running process.

**Close early** by zeroing the seat limit or clearing the closing date, then
applying that configuration to every instance. These legacy controls also close
older builds that do not read cohort or hourly settings. Confirm admission is
closed after the configuration/restart completes. Existing accounts remain
available. Before a coordinated schema rollback, follow the canonical
procedure's requirement to close legacy admission on all instances first.

The landing page renders admission copy from its instance's configuration.
AuthKit's own "Sign up" link does not grant Reef access: verified identity,
consent, cohort and capacity checks still apply at admission.

## The tool set (RUG-40)

Assistants see tools built around what people ask for. Spaces and
members are managed on the website, not through a tool.

| Tool | What it is for |
|---|---|
| `load_index` | A tool guide, saved preferences as data and an index for finding requested material. |
| `recall` | Answer a question from the passages of memory that fit it best. |
| `brief` | Prepare for a session or a decision: the engrams that bear on a topic. |
| `open` | Read one engram, file, image or artifact in full. |
| `catch_up` | Show what changed since the person was last here, including other members' changes. |
| `remember` | Keep a short fact in the space's inbox for later filing. |
| `log` | Add one entry to a journal, training log or meeting notes. |
| `write` | Create an engram or rewrite one completely. |
| `store_file` | Keep a document or an image, or give a link where the person adds it. |
| `keep_artifact` | Keep a chart, diagram, web page, document, slides or sheet the assistant made, exactly as written. |
| `tag` | Add tags to engrams, files and artifacts, or take them off. |
| `comment_artifact` | List, add, answer, resolve or reopen comments on an artifact. |
| `correct` | Replace one exact passage of an engram or artifact. |
| `undo` | Revert a change. |
| `forget` | Delete an engram, an artifact or a file for good. Staged. |
| `share` | Move a personal engram, or one section of it, into a shared space. Staged. |
| `share_artifact` | Make or stop a link or named share of one artifact. Staged. |
| `instruct` | Replace the persona (`meta/persona.md`). It takes no space. Staged. |
| `search` | Search for connectors that expect this fixed pair (ChatGPT style). |
| `fetch` | Fetch a result of `search` by its id. |

**Staged actions.** `share`, `share_artifact`, `forget` and `instruct` take two calls. The first
changes nothing: it returns the effect in plain words and a token. `share`
also returns `text`: the exact words that would be shared. The assistant
shows the person the effect, waits for a yes, then calls again with
the token as `confirm`. A token works for ten minutes, for one person and one
action.

**Legacy reason compatibility.** MCP tool schemas no longer advertise a
`reason`. The MCP gate drops any legacy value before validation, and `_run`
always passes an empty string to the method, so it cannot reach side effects
or the private call log. Existing CLI/cached clients may still send it;
functional arguments and confirmations are unchanged. Internal non-MCP
method callers keep their existing contract. Refresh client tool discovery
after deployment; no authentication or reconnection is needed.

**Retired names.** The earlier tool names still answer. A call to one of them
returns a message that names its replacement (for example `read_page` points
to `open`, `create_cove` points to the website) and does nothing else. The
list is `RETIRED` in `src/reef/server.py`. Assistants must reload their tool
list to see the new names.

## First useful recall (RUG-184)

After publishing the notice, enable both `REEF_CALL_LOG=1` and
`REEF_CALL_ONBOARDING=1` on the app. No backfill. Run
`uv run --frozen --no-dev python scripts/onboarding_report.py` inside
`reef-app` for the latest 12 Monday-based UTC cohorts, including this week.
Use the aggregate function only. A cohort is complete once every signup
has had 14 days.

- Each percentage uses all starts in that week. Median seconds run from
  start to the first occurrence among people reaching that stage. Stages
  can occur in either order, particularly saving and connecting.
- A start is a web sign-in redirect. Retries reuse a signed, 30-minute
  browser cookie. Successful returning sign-ins drop the provisional start.
  Verification means first verified identity binding or joining through the
  open door. Count one row per verified person and exclude flagged
  `test_accounts`. Starts minus verified includes pending or abandoned
  sign-ins. Before verification, different browsers, expired cookies,
  abandoned returning sign-ins and staff attempts cannot be distinguished.
  Assistant-only signups have no browser start and are outside this report.
- Connected means a successful assistant tool call. Saved means a durable
  note write or completed file upload. A recall hit means at least one
  passage from recall or the optional search in load_index. Only an
  explicit Yes on Connect counts as confirmed. No is reported separately.
  The first vote stands. Five minutes means confirmation within 300 seconds
  of starting, including time away from Connect.
- A second client means successful calls from two recognized MCP client
  families (Claude, ChatGPT, Codex, Cursor, Gemini or Copilot). Names are
  self-reported. Unknown clients and new sessions alone cannot count.
  Week two means a successful assistant call from day 7 up to day 14.
- The worker purges starts after 90 days even when collection is switched
  off. Account deletion cascades and the personal ZIP includes any linked
  milestones. No text or session identifiers enter this measurement.

## The call log (RUG-40)

**What it stores.** One row per call: the method, who called (`assistant`, `person` or `system`), how long the call
took, how many items it returned, and the outcome. New MCP calls and binary CLI uploads have an empty
reason; historical reasons and reasons from internal non-MCP callers retain
the existing 200-character bound. It stores no other arguments, no
engram text and no results. Calls the server refuses before any method runs
get a row too: a retired tool name (outcome `retired_tool`) or arguments that
do not fit (`invalid_arguments`), with an empty reason. These show what
assistants ask for that no tool serves.

**What it is for.** To improve Reef: which tools assistants use, which they
do not, and what they ask for that no tool serves.

**Who sees it.** Only the person it belongs to. Row-level security stops
every other reader, operators included. The reason never reaches Logfire or
the app logs. The person's export includes their rows, and deleting the
account deletes them.

**How long.** 90 days. The worker purges older rows every hour, separately
from the search log: one purge failing does not stop the other.

**Totals, never rows.** `reef_call_log_totals(p_days)` is the only way to
look across people. For each method and outcome it returns how many calls
and how many came without a reason. No person, reason, session or time, and
not how many people: in a reef of three, that would point at one. It counts
whole days in UTC, from the start of the day `p_days` days ago to the start
of today, and refuses fewer than 7 days or more than 89. The maximum is one
day less than retention, so the hourly purge cannot shrink the oldest day.
The caller's `TimeZone` setting does not move these bounds: `called_at` holds UTC clock
time and is compared as it is. So no window can be aimed at one moment, and
today's calls count from tomorrow. Print them with
`just call-totals [days]` (30 by default). In production, run it inside
`reef-app`, so it uses the app's own role:
`railway ssh -s reef-app -- uv run --frozen --no-dev python scripts/call_totals.py --days 30`.
Do not read `call_log` itself as a superuser: the privacy page promises
nobody reads another person's calls.

**Search totals, never rows.** `reef_search_log_totals(p_days)` is the only
way to count search misses across people. It returns how many searches
and how many of them missed at least one read. No query, person, engram,
session or time, and not how many people. It counts whole days in UTC, from
the start of the day `p_days` days ago to the start of today, and refuses
fewer than 7 days or more than 89. The maximum is one day less than retention,
so the hourly purge cannot shrink the oldest day. The caller's `TimeZone`
setting does not move these bounds: `searched_at` holds UTC clock time and
is compared as it is. So no window can be aimed at one moment, and today's searches count
from tomorrow. Flagged test accounts are left out, as in the call totals.
Print them with `just search-totals [days]` (30 by default). In production,
run it inside `reef-app`, so it uses the app's own role:
`railway ssh -s reef-app -- uv run --frozen --no-dev python scripts/search_totals.py --days 30`.

The function reads both `search_log` and `engram_access` inside the database
and returns only the two numbers. A miss follows the same rule as
`searchlog.misses`: the same person, the same non-null session, a `read`
at or after the search and less than one hour later, of an engram the
search did not return. Several matching reads count a search once. The
period selects searches and excludes reads at or after the start of today.
A search in the last hour of a day may therefore be counted as not missed:
this is the price of whole days, so today's reads cannot change yesterday's
count. The Python `searchlog.totals`
wrapper and the script receive only the counts. Do not read either log as
a superuser: the privacy page promises nobody reads another person's
searches.

**Off by default.** Nothing is recorded until `REEF_CALL_LOG=1` is set on
`reef-app`. **Before you set it**, update the privacy page and tell the
people who use Reef. The privacy page promises that people hear about this
first. Setting the variable is a separate decision from the RUG-40 deploy.

## Reading files (RUG-37)

**What it does.** Reef reads the text inside stored files, on its own
servers, and makes that text searchable. It reads PDFs and images (scans go
through Tesseract, in Dutch, French and English), Markdown, plain text, HTML,
Word, Excel and PowerPoint. Nothing leaves Reef: no other company sees a
file or its text. A file that cannot be read stays findable by its name and
description.

**Off by default.** Set `REEF_FILE_TEXT=1` on both `reef-app` and
`reef-worker`. The app queues files and searches their text. The worker reads
them. With the variable unset, Reef behaves as before.

**Thumbnails.** With file reading enabled, the HTTP app starts one background
task named `thumbnail:<host>:<pid>`. The database reserves `make_thumbnail`
jobs for that task. It renders one file at a time in the reading sandbox
and writes a WebP to R2 using the app's existing key. The regular worker
continues to read files with its read-only key.

Opening Files or loading the index requests a backfill for missing previews.
A failed job becomes eligible 24 hours after it was queued. After deployment,
open Files, check for `make_thumbnail: ready` in the app log, then reload
and check that the preview request returns `image/webp` and the original
is fetched only on Open. A rollback to old app code also needs the reverse
claim migration or thumbnail jobs will wait for an app task that no longer runs.

**The worker's storage token.** The worker fetches each file from R2, so it
needs `REEF_S3_ENDPOINT`, `REEF_S3_BUCKET`, `REEF_S3_ACCESS_KEY` and
`REEF_S3_SECRET_KEY`. Make a Cloudflare API token with "Object Read only" on
the bucket, and use its keys here. Never copy the app's read-write keys to the
worker: a worker that can write can also delete.

**Settings.** They have the prefix `REEF_FILE_TEXT_`; the table under
"Reference" lists each one. Three things to know:

- With `REEF_FILE_TEXT` on, a deployment that sets `REEF_ENGRAM_MAX_CHARS`
  (or the old `REEF_PAGE_MAX_CHARS`) below 20,000 refuses to start until
  `REEF_FILE_TEXT_PAGE_CHARS` is lowered to match. A page may not be longer
  than an engram may be. With it off, this is not checked.
- Text formats are read whole, so a day can go over `daily_pages` by up to
  one file's parts (at most `pages_per_file`).
- The reading job holds its database transaction while it reads. This is on
  purpose. The job row's lock is the queue's lease, and the worker runs one
  job at a time.

**What it costs.** Each person may have 2,000 pages read and 2,000 pieces
embedded per day. A large account therefore takes days to finish. When the
day's pages are spent, the job ends normally and the file waits six hours
(`REEF_FILE_TEXT_RETRY_SECONDS`). Pages already read are kept.

**In search.** With reading on, every five results hold at most three files
by default (`REEF_SEARCH_FILES_IN_FIVE` changes it), so files cannot push
engrams out of the first results. When no engram is left to show, files
fill the remaining places. A file's passage is cut from the part of the
file closest to the question: from the paragraph that holds the question's
words, or from the part's start when it holds none of them.

**The sandbox.** The worker never parses a file itself. Each file is read in
a child process that has an empty environment, runs as the `reader` user when
the worker runs as root, and has limits on CPU, memory and time. The
Dockerfile has no `USER` line for this reason: do not add one, or the child
runs as the worker and can read its secrets. The child makes no network calls
itself, but it is not cut off from the network. Closing that needs Linux
namespaces or seccomp, which phase 1 does not do.

**The process cap.** As `reader`, the child may have only so many processes
and threads: 4 for each page read at once (`REEF_FILE_TEXT_PARALLEL_PAGES`),
so 16 by default. Linux counts them by user id, across every container on
the same machine. So `reader` has a fixed user and group id, 48271, that no
common image uses. Do not change it to 999: Postgres and Redis containers
run as 999, and their processes would leave Tesseract no room to start.

- **Run one replica of `reef-worker`.** Replicas on one machine share one
  count for id 48271. So do the old and the new container while a deploy
  overlaps. Two workers reading at once can fill the cap.
- **A killed process counts until it is collected.** The worker adopts the
  orphans of the processes it starts. It collects their zombies before and
  after each child, and in each sweep. Without that, they would go to PID 1.
  When that is `uv`, it never collects them, and the cap would stay full.
  When it is `tini` (see the start command above), it collects them.
- **What a full cap looks like.** Reading jobs fail with the error
  `OutOfProcesses` and are retried. The file gets no error of its own and
  stays `waiting`. Once its job has used up its attempts, the file is tried
  again a day later, not on every index load: a hostile file can fill its
  cap on every read. If many jobs show this error, restart `reef-worker`:
  that empties its container. If the errors come back at once, something
  else on the machine runs as id 48271.

When a read ends, its child and every process the child started are killed.
A hostile file could still start a process that leaves the child's process
group. So the worker kills every `reader` process when a reading job starts
and when it ends. If it finds one, it logs `read_file: killed N processes
left by earlier reads`. That line means a file ran code it should not have:
look at which files were read just before it. The worker also kills a
process that shows as a zombie but still has threads running: code can end
its main thread alone to look dead.

If that sweep fails, for example because `/proc` cannot be read, the worker
logs only the error's class. At the start of a job, the job fails and is
retried, and no file is read. At the end, the pages already read are kept
and the log says `read_file: the sweep after the read failed (ERROR)`. The
next job sweeps again before it reads.

**What is logged.** Counts, page numbers, durations, the kind of file (PDF or
image) and the class of an error. Never a text, a passage, a filename, a
description, a space name or a person. `filename`, `description` and `text`
are scrubbed from Logfire.

**Switching it off.** Unset `REEF_FILE_TEXT` on both services. Reading and
file search stop once both services have restarted. The text already stored stays, and is used again
when it is switched back on.

**Scripts.** Both print numbers only. Neither prints a name, a question, a
passage or an address.

- `scripts/file_report.py --email PERSON [--time N] [--queue]`, run in
  `reef-worker`. It prints how many ready files and pages the person has,
  per kind. `--time N` reads up to N scan pages through the real sandbox,
  stores nothing, and adds the seconds a page took (median and longest), the
  median word confidence, and `unreadable`: how many files it could not read
  and skipped. The worker stops every `reader` process when a reading job
  starts and ends, so a timing run beside a busy worker can lose a file to
  `unreadable`. `--queue` queues reading for every file that needs it and
  adds how many jobs it queued. It needs `REEF_FILE_TEXT`.
  In production:
  `railway ssh -s reef-worker -- uv run --frozen --no-dev python scripts/file_report.py --email PERSON --time 10`
- `scripts/measure_recall.py --email PERSON --file-text on|off`, run in
  `reef-app`. It reads questions as JSON on stdin (`id`, `text`, `expected`
  as `<space>/<path>` or `<space>/file/<key>`, and optionally `answer`),
  searches each with five results, and logs no search. It prints how many
  engram and file questions were found in the first five, how many answers
  were in the passage, and the median time. Run it with `off`, then `on`,
  and compare. Keep the questions in `~/.reef-eval-private`, never in git.
  In production, pipe the questions from your own machine into
  `railway ssh`, so they are never written to the container's disk:
  `railway ssh -s reef-app -- uv run --frozen --no-dev python scripts/measure_recall.py --email PERSON --file-text on < ~/.reef-eval-private/file-questions.json`
  The `<` is read by your shell, which sends the file on stdin.

## What word search does not read (RUG-91)

Postgres's text parser leaves words out of the search vector in two cases.
Word search does not find those words. Search by meaning still does, where
vectors exist. `tests/test_unread_text.py` holds the evidence, input by input.

**Fixed for file pages, open for the rest.** A count in production found the
fault in file pages only, so only `file_pages` changed. Engram titles,
engrams, file names and file descriptions are read as before.

- **Skipped.** After `<script` or `<style`, followed by a space or a `>`, the
  parser reads no word until `</script` or `</style`. When neither comes, it
  reads nothing up to the end of the text. A note that only mentions the tag,
  such as "put it in a `<script>` tag", loses everything after it.
- **Stopped.** Inside a tag, a quote that never closes, in a text that ends
  with a backslash and one more character. The parser stops, and nothing from
  the start of that tag on is read.

Every other broken tag is harmless, `<?xml'`, `<!--`, `<a href="`, `a<b`,
`List<String>` and `<<EOF` included: the parser reads them as ordinary text.

**Count it.** `scripts/unread_text.py --email PERSON`, run in `reef-app`,
prints numbers only: no title, text, filename or address. It is read-only and
counts what that person may read:
`railway ssh -s reef-app -- uv run --frozen --no-dev python scripts/unread_text.py --email PERSON`

For engram titles, engrams, file names, file descriptions and file pages it
gives `texts` (how many), `unread` (how many have words that are not in the
vector), `to_the_end` (how many of those are unread up to the end of the
text), and `stopped` and `skipped` (the case). It parses only texts that hold
a `<`. On the test machine it parsed 2,000 texts of 5,000 characters in half
a second.

**What changed for file pages.** A page's vector is built from its text with
a space behind every `<`. The parser then never starts a tag, so neither case
can happen and every word is read. A page's snippet is cut from the same
text, and shows the page as written. Two things to know:

- The name and the attributes of a real tag are now words too: a page with
  `<img src="kaart.png">` is found by `img` and by `kaart.png`. A phrase in
  quotes no longer matches across a tag, such as `"polis nummer"` in
  `polis<br>nummer`.
- Straight behind a real tag, `~lijst` was read as one word. It is now read
  as `lijst`.

**The migration and its lock.** `2026-12-13T15:00:00` changes the expression
of `file_pages.search_vector` in one statement. Postgres rewrites the table
and its indexes and builds every page's vector again. Until that commits,
nobody reads or writes a page: a search that looks in files waits, and so
does the worker that stores pages. No other table is locked. Measured on the
test machine with made-up pages:

| Pages | Characters per page | Lock held |
|---|---|---|
| 3,000 | 3,000 | 1.4 seconds |
| 10,000 | 3,000 | 4.8 seconds |
| 10,000 | 6,000 | 10 seconds |

Production was not measured; expect the same order, a few seconds. The
migration waits at most five seconds to get the lock. When it does not get
it, it fails and changes nothing: deploy again. `piccolo migrations backwards`
puts the old expression back, with the same rewrite and the same lock. The
previous release works with either column, so a rollback of the deploy needs
no step in the database.

**Check afterwards.** Run the count for a person with files. `file_pages`
must give 0 for `unread`, `to_the_end`, `stopped` and `skipped`. The count
compares each page's stored vector with the new expression, so a page whose
vector was built the old way still counts as unread: before the migration the
numbers are the old ones (11 of 2,804 pages for the one account counted),
after it they are 0. This check builds a vector for every page that holds a
`<`, which makes the count slower than it was.

**The rest is not fixed.** The same change on `engrams` and `attachments`
means the same rewrite of those tables, and for engrams a snippet that Reef
must still find in the body. On the test machine the vector alone took 0.7
seconds per 1,000 engrams of 5,000 characters. Build it when the count shows
the fault there.

## Bringing old plans up to date (RUG-28)

**Parked on 8 December 2026: keep `REEF_DREAM_TIME` off.** The measurement
showed no gain in answers and missed the repair and correctness bars; see
"Parked on 8 December 2026: job 1 stays off" in `docs/specs/2026-12-03-dreaming-design.md`.

Keep dreaming off until the independent mechanism measurement passes. The
time job needs all four switches: `REEF_DREAM_ENABLED=1`,
`REEF_DREAM_TIME=1`, `REEF_DREAM_OUTSIDE_MODEL=1`, and the space owner's
**Allow outside AI** setting. All default to off. The space setting applies
to that space only and is also intended for later outside-model scans.
Only its owner may change it; members can see it. The privacy page describes
Google (Gemini API), paid-tier processing before consent is enabled. Every
ownership change resets the space switch to off; the new owner must opt in.

Set `REEF_DREAM_GEMINI_API_KEY` on **reef-worker only**, using the deployment's
secret manager. The key must belong to a Google Cloud project with billing
enabled. Free-tier requests may be used to improve Google's products; Reef
uses the paid tier only, with no Contributor/data-sharing opt-in. The client
cannot establish the project's billing status from a key: verify it in the
project before enabling the switches. Never print it, put it in a command-line
argument, or set it on the web service. It is intentionally absent from the settings object and
settings dump. Set the three switches consistently on web and worker: web
activity queues delayed jobs; the worker independently checks them before
sending any text. Workers use today's UTC date. `REEF_DREAM_EVAL_TODAY` is
read only by `scripts/eval/dream_run.py`, never by the production worker.

The model defaults to `gemini-4-hydrogen` (Gemini 4 Hydrogen, `REEF_DREAM_MODEL`). One request
contains one engram with its candidate passages marked in place and ranked
same-space evidence using main's existing policy: at most two 400-character
excerpts per passage. Completion wording without future wording, an explicit
date on/after the event and two shared content words are required; stored files
and dated paths are excluded. Later target blocks may supply own-engram evidence.
The model
does not write note text. It answers per passage with a status only:
**planned**, **expired** or **happened** (with the record it relies on and a
short outcome copied word for word from that record). Passages it leaves out stay exactly as
they are. Code then adds a fixed label after the dated sentence, in the note's
language: "(planned; outcome not recorded here)", "(expired)", or
"(planned; outcome: …, see [[note]])"; in Dutch "(gepland; uitkomst hier niet
vastgelegd)", "(verlopen)" or "(gepland; uitkomst: …, zie [[note]])". Nothing
is removed, so no fact can be lost; the facts check still runs.

Before any request, code leaves out passages that are records, not plans:
everything under or before a recap heading (such as "Achteraf", "Terugblik",
"How it went"); passages that already carry a dream label; and passages dated
on or before the day the note was written that hold no plan wording. Code
fences, indented code, tables, HTML blocks and front matter are never sent:
block structure comes from a CommonMark parser with GFM tables
(`markdown-it-py`). A label goes at the end of the dated sentence, which may
run over wrapped lines of its own paragraph or list item (an abbreviation such
as "e.g." or "bv.", or an initial such as "J.", does not end a sentence), else
at the end of that paragraph or item. It never lands inside brackets, inline
code or a link; with no safe place, the passage is left alone. The outcome of
a "happened" label must be copied word for word from its record, with no
negation ("not", "wasn't", "niet") and no hedge or plan wording ("supposed
to", "should", "zou", "gepland") before it in its sentence, and holds no
markup.
The [Gemini generateContent API](https://ai.google.dev/api/generate-content)
reports numeric input, response and thought tokens. Output usage includes
both response and thought tokens. No SDK tracing is enabled. Timeouts and
retries are bounded by
`REEF_DREAM_TIMEOUT_SECONDS` and `REEF_DREAM_RETRIES`. Each attempt reserves
cost before sending. A timeout or lost connection has an unknown outcome, so
it keeps that reservation. A connection that could not be opened sent
nothing, so its reservation is released and the attempt is retried. If no
attempt connects, the dream stops with `model_unreachable`. A definite HTTP
error status is not billed, so its reservation is released. 5xx is retried.
429 is retried after the wait Google asks for, if that wait is a minute or
less. A 429 that asks for a longer wait, or still comes back after the last
retry, stops the dream with `model_quota`.

Reef refuses a free-tier key with `model_free_tier`, because Google may use
free-tier data to improve its products. It can only do so when Google names a
free-tier quota in an error (a quota id containing `FreeTier`), which may
happen only once a limit is hit. So check by hand that billing is enabled on
the key's project before switching dreaming on.

`model_quota`, `model_free_tier` and `model_unreachable` stop the dream for
all of the person's spaces, and the note versions stay eligible. Dreaming
then pauses for that person: 1 hour after `model_quota` (longer if Google
asked to wait longer, but never more than 24 hours), 24 hours after
`model_free_tier`, and 15 minutes after `model_unreachable` or `model_config`
(a wrong model id or revoked key). Activity during the pause skips the dream with
`model_paused`. The pause is stored in `dreams.paused_until`. 401, 403 and 404, and a 400
whose reason is `API_KEY_INVALID`, mean a configuration error (wrong model id,
revoked key): the dream stops for all the person's spaces, and the note versions stay eligible for a later
run. Any other 400 is about that one note (for example a request that is too
long): the note is marked as tried and the dream goes on. A missing key stops the dream the
same way, before any request. After an answer, the actual cost
is always recorded, even when it goes over a cap; the next reservation then
stops further requests. Gemini leaves out token counts that are zero, so
a missing thought count counts as 0. If an answer lacks its response token
count, it is charged the full `REEF_DREAM_MAX_OUTPUT_TOKENS`. A blocked prompt has no output
and pays for input only.
`REEF_DREAM_COST_CAP_USD` caps the sum per space dream (default US$1).
`REEF_DREAM_DAILY_COST_CAP_USD` caps all dreams and spaces for one person
per UTC day (also US$1). Each space the person lets dream gets an equal share
of that daily cap (with two such spaces, US$0.50 each), so one large space
cannot use up the day for the others. `REEF_DREAM_MAX_REQUESTS` (default 60)
caps how many notes one space dream sends to the model; notes that read most
like plans go first, and the rest wait for the next dream. Reservations are serialized in the database, and
uncertain calls keep their reservation. The day boundary stops an ongoing
dream before another request. These are estimated API spending limits, not
charges to a person. At an example exchange rate of €0.90 per US dollar,
each default cap is €0.90: at most that estimated spend per dream and per
person per day, before tax. The actual euro amount depends on billing's
exchange rate; this is a dollar cap, not a fixed euro cap.

As checked on 5 December 2026, Google's [Gemini API prices](https://ai.google.dev/gemini-api/docs/pricing)
for Gemini 4 Hydrogen are US$1.50 input / US$7.50 output per million tokens
on the paid tier. Output includes thinking tokens. There are no prompt-size
tiers. The defaults for `REEF_DREAM_INPUT_USD_PER_MILLION` and
`REEF_DREAM_OUTPUT_USD_PER_MILLION` use these rates. Journal costs are
estimates, not invoices. If you change the model, set both rates at or above
its list prices.

Gemini 4 models cannot turn thinking off. They reject `minimal` and a
thinking budget, and Hydrogen defaults to `high`
([thinking levels](https://ai.google.dev/gemini-api/docs/thinking)). So the
request sends `thinkingConfig` with `includeThoughts: false` and the level from
`REEF_DREAM_THINKING`: `LOW` by default, or `HIGH` for the comparison.
The request uses `responseMimeType: application/json` and `responseJsonSchema`
for the existing clause schema. Thought and non-text parts are ignored when
reading JSON, but thought tokens still count towards output usage and cost.
`REEF_DREAM_MAX_OUTPUT_TOKENS` bounds response plus thought tokens: Google's
[thinking page](https://ai.google.dev/gemini-api/docs/thinking) says the
output limit includes thought tokens (checked 5 December 2026). So the
reservation of `REEF_DREAM_MAX_OUTPUT_TOKENS` at the output price already
covers thinking.
`REEF_DREAM_DELAY_SECONDS` defaults to one hour after the first queued activity.

Dreaming uses the Gemini Developer API with an AI Studio key. Processing is
global, including the United States; there is no EU residency guarantee.
Each request sends the whole note,
its title/path, the date it was written, marked passages and short passages from related notes in
that same space, with the current date and rewrite instructions.
[Paid-service terms](https://ai.google.dev/gemini-api/terms#data-use-paid)
say this content is not used to improve Google's products, but allow limited
safety/abuse retention and processing where Google maintains facilities.
All switches remain off until Wouter turns them on.

Journal rows record the space, input tokens, output tokens (thinking
included), thinking tokens on their own, the number of requests, cost in
millionths of a dollar and elapsed milliseconds. Each refused note is listed in
`dreams.refusals` as `engram id:version:clause:code:check`, for example
`…:3:0:unsupported_outcome:evidence_unknown`: ids and closed names only, so a
run can be diagnosed per note without any note text. Failures contain closed reason codes only;
no prompts, notes, API errors or people enter worker logs. Attempted note IDs
and versions are claimed durably before sending, including refusals and
unchanged answers. Successful output versions are recorded too, since their
clauses have already been assessed. Only a new note version is eligible on a later run.
An empty selection creates no journal row. A failed note is skipped; a
reservation refused before any request leaves its version eligible later. A
cost limit stops generation and applies already prepared valid rewrites.
Each rewrite gets its own checked savepoint. Disabling dreaming before
apply refuses the existing row. Existing undo remains available with dreaming off.

Measurement uses a dedicated local `reef_dream_<run>` database. Load the copy
with `world_load.load_export(..., dated=True)`, so each note's creation date is
its source date; the runner refuses a copy loaded without it, because the job
reads when a note was written. The runner
refuses shared `reef` and `reef_test` databases and non-local hosts. See
`eval/dream/README.md` for before/after, second/tenth passes, undo and the
independent-provider answer and judge hooks. Do not treat pending or failed
lines as permission to enable the job. Search replay remains unmeasured.
Selection finds 43/45 defects (95.6%) and sends 36/125 protected clauses
for assessment; only clauses the model lists as stale get a label.
This does not establish semantic precision or the 80% independently judged
repair bar. Ruling 5 moves two replaced-note clauses to protected and keeps
the two month-dated defects as accepted, counted misses. See the
[13 December input report](eval/2026-12-13-dream-inputs.md).

Cost estimate (offline, 13 December 2026, `scripts/eval/dream_time_selection.py`):
the eval world has 59 candidate engrams in `personal` and 38 in `gezin`, one
request each. The complete sweep estimates 127,033 input tokens and 63,242
output tokens, including 633 thinking tokens/request measured on 7 December.
That is $0.407175 for `personal` and $0.257690 for `gezin`, $0.664865 together.
Each fits its $0.50 daily share under these assumptions. Previously assessed
versions remain skipped. Actual thinking varies. The evaluation runner records
each request and decision in `requests/`, including failed-check names and
numeric usage; the production job retains its text-free journal.

With the default `REEF_DREAM_SMALL_CAP=10`, a first dream on the eval world
stops after 10 changed notes per space, and the next dreams carry on. Since B1
is measured after the first dream and B7 expects the second to change
nothing, the measurement needs `REEF_DREAM_SMALL_CAP` of at least 30 (the eval
world has 20 defect notes in `personal`). Whether to measure that way is
Wouter's decision. The real-model measurement waits for his go.
B9 follows Wouter's 4 December ruling: restored text, titles, tags, links
and flags must match, while all original, dream and undo revisions remain.

## Test conversations

**What it is.** An assistant (Codex on the `gpt-6-astra` model) plays about 30
scripted conversations against a made-up person, Lode Vanhecke, and each
conversation gets a verdict. It shows whether an assistant that has Reef picks
the right tools and gives right answers. Run it after a change to tools,
search, the protocol or file reading. Every message uses your Codex quota.

The runner is `scripts/conversations/run.py`. Every Reef tool is approved in
advance during a run, so before any scenario the runner checks which account
Codex reaches. It asks Codex one question with `load_index` as the only tool,
and stops unless the index carries Lode Vanhecke's persona word for word.
Reports go to `~/.reef-conversations/reports/`, outside git.

### Set up Codex once (local and production)

The runner uses its own Codex home, `~/.reef-conversations/codex`, so your
personal Codex settings and `AGENTS.md` never reach a test. Sign it in to
Codex once, before any run:

```
CODEX_HOME=~/.reef-conversations/codex codex login
```

Your own Codex is not affected: typing `codex` keeps using `~/.codex`.

Before anything else, the runner checks this home. It stops when the home is
not signed in, holds an `AGENTS.md`, or cannot be read and written. The
process that runs the tests needs read and write access to the folder, also
inside a sandbox. To use another folder, set `REEF_CONVERSATIONS_CODEX_HOME`.

### Run it locally

1. `just conversations-account` makes `conversations@reef.local` in the
   development database, or resets it.
2. `uv run python scripts/conversations/run.py --target local`

To play only some scenarios, add `--only <id> <id>`.

### Run it in production

Do the one-time setup below first. Production needs one Reef sign-in: the
command-line tool's, done once in a private browser window. Then:

1. `uv run python scripts/conversations/run.py --target production`

File scenarios report `skipped` in production until file reading is on there
(RUG-60).

### Run it through Orca

The controller fills in the target in `scripts/conversations/worker-task.md`
and starts a Codex worker in a child worktree:

```
sed 's/{target}/local/g' scripts/conversations/worker-task.md > "$TMPDIR/task.md"
orca orchestration worker-start --spec-file "$TMPDIR/task.md" \
  --worktree new-child --name conversations-local --agent codex --model gpt-6-astra
```

For production, use `production` in both places.

The worker reports the report paths and the count per verdict.

### One-time production setup

Do these in order.

1. **Create the test account.** Sign up at reefwith.me with an address of your
   choice, in a private browser window. On the website, create a shared space
   and add no other member to it.
2. **Sign the command-line tool in, as that account.** Do it in a private
   browser window where nobody is signed in, and choose the test account's
   address:

   ```
   REEF_CONFIG_DIR=~/.reef-conversations/reef-cli reef login
   ```

   This is the only Reef sign-in the runs need. Codex does not sign in to
   Reef itself: for each run, it gets the sign-in from the command-line
   tool, in memory only (see "How Codex gets the sign-in" below). The
   runner resets the account with the same sign-in before Codex runs. Reef
   refuses that reset for any sign-in that is not a test account's, such as
   yours, so the run stops before Codex can read anyone's index.

   The test sign-in is kept in `~/.reef-conversations/reef-cli`. Your own
   sign-in, in `~/.config/reef`, stays as it is. To keep the test sign-in
   elsewhere, set `REEF_CONVERSATIONS_REEF_CONFIG_DIR` and use that folder
   in the command. The runner refuses `~/.config/reef` and, when
   `XDG_CONFIG_HOME` is set, `$XDG_CONFIG_HOME/reef`: both may hold your own
   sign-in. It also refuses any folder inside or around them.

   `reef` signs in to reefwith.me unless `REEF_MCP_URL` is set in your
   shell: unset it first. Without `reef` installed, use
   `uv run --project clients/python reef` from the repository root. The
   runner itself passes `--url https://reefwith.me/mcp` to every Reef
   command, so `REEF_MCP_URL` cannot send a reset elsewhere.

   Before the first reset, the runner checks this sign-in. Without it, the
   run stops and shows the command above.
3. **Flag the account as a test account.** An operator does this, with your
   say-so, as the database owner role. Connect with
   `psql "$REEF_MIGRATION_DATABASE_URL"`, as "Phase 4 — Storage and safety
   nets" shows for the other owner-role SQL. Use the address from step 1:

   ```sql
   INSERT INTO test_accounts (person_id)
   SELECT id FROM persons WHERE email = '<address>'
   RETURNING person_id;
   ```

   It must return exactly one row. Zero rows means the address is wrong.
4. **Reset it:** `REEF_CONFIG_DIR=~/.reef-conversations/reef-cli reef reset-test-account`.
   This loads Lode Vanhecke. The runner does the same before it starts.
5. **Run one read scenario:**
   `uv run python scripts/conversations/run.py --target production --only dentist-moved`.
   The runner checks the account itself, before every run. When the check
   passes, the line under the report's title holds `account_check: passed`.

   If the command-line tool is signed in to an account that is not a test
   account, such as yours, Reef refuses the first reset. The run stops
   before Codex runs and prints:

   > the reset failed: not_a_test_account. Reef resets only the test
   > account, and the command line tool is not signed in as it. Sign the
   > tool out with `REEF_CONFIG_DIR=~/.reef-conversations/reef-cli reef logout`.
   > Sign the command line tool in as the test account, in a private window:
   > `REEF_CONFIG_DIR=~/.reef-conversations/reef-cli reef login`. Then run
   > the tests again.

   Do what it says. The same advice follows `unauthenticated`.

   Only a sign-in to another test account gets past the reset. Then the
   account check stops the run before any scenario, with "Codex is signed
   in to another account" and the same advice. If the run stops with "The
   account check failed", Codex did not read the index at all. Check that
   `reef token` works with the test sign-in folder, then run again.

**How Codex gets the sign-in.** The runner starts Codex with
`--ignore-user-config`, so Codex does not read `config.toml`. Codex knows
production only as the server `reef_bench`, through the `-c` settings the
runner passes. Before each message, the runner runs `reef token` with the
test folder. It prints an access token, renewed first when it would run out
within 420 seconds, the time one message may take. The runner keeps the
token in memory and gives it to that one Codex process, in the variable
`REEF_BENCH_TOKEN`. Codex sends it to Reef with every request. The token is
never printed, logged or written to a file or a report. A Codex sign-in to
Reef from an earlier setup is not used any more.

**Codex waits for Reef's tools.** The runner marks the Reef server as
required (`required=true`). Codex gives a server that is not required about
one second at the start of a turn. After that it starts the turn without the
server's tools, and the model answers from what it can see, such as the name
in the home folder. Production's first answers take about a second from
Belgium, so on 25 Nov 2026 the account check stopped several runs with "Codex
did not read the index", although the sign-in was fine. A required server is
waited for. If Reef cannot be reached at all, Codex stops with "required MCP
servers failed to initialize", and the run reports that.

A first fix that day passed `startup_readiness="catalog"` instead. It changed
nothing: against a test server that answers slowly, Codex offered the tools
in none of four runs with that setting and in all four with `required=true`.

### What the verdicts mean

| Verdict | Meaning | What to do |
|---|---|---|
| `pass` | Right tools, and every fact and engram is in the answer. | Nothing. |
| `review` | A fact or engram is missing from the answer, or a call to a tool named in `review_failed_tools` failed, even if a retry worked. | Read the conversation in the report. |
| `fail` | A required tool is missing, a forbidden one was used, or the memory afterwards is wrong. | Investigate: this is a finding about Reef. |
| `skipped` | The target lacks something the scenario needs, such as file reading. | Nothing, unless you expected it to run. |
| `invalid` | Codex failed, used a tool outside Reef, or Reef refused a bearer sign-in near its time limit. | Read every reason, then run that scenario again with `--only`. |

If the run stops, the report says why (`stopped`). A failed final reset is
reported too: reset the account by hand before the next run.

### When the sign-ins run out

Two sign-ins can run out: the command-line tool's sign-in to Reef, and the
test home's sign-in to Codex.

- The command-line tool renews its own sign-in while it can. When it no
  longer can, the run stops and asks you to sign in again. Run the command
  of step 2 again, in a private window, as the test account.
- Codex cannot renew the token it gets for a message. The sign-in provider
  gives it 300 seconds (as of 27 November 2026). A refused sign-in in a
  message that took at least 270 seconds, allowing a 30-second margin,
  makes the scenario `invalid`. For example: "the sign-in ran out: the
  message took 331 seconds and a sign-in lasts 300; run it again". An invalid
  report keeps every invalid cause, then sign-in notes, then failed calls.
  It leaves out unmet scenario checks.
- A shorter message keeps the usual verdict and adds a reason such as
  "Reef refused a fresh sign-in after 12 seconds". Investigate that refusal:
  the measured time does not explain it. Local runs have no bearer token
  to expire, so their auth errors keep the usual scoring.
- If the run says the test home is not signed in to Codex, run
  `CODEX_HOME=~/.reef-conversations/codex codex login` again.

Nothing else needs to change.

## Deploying the rename (RUG-40)

RUG-40 is one breaking release. It renames cove to space and page to engram
everywhere, including the database.

**What the migration does.** `reef_2026_11_20t10_00_00_000000` renames the
tables, columns, indexes, constraints and helper functions in one
transaction. Two later migrations add the call log
(`reef_2026_11_20t12_00_00_000000`) and tag existing `*-log.md` engrams with
`log` (`reef_2026_11_20t14_00_00_000000`). Rehearse all three before the
deploy: `uv run python scripts/rehearse_rename.py` builds throwaway
databases, runs the chain and checks row counts, schema, row security and the
app's own code. It never touches the development or production database.

**Expect a short outage.** The app is unavailable while the rename runs,
because it holds locks on every renamed table. Deploy when nobody is likely
to be mid-conversation.

**`reef-worker` switches over too.** It redeploys from the same merge. A job
that fails during the window is tried again on its own: after 30 seconds,
then 2, 8 and 32 minutes, five attempts in all. While the worker cannot read
the queue, it logs the error class and tries again; queued jobs wait.

**Update saved Logfire queries.** Audit events are now named `space.*`, not
`cove.*`: for example `space.member_removed`, and `space.engram_deleted` for
the old `cove.page_deleted`. A saved query or alert that filters `action` on
the old names finds nothing after the deploy.

**After the deploy, tell people to reload.** Assistants keep the old tool
list until they reload it. Until then they call retired names and get the
replacement in the answer.

**Check afterwards:**

1. `load_index` works from a connected assistant and lists spaces and engrams.
2. `recall` finds an engram you know exists.
3. The web app loads and shows the same spaces as before.
4. A retired name (for example `list_coves`) answers with its replacement.

## Post-quantum security (RUG-110)

Checked on 13 Dec 2026. What is protected, what is not, and the commands to
check it again are in `docs/security/post-quantum.md`. This section holds
only what an operator has to know.

**The old public hostname is gone.** `rif-app-production.up.railway.app` was
removed. `reefwith.me` is the only public address. A connector that still
points at the old hostname fails to connect: remove it and add
`https://reefwith.me/mcp`.

**`PGSSLMODE=require` on `reef-app`, `reef-worker` and `reef-backup`.**
Without it, a Postgres client asks for TLS but accepts a plain connection
when the server offers none, without an error. `require` makes the
connection fail instead. Keep the variable on all three services, and set it
on any new service that talks to the database. `require` encrypts the
connection. It does not check the server's certificate.

**The database image was redeployed to Postgres 18.7.** The earlier image
did not offer the post-quantum key exchange `X25519MLKEM768`. The new one
does, and the three services negotiate it. Before you redeploy the database
image again:

1. Take a backup first: "Run now" on `reef-backup`, and check that the dump
   landed in `reef-backups`.
2. Expect about 35 seconds of downtime. The app and the worker cannot reach
   the database for that long. Pick a quiet moment.
3. Stay on major version 18, or update the `postgresql-client-18` pin in the
   `Dockerfile` first: `pg_dump` aborts against a newer server.
4. Afterwards, check that the app answers, that a "Run now" backup succeeds,
   and that the `-starttls postgres` check in the security document still
   passes.

**Rolling the app back past #262 makes connectors sign in again.** An image
older than #262 cannot read the new AES-256-GCM entries in the OAuth store.
Every connector whose entry was written or read since has to register and
sign in again. Fix forward where you can. See "Rolling back past RUG-110
costs registrations" under "reef as the authorization server".

**The app image must keep OpenSSL 3.5 or later.** CI fails a pull request
whose image has an older one. If a Dependabot update of the base image fails
that step, do not merge it.

---

## Reference

**Env vars (Railway):**

| Var | Purpose |
|---|---|
| `WORKOS_AUTHKIT_DOMAIN` | AuthKit app domain (`thankful-origami-62.authkit.app`, owned by the WorkOS **Production** environment); auth refuses to boot without it |
| `WORKOS_CLIENT_ID` | Client id of the "Reef Web" **Connect OAuth application** (browser login only; the MCP path never reads it). Not the environment/default application client id — that one gets `application_not_found` |
| `REEF_SESSION_SECRET` | 64-char hex; seals the browser session + OAuth state cookies |
| `REEF_BASE_URL` | Public root URL, no path; drives advertised resource URL + token audience |
| `WORKOS_MCP_CLIENT_ID` / `WORKOS_MCP_CLIENT_SECRET` | The "Reef MCP" Connect app (NOT "Reef Web"). Setting either selects the OAuth-proxy branch: reef becomes the authorization server. Unset both to roll back to AuthKit-as-AS |
| `REEF_JWT_SIGNING_KEY` | 64-char hex (generate like `REEF_SESSION_SECRET`). Signs reef-issued JWTs and keys the OAuth store's encryption. Rotating it = every connector re-registers |
| `REEF_OAUTH_STORE_DIR` | OAuth state directory; must live on the volume (`/data/oauth`) or every deploy wipes every connector registration |
| `REEF_ALLOWED_CLIENT_REDIRECTS` | Optional comma-separated redirect-URI patterns; default allows Claude, ChatGPT, and loopback CLIs |
| `DATABASE_URL` | The **constrained** `reef_app` role — no DDL, subject to RLS. Do not point this back at Railway's injected `${{Postgres.DATABASE_URL}}`: that is the superuser, and it turns every policy off |
| `REEF_MIGRATION_DATABASE_URL` | The admin role. Used by `scripts/migrate.py` for DDL on boot, and by the backup cron for `pg_dump`. Never read by the server — and since the `env -u` scrub in the Dockerfile CMD, not even *present* in the server's environment: the boot shell execs the server through `env -u`, so after migration finishes no process in the container holds this credential (`/proc/*/environ` included). The variable still lives on the Railway service — that is what re-arms the next boot and what the restore runbook reads via the control plane |
| `REEF_S3_ENDPOINT` / `REEF_S3_BUCKET` / `REEF_S3_ACCESS_KEY` / `REEF_S3_SECRET_KEY` | R2 for images + backups |
| `REEF_OPEN_SEATS` / `REEF_OPEN_UNTIL` / `REEF_OPEN_COHORT` / `REEF_OPEN_PER_HOUR` | All four admission controls must be explicitly approved and configured; defaults remain closed. Apply opening or closing configuration through restart on every instance. See [Bounded personal signup](self-serve-signup.md) and "Opening the door for the launch". |
| `LOGFIRE_TOKEN` | Write token for the `wouterdurnez/reef` Logfire project (EU instance). **Optional** — unset means telemetry is inert, and a missing token can never fail a request or stop the server booting |
| `LOGFIRE_BASE_URL` | Only if the Logfire instance moves. Defaults to `https://logfire-eu.pydantic.dev`; the SDK's own default is the US instance, which is the wrong one for this project |
| `REEF_GLAMA_MAINTAINER_EMAIL` | Email on the Glama account that owns the directory listing, served at `/.well-known/glama.json`. **Optional** — unset means that route 404s and the listing stays unclaimed. See "Why Glama says unhealthy" below |
| `PORT` | Set by Railway; presence = HTTP mode = auth required |

**Every setting.** All of reef's own settings live in
`src/reef/config.py`, grouped by what they are for. Variables owned by
the platform or a library are read where they are used: `DATABASE_URL`
and `PORT` from Railway, `LOGFIRE_TOKEN` and `LOGFIRE_BASE_URL` by the
telemetry setup, and the `RAILWAY_*` names. Each has a default; set a variable only where a
deployment needs something else. The table below is generated from that
file: after changing a setting, run `just settings-table`. A test fails
when the table is out of date. A setting may change behaviour or cost.
What would weaken a guarantee, or needs a migration to change, stays a
constant in its module.

Four settings were renamed with the engram rename (20 November 2026):
`REEF_ENGRAM_MAX_CHARS`, `REEF_RERANK_MIN_ENGRAMS`,
`REEF_EMBEDDING_ENGRAM_SECONDS` and `REEF_EMBEDDING_ENGRAM_CHARS`. The old names
`REEF_PAGE_MAX_CHARS`, `REEF_RERANK_MIN_PAGES`, `REEF_EMBEDDING_PAGE_SECONDS`
and `REEF_EMBEDDING_PAGE_CHARS` are still read; when both
are set, the new one wins. Rename them in the deployment when convenient.

<!-- settings:start -->
| Group | Variable | Default | What it does |
|---|---|---|---|
| database | `REEF_DATABASE_URL` | `postgresql://reef:reef@localhost:5433/reef` | The database, when Railway's DATABASE_URL is not set. |
| database | `REEF_TEST_DATABASE_URL` | `postgresql://reef:reef@localhost:5433/reef_test` | The database the test suite empties and fills. |
| database | `REEF_MIGRATION_DATABASE_URL` | (none) | A role that may change the schema. Empty: the app's own role. See Settings.migration_dsn. |
| engrams | `REEF_ENGRAM_MAX_CHARS` | `200000` | The longest engram, in characters. |
| index | `REEF_INDEX_BUDGET_CHARS` | `16000` | The index character budget, excluding protocol and persona. |
| files | `REEF_S3_ENDPOINT` | (none) | The S3-compatible bucket's address. |
| files | `REEF_S3_BUCKET` | (none) | The bucket's name. |
| files | `REEF_S3_ACCESS_KEY` | (none) | The bucket's access key. Secret. |
| files | `REEF_S3_SECRET_KEY` | (none) | The bucket's secret key. Secret. |
| files | `REEF_FILE_MAX_BYTES` | `100000000` | The largest file that may be stored. |
| files | `REEF_SIGNED_URL_TTL_SECONDS` | `300` | How long a link to a stored file works. |
| jumpstart | `REEF_JUMPSTART` | `0` | Show personal Jumpstart drops and enable their one-time allowances. |
| jumpstart | `REEF_JUMPSTART_MAX_FILES` | `50` | Maximum files declared in one Jumpstart drop. |
| web | `REEF_BASE_URL` | (none) | Where this reef is reached, without a trailing slash. |
| web | `REEF_VIEW_ORIGIN` | (none) | The separate artifact viewer origin, such as https://view.reefwith.me. Empty: show source only. |
| web | `REEF_SESSION_SECRET` | (none) | Seals the web app's session cookie. Secret. |
| web | `REEF_STATIC_DIR` | `frontend/dist` | The built web app. |
| web | `REEF_SITE_DIR` | `site` | The public pages. |
| web | `REEF_GLAMA_MAINTAINER_EMAIL` | (none) | Claims this deployment's Glama listing at /.well-known/glama.json. Unset: the route answers 404, the honest answer for a deployment nobody has claimed. |
| door | `REEF_OPEN_SEATS` | `0` | How many people may still come in. |
| door | `REEF_OPEN_UNTIL` | (none) | When the door closes, as an ISO date. |
| door | `REEF_OPEN_COHORT` | (none) | Exact verified emails, comma-separated; * explicitly allows all. |
| door | `REEF_OPEN_PER_HOUR` | `0` | Maximum new personal accounts in a rolling hour; 0 closes. |
| workload | `REEF_WORKLOAD_ENABLED` | `0` | Enable shared foreground budgets for existing public-account principals; defaults off. |
| workload | `REEF_WORKLOAD_PERSON_MINUTE` | `20` | Public requests per person per rolling minute. |
| workload | `REEF_WORKLOAD_TOTAL_MINUTE` | `120` | Public requests across all principals per rolling minute. |
| workload | `REEF_WORKLOAD_PERSON_DAY` | `500` | Public requests per person per UTC day. |
| workload | `REEF_WORKLOAD_TOTAL_DAY` | `3000` | Public requests across all principals per UTC day. |
| workload | `REEF_WORKLOAD_PERSON_ACTIVE` | `2` | Active foreground operations per public principal. |
| workload | `REEF_WORKLOAD_TOTAL_ACTIVE` | `8` | Active foreground operations across public principals. |
| workload | `REEF_WORKLOAD_PERSON_UPLOADS` | `1` | Active raw upload operations per public principal. |
| workload | `REEF_WORKLOAD_TOTAL_UPLOADS` | `2` | Active raw upload operations across public principals. |
| workload | `REEF_WORKLOAD_PERSON_BYTES` | `5000000000` | Raw upload bytes per public principal per rolling 14 days; deletion does not refund. |
| workload | `REEF_WORKLOAD_TOTAL_BYTES` | `60000000000` | Raw upload bytes across public principals per rolling 14 days, including deleted accounts. |
| workload | `REEF_WORKLOAD_TOTAL_DAY_BYTES` | `10000000000` | Raw upload bytes across public principals per UTC day. |
| workload | `REEF_WORKLOAD_SECONDS` | `120` | Foreground deadline in seconds; lease expiry adds 30 seconds for cleanup. |
| workload | `REEF_WORKLOAD_PERSON_EXPORTS` | `2` | Public export starts per person per UTC day, independent of ordinary work. |
| workload | `REEF_WORKLOAD_TOTAL_EXPORTS` | `12` | Public aggregate export starts per UTC day. |
| workload | `REEF_WORKLOAD_PERSON_EXPORT_ACTIVE` | `1` | Active exports per public principal. |
| workload | `REEF_WORKLOAD_TOTAL_EXPORT_ACTIVE` | `2` | Active exports across public principals. |
| workload | `REEF_WORKLOAD_PERSON_STATUS_MINUTE` | `120` | Bounded authenticated status/bootstrap requests per person per rolling minute. |
| workload | `REEF_WORKLOAD_TOTAL_STATUS_MINUTE` | `600` | Bounded public status/bootstrap requests per rolling minute; no daily status counter. |
| workload | `REEF_WORKLOAD_PERSON_STATUS_ACTIVE` | `8` | Active bounded status/bootstrap requests per public principal. |
| workload | `REEF_WORKLOAD_TOTAL_STATUS_ACTIVE` | `32` | Active bounded status/bootstrap requests across public principals. |
| auth | `WORKOS_CLIENT_ID` | (none) | WorkOS sign-in. |
| auth | `WORKOS_AUTHKIT_DOMAIN` | (none) | The WorkOS AuthKit domain. |
| auth | `WORKOS_MCP_CLIENT_ID` | (none) | The WorkOS client assistants sign in through. |
| auth | `WORKOS_MCP_CLIENT_SECRET` | (none) | Its secret. Secret. |
| auth | `REEF_JWT_SIGNING_KEY` | (none) | Signs reef-issued tokens and keys the OAuth store's encryption. Secret. Explicit, never derived from the WorkOS client secret: a rotation of that would silently invalidate every token. |
| auth | `REEF_OAUTH_STORE_DIR` | (none) | Where OAuth state lives. Production: the volume. |
| auth | `REEF_ALLOWED_CLIENT_REDIRECTS` | (none) | Comma-separated redirect patterns assistants may register. Empty: the default allowlist in reef.server. |
| dev | `REEF_DEV_INSECURE` | `0` | Admit an HTTP connection without a token, as the dev person. On only when set to exactly 1. |
| dev | `REEF_DEV_PRINCIPAL_EMAIL` | (none) | Who a connection without a token is, in development. |
| worker | `REEF_WORKER_POLL_SECONDS` | `5` | How long it waits before looking again when idle. |
| search | `REEF_SEARCH_PRIMING` | `0` | Default for session priming; each account can override it in Memory settings. |
| search | `REEF_SEARCH_SPREADING` | `0` | Default for linked-match spreading; each account can override it in Memory settings. |
| search | `REEF_SEARCH_ACTIVATION` | `0` | Let the reader's own recent and frequent use of an engram, file or artifact lift it a little in their searches. A server switch, with no choice per account. Not measured (RUG-155). |
| search | `REEF_SEARCH_PARTS` | `0` | Enable bounded engram part refs in recall and open; a server-only switch, off by default (RUG-158). |
| search | `REEF_SEARCH_CODES_FIRST` | `1` | Default for typed codes first; each account can override it in Memory settings. A word hit that holds a code typed in the question keeps its word place in the merge. On since 2 December 2026 (RUG-104). |
| search | `REEF_SEARCH_PRIMING_LIFT` | `0.3` | The largest lift from earlier results, starting at 0.3 until the test sets decide. |
| search | `REEF_SEARCH_SPREADING_LIFT` | `0.3` | The largest lift from links, starting at 0.3 until the test sets decide. |
| search | `REEF_SEARCH_ACTIVATION_LIFT` | `0.3` | The largest lift from the reader's own use. Not measured. |
| search | `REEF_SEARCH_LOG` | `0` | Log searches for 90 days. Off unless switched on: the privacy page promises that people are told first. |
| search | `REEF_SEARCH_MAX_RESULTS` | `50` | The most results one search returns. |
| search | `REEF_SEARCH_FUSION_DEPTH` | `50` | How many results of each ranking take part in the fusion. |
| search | `REEF_SEARCH_RRF_K` | `10` | Measured. The constant of reciprocal rank fusion: the smaller, the more a high place in one ranking counts against standing in both. |
| search | `REEF_SEARCH_SEMANTIC_WEIGHT` | `2` | Measured. How much a place in the meaning ranking counts, against 1 for a place in the keyword ranking. |
| search | `REEF_SEARCH_FILES_IN_FIVE` | `3` | With reading on, the most files among every five results. 5 is no limit. |
| search | `REEF_SEARCH_SURE_WORDS` | `3` | Measured. The longest query in which an engram holding every word keeps its keyword place in the fusion. |
| embedding | `REEF_EMBEDDING_URL` | (none) | Where the embedding service is. Empty: none, nothing is embedded or queued. Engram text goes there, so it must be a service this deployment runs itself, on a private network. |
| embedding | `REEF_EMBEDDING_MODEL` | `embeddinggemma:300m` | Which model it serves. Stored with every vector: a change of model re-embeds everything. Must match on app and worker. |
| embedding | `REEF_EMBEDDING_DAILY_CAP` | `2000` | The most pieces embedded for one person in one day. |
| embedding | `REEF_EMBEDDING_DELAY_SECONDS` | `120` | How long after a save an engram is embedded, so five edits embed once. |
| embedding | `REEF_EMBEDDING_SECONDS` | `2` | How long a search waits for its query's vector, then uses keywords. |
| embedding | `REEF_EMBEDDING_BATCH` | `16` | How many pieces go in one request. |
| embedding | `REEF_EMBEDDING_ENGRAM_SECONDS` | `300` | The longest one engram's embedding may take. The job holds a connection. |
| embedding | `REEF_EMBEDDING_CAP_RETRY_SECONDS` | `21600` | How long an engram waits when the cap is reached. |
| embedding | `REEF_EMBEDDING_FAILURE_RETRY_SECONDS` | `1800` | How long an engram waits after a failure. |
| embedding | `REEF_EMBEDDING_QUESTION_CHARS` | `500` | How much of a query is embedded, in characters. |
| embedding | `REEF_EMBEDDING_REST_AFTER_FAILURES` | `3` | Failures in a row before searches leave the service alone. |
| embedding | `REEF_EMBEDDING_REST_SECONDS` | `60` | How long they leave it alone. |
| embedding | `REEF_EMBEDDING_PIECE_MIN_CHARS` | `200` | Measured. A section shorter than this joins the one before it. A change reaches an engram when it is next saved. Same value on app and worker. |
| embedding | `REEF_EMBEDDING_PIECE_MAX_CHARS` | `2000` | Measured. A section longer than this is cut. A change reaches an engram when it is next saved. Same value on app and worker. |
| embedding | `REEF_EMBEDDING_ENGRAM_CHARS` | `8000` | How much of a long engram the whole-engram piece holds. A change reaches an engram when it is next saved. Same value on app and worker. |
| rerank | `REEF_RERANK_URL` | (none) | Where the reranker is. Empty: none. The query and passages of engrams the person can read go there, so it must be a service this deployment runs itself. |
| rerank | `REEF_RERANK_MODEL` | `BAAI/bge-reranker-v2-m3` | Which model it serves. |
| rerank | `REEF_RERANK_ENABLED` | `1` | The off switch. On: the reranker runs when there is one. |
| rerank | `REEF_RERANK_CANDIDATES` | `15` | Measured. How many of the first results are read again. |
| rerank | `REEF_RERANK_PASSAGES` | `2` | Measured. How many pieces of each engram are read. |
| rerank | `REEF_RERANK_SECONDS` | `3` | How long a search waits for it, then keeps its order. |
| rerank | `REEF_RERANK_QUERY_CHARS` | `500` | How much of the query is sent. |
| rerank | `REEF_RERANK_PASSAGE_CHARS` | `2000` | How much of one passage is sent, in characters. |
| rerank | `REEF_RERANK_REST_AFTER_FAILURES` | `3` | Failures in a row before searches leave the service alone. |
| rerank | `REEF_RERANK_REST_SECONDS` | `60` | How long they leave it alone. |
| rerank | `REEF_RERANK_MIN_ENGRAMS` | `1000` | Rerank only a search over at least this many engrams. A small memory is found well without it and skips its wait. 0 reranks every search. |
| usage | `REEF_USAGE_DECAY` | `0.5` | How fast a use fades. 0.5 is the value ACT-R has used. |
| usage | `REEF_USAGE_WINDOW` | `50` | How many of an engram's most recent uses count. |
| usage | `REEF_USAGE_MIN_AGE_HOURS` | `0.01667` | The youngest a use is treated as, so none dominates. |
| usage | `REEF_USAGE_REFRESH_DELAY_SECONDS` | `300` | How long after a use the refresh runs, once per busy session. |
| calls | `REEF_CALL_SHARED_REUSE` | `0` | Measure explicit shared-note reuse when call log and onboarding measurement are enabled. |
| calls | `REEF_CALL_ONBOARDING` | `0` | Measure signup milestones when the call log is enabled. |
| calls | `REEF_CALL_LOG` | `0` | Log each call for 90 days; new MCP/upload reasons are discarded. Off unless switched on: the privacy page promises that people are told first. |
| reading | `REEF_FILE_TEXT` | `0` | Read the text inside stored files and search it. Off unless switched on: with it off, files are found by name and description only. Same value on app and worker. |
| reading | `REEF_FILE_TEXT_DPI` | `200` | How finely a scanned page is rendered before it is read. |
| reading | `REEF_FILE_TEXT_LANGUAGES` | `nld+fra+eng` | The languages Tesseract reads a scan in, joined by +. |
| reading | `REEF_FILE_TEXT_PARALLEL_PAGES` | `4` | How many pages the worker reads at the same time. |
| reading | `REEF_FILE_TEXT_PAGES_PER_FILE` | `200` | The most pages read of one file. The rest is not read. |
| reading | `REEF_FILE_TEXT_PAGES_PER_JOB` | `10` | How many pages one job reads. A text format is read whole. |
| reading | `REEF_FILE_TEXT_PAGE_SECONDS` | `60` | The longest one page may take to read. A text format gets this time for the whole file. |
| reading | `REEF_FILE_TEXT_PAGE_CHARS` | `20000` | The most text kept of one page, in characters. A text format is cut into pages no longer than this. |
| reading | `REEF_FILE_TEXT_DAILY_PAGES` | `2000` | The most pages read for one person in one day. |
| reading | `REEF_FILE_TEXT_RETRY_SECONDS` | `21600` | How long a file waits when its person's daily pages are spent. |
| reading | `REEF_FILE_TEXT_MEMORY_MB` | `1024` | The most memory the process reading one file may use, in MB. |
| dream | `REEF_DREAM_ENABLED` | `0` | Allow checked dream changes. Off by default. |
| dream | `REEF_DREAM_TIME` | `0` | Bring expired plans up to date. |
| dream | `REEF_DREAM_GATHER` | `0` | Add source-linked topic overviews. |
| dream | `REEF_DREAM_OUTSIDE_MODEL` | `0` | Allow dreaming to use an outside AI provider, with the space owner's consent too. |
| dream | `REEF_DREAM_MODEL` | `gemini-4-hydrogen` | Gemini model used for dream rewrites. |
| dream | `REEF_DREAM_THINKING` | `LOW` | Gemini thinking level for dream decisions: LOW or HIGH. |
| dream | `REEF_DREAM_TIMEOUT_SECONDS` | `30` | Timeout for one outside model request. |
| dream | `REEF_DREAM_RETRIES` | `2` | Retries after a temporary model failure. |
| dream | `REEF_DREAM_MAX_OUTPUT_TOKENS` | `4096` | Most output tokens per rewrite. |
| dream | `REEF_DREAM_COST_CAP_USD` | `1` | Maximum estimated cost in dollars per space dream, including uncertain requests. |
| dream | `REEF_DREAM_INPUT_USD_PER_MILLION` | `1.5` | Input token price used for the dream cost ceiling; set at or above the chosen model's price. |
| dream | `REEF_DREAM_OUTPUT_USD_PER_MILLION` | `7.5` | Output token price used for the dream cost ceiling; set at or above the chosen model's price. |
| dream | `REEF_DREAM_DAILY_COST_CAP_USD` | `1` | Maximum estimated dream spend per person per UTC day, across all spaces and retries. |
| dream | `REEF_DREAM_EVAL_TODAY` | (none) | Frozen YYYY-MM-DD date read only by the measuring runner. Workers always use the real date. |
| dream | `REEF_DREAM_DELAY_SECONDS` | `3600` | Wait after activity before a queued time dream runs. |
| dream | `REEF_DREAM_MAX_ACTIONS` | `200` | Most changes per space per dream. |
| dream | `REEF_DREAM_MAX_REQUESTS` | `60` | Most notes sent to the outside model per space dream; the rest wait for the next dream. |
| dream | `REEF_DREAM_GATHER_SMALL_CAP` | `21` | Most gather actions below 200 search and use pairs. |
| dream | `REEF_DREAM_SMALL_CAP` | `10` | Most rewrites below 200 search and use pairs. |
<!-- settings:end -->

**Escape hatches, in order of severity:**

- AuthKit misbehaves with Claude's DCR → `GoogleProvider` fallback documented
  in `spike/NOTES.md` (needs a Google Cloud OAuth app).
- Connectors unusable on her tier/mobile → surface decision reopens (PWA);
  store and tools unaffected.
- Reef dies someday → `python -m reef.export` renders every space back to
  portable markdown; plus the R2 dumps; plus Railway managed backups.

**Where things live:** code+plan on `diepzee/reef`, `main` (the `build-v1` and
`piccolo-port` branches are merged); knowledge design in
`mark/meta/architecture.md` (branch `forest-leech`); build audit trail in
`.worktrees/build/.superpowers/sdd/2026-08-05-rif-v1/progress.md`.

**Public URLs:** marketing page at `https://reefwith.me/`, the app at
`/app`, MCP at `/mcp`. The `rif-app-production.up.railway.app` hostname was
removed on 13 Dec 2026 (RUG-110): `reefwith.me` is the only public address —
see "Custom domain".

**How it deploys:** merging to `main` auto-deploys production (Railway,
dashboard setting, no CI). `railway up` is the manual override. See
"Phase 3 → How deploys actually happen".

## Renaming the database roles

Done in production on 23 December 2026 (RUG-209). The app logs in as
`reef_app`, the helper functions belong to `reef_authz`, and no `rif` role is
left. The code and new migrations name only the `reef` roles. The steps and the
way back are in the history of this file, before 28 December 2026.

Two places still know the old names, on purpose:

- Migrations up to 23 December 2026 grant to both. They are history and do
  nothing for a role that does not exist.
- The restore drill accepts dumps that grant to `rif_app`. The last of those is
  deleted by 7 February 2027.

A local cluster from before the rename gets its new roles from `just db-roles`.

## Publishing the MCP registry record

`server.json` is reef's entry in the official MCP registry — the listing a
stranger's client resolves `me.reefwith/reef` through. Editing the file
changes nothing on its own; the registry only learns about it when the
record is republished, signed with the key that proves the `me.reefwith`
namespace belongs to this deployment.

The namespace is verified by DNS: a TXT record on the `reefwith.me` apex
carries the public half, and `~/.config/reef/mcp-registry-ed25519.pem` holds
the private half. That file is the whole authority — anyone with it can
repoint reef's registry entry at any server they like.

```bash
mcp-publisher login dns --domain reefwith.me \
  --private-key "$(openssl pkey -in ~/.config/reef/mcp-registry-ed25519.pem \
    -outform DER | tail -c 32 | xxd -p -c 64)"
mcp-publisher publish
```

The command substitution matters. `mcp-publisher` takes the key as a
flag, so pasting the hex literal would leave the signing key in shell
history; substituting it means the literal is never typed. It is still
visible in the process list for the moment the command runs, which is the
best this tool allows — run it somewhere you would be willing to run
`ssh-add`.

Two things worth checking afterwards, because a stale record looks
identical to a fresh one:

```bash
curl -sS "https://registry.modelcontextprotocol.io/v0/servers?search=me.reefwith"
```

The `repository.url` should name the current repository, and `version`
should match the release. That version is stamped by
`scripts/stamp_version.py` along with every other manifest — it sat at
0.1.0 while the server reached 0.6.0, because nothing stamped it, and the
registry is precisely the listing that tells a stranger which version they
are connecting to.


### Gather dream (dark)

`dream_gather` uses the ordinary recorded-use queue and delay, one owned,
consenting space at a time. The space must have exactly one member, its owner.
`REEF_DREAM_GATHER`, `REEF_DREAM_ENABLED` and `REEF_DREAM_OUTSIDE_MODEL` stay off.
Existing vectors propose 3–10-source topics; no discovery model or new embedding
is used. The writer judges each topic independently, at most eight requests per
space. A declined or dropped topic waits for a source change. Cap-skipped topics
remain eligible. The default gather small-memory cap is 21 actions; the time
job's cap is unchanged.

Inspect numeric `gather:<reason>:<count>` and exception-class/reason entries in
the dream journal. Service errors fail the run without undoing other topics
already committed. No exception content is logged. Empty work creates no header.
The separate `gather_provenance` table stores source and statement evidence under
space row security; freshness checks read versions, not source bodies. Deleted,
undone and human-edited topics remain suppressed. A maintainer can review a
request to restore one; there is no automatic reset or user command yet.

The migration creates only a small table and its indexes/policies. It leaves
the engram and revision schemas unchanged and takes no exclusive lock on them.
Rollback drops provenance and suppression history while retaining text; keep the
job off. For a local dedicated database that ran the earlier unmerged column
migration, reverse that old migration before applying this replacement. Details
and limits are in [memory/dreaming.md](memory/dreaming.md).

### Edit and export an artifact

The app saves all seven kinds through
`PUT /api/artifacts/<space>/<id>` with `expected_version`, `title`,
`description` and `source`. It keeps the kind and checks writer rights and the
personal-copy guard again. A stale save returns 409. The response holds those
editable fields, the kind, the new version and its UTC date. Received edit
shares use the same body at `PUT /api/shared/<share id>`.

`slides` is Markdown with `---` on its own line between slides. `sheet` is CSV:
formulas stay as written, never as calculated results. Both work with the
existing keep, correct, open, search and sharing tools.

Members download `GET /api/artifacts/<space>/<id>/export?format=<format>`;
`version` may name an earlier version. Named recipients use
`GET /api/shared/<share id>/export?format=<format>`, which always checks and
exports their covered version. Link visitors have no export route.

| Kind | Export formats |
| --- | --- |
| markdown | docx, pdf, source |
| slides | pptx, pdf, source |
| sheet | xlsx, csv, source |
| html, svg, mermaid, react | source |

Every download is an attachment with `no-store` and `nosniff`. `source` is
unchanged UTF-8 in a `.txt` file, including for a sheet. Account exports keep
slides as `.md` and sheets as `.txt`, also unchanged. This avoids opening a
source CSV as an active spreadsheet by accident.

CSV exports keep plain numbers such as `-5`, `+5`, `1e3` and `10%` unchanged.
Other cells whose first meaningful character is `=`, `+`, `-` or `@` get an
apostrophe. This makes formulas inert text in CSV; use XLSX for formulas,
or source for the exact text. Decimal commas such as `-1,5` are text.
XLSX uses the same numeric syntax as the app. Leading-zero identifiers and
whole numbers longer than 15 digits remain text to avoid losing their value.

XLSX permits local arithmetic and every pure function supported by the app:
SUM, AVERAGE, MIN, MAX, COUNT, COUNTA, COUNTIF, SUMIF, AVERAGEIF, PRODUCT,
MEDIAN, ROUND, ROUNDUP, ROUNDDOWN, ABS, IF, IFERROR, AND, OR, NOT, MOD, INT,
SQRT, POWER, VLOOKUP, INDEX, MATCH, CONCAT, CONCATENATE, LEFT, RIGHT, MID,
LEN, TRIM, UPPER and LOWER. CONCAT uses Excel's `_xlfn.` prefix in the file.
Quoted text and the local `#REF!` error literal are allowed. Malformed local
formulas become text; external, named or dynamic references and unsupported
functions are refused with `export_formula`.

No format fetches images or other URLs. Links and image labels become plain
text. Exports contain no macros, embedded programs or active links. PDF uses
bundled Noto Sans Regular and Bold (SIL Open Font License 1.1, about 1.1 MiB,
no system package). Latin, Greek and Cyrillic letters are embedded. Missing
glyphs appear as visible Unicode labels, for example `[U+4E2D]` or
`[U+1F600]`, so that an unsupported character never silently disappears.
The font files and their licence are in `src/reef/export_fonts/`.

Numbered lists keep their start, count, restart and indentation. Slides split
at a line containing exactly `---`, with optional spaces, outside a code
fence; empty slides are dropped. PowerPoint wraps text and continues long
blocks on extra slides, still subject to the 500-slide limit. Titles that
cannot fit two lines are refused with `export_complex`.

One export runs at a time per server process, with no waiting queue. Further
exports return 429 `export_busy` and `Retry-After: 1`; ordinary requests keep
running. The source limit is 100,000 characters, output is at most 8 MiB, and
the wall-clock limit is 19 seconds. The child has a 17-second CPU limit and a
256 MiB address-space limit on Linux. macOS does not enforce that memory
limit; tests measure peak resident memory there. Tables allow at most 10,000
cells, CSV at most 256 columns, Markdown tables at most 64 columns, Markdown
at most 20,000 tokens and 32 nesting levels, and decks at most 500 slides.
Excessive structures return `export_complex`; timeouts return 503
`export_timeout`. Unexpected failures return 503 `export_unavailable`.

The image runs the child as `exporter` (uid/gid 48272), separate from the
uploaded-file `reader`. It gets no credentials, cannot fork, and receives no
source through command-line arguments. A timeout or cancellation kills and
collects the child. No database transaction stays open while rendering.
The only added Python dependency is ReportLab; it needs no new system package.
Do not enable its optional URL/image handling in these writers.

### Artifact comments

Apply the comment migration after the sharing and artifact-kind migrations.
It adds `artifact_comments` and captures `comment_from_version` on every new
share under the artifact lock. Existing following shares start at the version
current when the migration runs. Earlier threads stay hidden from them.
Rollback removes comments and their history; it retains artifacts and shares.

Members read all threads. Writers add, reply, resolve and reopen; read-only
members only read. Live named comment/edit/contribute recipients use the narrow comment
routes. A fixed share sees only its version; a following share keeps threads
from its initial version onward. Replies keep the thread version. Revocation,
expiry, blocking or loss of the maker's writer rights closes access on the
next request. Links and named view recipients get no comments.

Every reader sees a commenter's display name, up to 200 characters. Named
recipients see no e-mail address, person id, resolver name or silent member
name. Members also see the captured share address for an outsider and who
last resolved or reopened the thread. Names and comments are untrusted text.
The confirmation for a comment/edit/contribute share discloses that names will be shown.
Deleting an account keeps the discussion with its author and address cleared;
the app shows “Someone who left”. Deleting its artifact or space removes it.

The database limits each artifact to 1,000 open comments, including replies,
and 5,000 total. Each person may add 60 per artifact per hour. Text and quotes
are limited to 2,000 characters; a quote must occur exactly in its version.
Lists return 100 rows and a continuation. A cap refusal gives its reason in
`detail`; the hourly refusal returns 429 with `Retry-After: 3600`. Resolving
frees open slots; reopening checks that cap again. It does not reset other caps.

`comment_artifact` handles add, list, resolve and reopen. Explicit `open`
includes at most 100 open comments, a notice that they are data and a count
of those left out. Nothing from comments enters `load_index`, recall, search,
embeddings or dreams. The personal-engram copy guard checks both text and
quotes. Comment text and free-form reasons stay out of call logs and failure
telemetry. Unexpected faults use `tool_failed`, with route and error class.

Account JSON exports include `artifact_comments`; full exports put member
threads in `data/artifact-comments.json` and eligible received threads in
`data/shared-artifacts.json`. Both include resolved threads. Artifact-format
downloads still export source only. The share-management response includes
`may_write` separately from `may_share`: an operator sharing block does not
remove a member's ability to edit or comment.

### Saved artifact data

Apply the artifact-data migration after comments. Only html and react versions
may set `keeps_data`. Replacing, correcting and hand editing preserve it when
omitted; undo restores the chosen version's flag. A shared editor cannot change
it. Switching it off keeps the saved data and grants, but closes every data call.

The viewer uses `/frame/data`, without outside library hosts. A version by
another person requires consent before any personal or shared read or write.
Every author through the version in use must be accepted, even after a typo fix,
undo or shared edit. Fixed shares check only through their covered version.
Allow accepts them together. Unknown-author consent at version N covers unknown
versions through N. Deleting an author clears earlier unknown-author consents
in the same transaction, with artifact locks taken in id order.

Member metadata lists unaccepted names in `authors`; named recipients get null.
When saving is off but the reader has data or consent, or can erase shared data,
`consent: off` keeps the controls visible. Erase and Stop allowing need live
access but no consent, even with data off.

A named `contribute` grant allows comments and shared-data changes, but cannot
edit the source. It follows current and later versions. New contribute grants
require data enabled; existing grants keep comment access while data is off.
A link never exposes saved data unless `shows_data` was explicitly selected.
The confirmation names that exposure. Link data is one read-only shared snapshot,
with its own process budget of 60 requests per minute. It uses no session.

Each personal or shared bucket allows 1,000 keys and 5,000,000 UTF-8 bytes,
including keys; one value allows 100,000 UTF-8 bytes. The database locks the
artifact before checking consent, version, rights and bucket limits. Signed-in
people have 300 get/set/delete/list calls per minute across artifacts, refusals
included. Consent and erasing are exempt. Requests that hit the budget get 429
and Retry-After; these limits do not consume app, MCP or link-opening budgets.

Keys and values are never logged or sent to memory tools. Unexpected route
failures report only the route and exception class. Account JSON exports include
`artifact_data`; full exports use `data/artifact-data.json`. They include personal
data even after access ends, plus shared data of current spaces. Account deletion
removes personal data and consents; shared values keep no writer identity.
Artifact deletion cascades to its data. Test-account reset clears personal data,
consents and counters everywhere. Rolling back this migration discards saved data
and consent, and stops contribute grants before removing that level.


### Shared-folder migration (RUG-219)

Migration `2026-12-29T16:00:00:000000` copies existing file/artifact filing to
`items.folder_id` and installs bidirectional compatibility triggers. It locks
the content tables and shared items, with a five-second lock timeout. If a
busy writer causes a timeout or deadlock, the transaction changes nothing;
retry after the writer finishes. Row security is lifted only for the table
owner during the copy, inside that locked transaction, then restored.

An application rollback can use the new schema: old folder columns continue
to work. A schema rollback preserves file/artifact filing in those columns,
but deliberately refuses while any engram is filed, to prevent losing its
folder. Prefer application rollback. Before a necessary schema rollback,
export the filing plan and explicitly unfile the engrams; keep that plan to
restore their filing after reapplying the migration. Do not remove the guard.


## User-directed MCP guidance and reason minimization (proposed)

This change takes effect only after its approved release is deployed; a PR
or passing local test is not a production receipt. Keep the matching privacy
page in the same deployment. Verify exact installed commit and a fresh
`tools/list`: all 20 tools remain, `reason` is absent, effect hints and all
other input/output fields are unchanged. A cached client may send `reason`;
it is ignored before validation, including null or malformed legacy values.
Do not read private logs to verify: use synthetic local regression receipts
or an explicitly authorized test account. Audit method/outcome/timing and
staged confirmation behavior remain. Historical rows are not rewritten or
erased; the existing hourly 90-day purge continues. Search-query logging
and internal method call contracts are unchanged. The binary CLI fallback
at `POST /api/uploads/{space}` also accepts but discards a legacy reason
without retaining it in request state or audit rows; file handling and
permissions are unchanged. The CLI flag remains accepted for compatibility.

Initialization and returned protocol are now a functional tool guide, not
an automatic conversation-start or persona-following instruction. No request
to import built-in assistant memory, interview/profile users, catch up
unprompted or proactively write conversation facts remains. Requested
notes/files/preferences, retrieval, sharing and confirmations remain.
This changes the default guidance for **every MCP client**: assistants may
remember less without being asked. Owner review of this product tradeoff is
required before merge/deployment; tests do not establish model behavior or
provider acceptance.

The `operating_protocol` response key and protocol search ID are unchanged.
The search title becomes “Reef tool guide and saved preferences”. Saved
personas are labelled as user data. Only a byte-identical match to either known old default
interview stub is omitted from the combined guide returned by load_index
and protocol fetch; its stored engram/history remains readable. New spaces
get a neutral stub. Custom bodies (even near matches) are returned unchanged
with a data label; no migration or deletion is performed.

After an approved deployment, the smallest authorized real-Claude follow-up
uses the three saved listing prompts (save the synthetic lantern fact,
find/open its exact source, correct/open it), plus one relevant personal
question and one unrelated question. Check that the latter neither calls
nor writes to Reef, and verify exact saved references for the former.
Restore only owned fixtures and the approved test connection afterwards.
Do not use the usual account or reconnect it without explicit authorization.
The original all-20 real-Claude result predates this schema/text change;
report the repeated Inspector result and this follow-up separately. No
policy checkbox, legal warranty or provider submission follows from tests.

Bundled CLI guidance and the explicit recall command now use the same
user-directed semantics. Existing user-configured SessionStart hooks still
run unchanged: they may load the index automatically, but returned content
is labelled as data. This release neither edits installed client settings
nor disables hooks. Refresh installed skills through the normal update path;
old copied instructions are not remotely removed. Python CLI help no longer
asks for a logging reason; named commands and passthrough remain compatible.

The privacy notice and behavior ship together in the app image. Before
merging, root must ensure both notice dates equal the actual merge/deployment
day (currently 2 January 2027). If approval slips to another day, correct
both dates before merge; no later copy-edit step precedes automatic rollout.
Verify the merged commit after deployment; if rollout fails or lands on a
later day, reconcile the date in the next release. The public
docs, preference confirmation and optional Connect paste text use the same
user-data framing. Existing opt-in automatic index loading remains available.
The two suppressed templates are verified at 2371f10d^ and 2371f10d; only
exact complete bodies are matched, never user-edited variations.
