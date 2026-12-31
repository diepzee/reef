# Shared public-account work allowances

RUG-248 adds optional application-side admission across instances, including requests reaching the origin directly. It does not open signup. `REEF_WORKLOAD_ENABLED` defaults to `false`; deploying this migration leaves existing behavior unchanged. Applicability comes from the authenticated person's stored `joined_open_door` flag, not a cohort header, space owner, test flag or forwarded IP.

## Proposed settings, not measured throughput

All quantities are decimal. These are starting operating policy for the proposed small public intake, not a dollar ceiling.

| Setting suffix (prefix `REEF_WORKLOAD_`) | Proposed value |
| --- | ---: |
| ENABLED | true only after reviewed activation |
| PERSON_MINUTE / TOTAL_MINUTE | 20 / 120 |
| PERSON_DAY / TOTAL_DAY | 500 / 3000 |
| PERSON_ACTIVE / TOTAL_ACTIVE | 2 / 8 |
| PERSON_UPLOADS / TOTAL_UPLOADS | 1 / 2 |
| PERSON_BYTES / TOTAL_BYTES | 5000000000 / 60000000000 |
| TOTAL_DAY_BYTES | 10000000000 |
| PERSON_STATUS_MINUTE / TOTAL_STATUS_MINUTE | 120 / 600 |
| PERSON_STATUS_ACTIVE / TOTAL_STATUS_ACTIVE | 8 / 32 |
| PERSON_EXPORTS / TOTAL_EXPORTS | 2 / 12 |
| PERSON_EXPORT_ACTIVE / TOTAL_EXPORT_ACTIVE | 1 / 2 |
| SECONDS | 120 |

Minute windows roll; daily windows reset at UTC midnight; upload byte windows roll over 14 days. The current-storage limit (5 GB) and raw-file/transport limits remain independent. Successful and ambiguous admitted upload attempts consume turnover; deleting files or accounts never refunds the aggregate. Unknown-length bodies reserve the raw maximum before parsing. Known length is reserved before parsing and settled to actual validated bytes before storage; an ambiguous parse failure conservatively retains the reservation. Storage failures retain the attempted bytes. A new replacement upload is a new operation.

## Classification and recovery

Ordinary authenticated API handlers and MCP POST/tool calls use the ordinary allowance. The transport context follows FastMCP authentication and precedes its body parser. Nested method and attachment work reuses it; stdio tool execution receives its own reservation. Idle MCP GET/SSE does not retain active slots. MCP JSON decoding precedes knowing which file is encoded, so upload subset/bytes are checked before base64 decoding while ordinary admission bounds transport work.

Only authenticated GET `/api/me`, `/api/me/storage`, `/api/connect` and `/api/release-notes` with no query parameters use status admission. `/api/items` qualifies only with exactly one each of `space` (1–255 characters), `kind=file`, `sort=newest`, `limit=50`, `offset=0`. Duplicate, extra, different, or POST parameters take ordinary admission, preserving validation. This status listing skips thumbnail backfill; ordinary listings retain recovery, as do all default-off and non-public requests. There is no daily status counter. Home search, folder expansion, preview and content reads stay ordinary work.

Both POST export endpoints share an independent allowance for Markdown, JSON and full ZIP. Exhausting ordinary requests or uploads does not prevent an export within its own allowance. Reservation precedes parsing, archive generation and file reads. Current exports build buffered responses; generation finishes before sending the buffer. This bounds archive starts and active generation, not downloaded bytes or the number of slow clients receiving already-built buffers. Sign-out and account deletion retain existing authentication/confirmation rules and are exempt from these work limits; this does not assert an independent cost bound for deletion.

A refusal returns HTTP 429 and `Retry-After`, or an actionable MCP `rate_limited` result. Frontend GET polling observes a bounded per-route cooldown; mutations are never automatically replayed. A failed accounting dependency returns 503 before work. After a timeout, check the operation's result before retrying a write. Conservative byte refusals can require waiting until older uploads leave the 14-day window.

## Atomicity, cancellation and retention

Private PostgreSQL tables and restricted helpers serialize principal and aggregate reservations under one transaction advisory lock. Accounting commits independently of content transactions. A lease also holds a dedicated database session lock, so expiry cannot admit replacement work while the original operation is still alive. The normal deadline is 120 seconds and crash expiry adds 30 seconds. Cooperative operations are cancelled at the deadline. Blocking object-store IO and foreground search/part parsing threads cannot be killed by cancelling its Python waiter: it is drained while retaining the lease, including cleanup of ambiguous uploads. Its cancellation may therefore take longer than the configured deadline; a live session lock prevents overlapping replacement work. HTTP reservations remain through content commit/rollback. MCP tool tasks borrow the originating POST reservation; disconnect or timeout cancels and drains those participants before releasing admission, and stateful calls use their current request scope rather than initialization context. Database loss cannot guarantee that already-started remote storage stops; this remains a distributed failure limit.

The serving entry point currently does not start a DB pool. Each active operation retains one dedicated guard connection in addition to its ordinary transaction connections. Maximum admitted operations are 32 status + 8 ordinary + 2 export; these are not throughput claims, nor bounds on denied or non-public connections. Pool-hosted integration tests also exercise all 42 admitted operations with a two-connection content pool; finish/cleanup uses guard connections and cannot wait behind that pool. Operators must retain database connection headroom for authentication, denied traffic, workers and other accounts.

Counters contain operation kind, time and raw byte amount only: no email, source names, URLs, prompts, answers or document text. Person linkage is removed on account deletion; anonymous aggregate usage remains until expiry. Finished status records expire after one minute, ordinary/export counters after their UTC day and the last rolling minute, and upload counters after 14 days. Admission and hourly worker cleanup prune expired records even when enforcement is off. Live leases prevent premature pruning. No analytics switch is enabled or repurposed.

## Tests and rollout

Tests use separate database connections with real restricted roles, atomic principal/global denials, account deletion, replacement uploads, partial storage failures, rolling boundaries, cancellation and stale leases, dependency failures, exact query classification and disabled compatibility. A real local MCP client performs initialize/list/recall/open; an opt-in Playwright test drives the built frontend through Home, Add files, pending extraction polling, preview, Connect polling and a second tab against a real local backend with synthetic identity and in-memory object storage. This is not a real provider signup, external R2 test or physical-device trial.

Run the optional browser check after `cd frontend && bun install --frozen-lockfile && bun run build`:

```sh
REEF_WORKLOAD_BROWSER=1 PYTHONPATH=src uv run pytest tests/test_workload.py::test_real_browser_workload_journey
```

Set `REEF_TEST_CHROME` to an installed Chromium executable if Playwright's browser is unavailable. Use the repository's dedicated local test DB; never point tests at production. Migrations must pass forward, rollback/replay and helper grant/inventory checks before rollout. Apply reviewed values consistently to every app/worker instance; a disabled or mixed-version instance would bypass admission. Keep signup closed throughout deployment validation.

## Scope and remaining exposure

At 60 GB aggregate raw intake per rolling 14 days, one primary transfer plus one backup transfer would carry at most 120 GB of those successful generations (about $6 at $0.05/GB), under the explicit one-copy assumption. Retries, protocol overhead, backups of existing data, history, worker work, downloads and exports are additional. Up to 12 export starts/day means 168 starts in 14 days; even an illustrative 5 GB each would transfer 840 GB (about $42), and archive sizes can exceed 5 GB because of history/shared content. No total bill guarantee is made.

Worker parsing attempts/retries, backfills, retained history bytes, output/download volume, non-public accounts and continued use after intake closes remain outside this contract. The independent RUG-247 reader fix prevents successful whole-text extraction overspending the remaining page allowance; it is not an attempted-work quota. Do not silently erase history or backups to meet an estimate.

Anonymous pre-auth requests are not attributed by untrusted forwarded IPs. The verified direct-origin route bypasses the existing Cloudflare share-link rule. WorkOS published Hosted AuthKit throttles do not verify tenant email/Radar configuration; dashboard access is still required for that evidence. An operator must explicitly accept or separately address these residuals, assign spend review, and approve signup settings. The shared Railway billing limit is not a Reef-only resource budget. See [self-serve signup](self-serve-signup.md) for admission, inclusive UTC dates and closure; closing intake does not stop existing users' work.
