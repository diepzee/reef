"""Entry cohorts extend the existing private onboarding row and report."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-30T16:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "First-touch acquisition and retained onboarding cohorts"

# Frozen vocabulary: historical migrations must not import a changing allowlist.
ENTRIES = (
    "home",
    "guide-claude",
    "guide-chatgpt",
    "guide-shared-context",
    "guide-pdf",
    "example-trip",
    "compare-native-memory",
    "compare-alternative",
    "directory-claude",
    "directory-chatgpt",
    "directory-mcp",
    "invitation",
    "direct",
    "unknown",
)
ENTRY_SQL = ", ".join(f"'{entry}'" for entry in ENTRIES)

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE onboarding ADD COLUMN IF NOT EXISTS entry varchar(255) NOT NULL DEFAULT 'unknown'",
    "ALTER TABLE onboarding ADD COLUMN IF NOT EXISTS returned_recall timestamp",
    "ALTER TABLE onboarding DROP CONSTRAINT IF EXISTS onboarding_entry_allowed",
    f"ALTER TABLE onboarding ADD CONSTRAINT onboarding_entry_allowed CHECK (entry IN ({ENTRY_SQL}))",
    # The no-argument RUG-184 function stays available with identical semantics.
    f"""CREATE OR REPLACE FUNCTION public.reef_onboarding_weeks(by_entry boolean)
RETURNS TABLE(week date, entry text, complete boolean, stage text,
 starts bigint, verified_users bigint, matured_starts bigint, pending_starts bigint,
 reached bigint, denominator bigint, pct numeric, median_seconds numeric,
 evidence text, availability text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
WITH clock AS (SELECT now() AT TIME ZONE 'UTC' AS stamp),
weeks AS (
 SELECT generate_series(date_trunc('week', stamp) - interval '11 weeks',
 date_trunc('week', stamp), interval '1 week')::date AS week FROM clock
), entries AS (
 SELECT unnest(ARRAY[{ENTRY_SQL}, 'all']) AS entry
), cohort AS (
 SELECT date_trunc('week', o.started)::date AS week, o.*
 FROM public.onboarding o, clock
 WHERE o.started >= date_trunc('week', clock.stamp) - interval '11 weeks'
 AND o.started <= clock.stamp
 AND NOT EXISTS (SELECT 1 FROM public.test_accounts t WHERE t.person_id = o.person_id)
)
SELECT w.week, e.entry, clock.stamp >= w.week + interval '21 days', m.stage,
 count(o.id), count(o.verified),
 count(o.id) FILTER (WHERE o.started + interval '14 days' <= clock.stamp),
 count(o.id) FILTER (WHERE o.started + interval '14 days' > clock.stamp),
 CASE WHEN m.availability = 'available' THEN count(m.stamp) END,
 CASE WHEN m.availability = 'available' THEN count(o.id) END,
 CASE WHEN m.availability = 'available' THEN round(100.0 * count(m.stamp) / nullif(count(o.id), 0), 1) END,
 round((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM m.stamp - o.started)))::numeric, 1),
 m.evidence, m.availability
FROM weeks w CROSS JOIN entries e CROSS JOIN clock
LEFT JOIN cohort o ON o.week = w.week AND (e.entry = 'all' OR e.entry = o.entry)
CROSS JOIN LATERAL (VALUES
 ('starts', o.started, 'diagnostic', 'available'),
 ('verified', o.verified, 'diagnostic', 'available'),
 ('connected', o.connected, 'proxy', 'available'),
 ('saved', o.saved, 'diagnostic', 'available'),
 ('recall_hit', o.recalled, 'proxy', 'available'),
 ('not_helpful', o.declined, 'explicit', 'available'),
 ('confirmed', o.confirmed, 'explicit', 'available'),
 ('within_5m', CASE WHEN o.confirmed <= o.started + interval '5 minutes' THEN o.confirmed END, 'explicit', 'available'),
 ('second_client', o.second_client, 'proxy', 'available'),
 ('week_two', o.returned, 'proxy', 'available'),
 ('confirmed_and_returned', CASE WHEN o.confirmed IS NOT NULL AND o.returned IS NOT NULL THEN greatest(o.confirmed, o.returned) END, 'explicit_and_return_proxy', 'available'),
 ('week_two_recall', o.returned_recall, 'proxy', 'available'),
 ('confirmed_then_week_two_recall', CASE WHEN o.confirmed < o.returned_recall THEN o.returned_recall END, 'explicit_then_retrieval_proxy', 'available'),
 ('eligible_visits', NULL::timestamp, 'unavailable', 'not_instrumented'),
 ('subsequent_confirmed_useful', NULL::timestamp, 'unavailable', 'not_instrumented'),
 ('deliberate_reopen', NULL::timestamp, 'unavailable', 'requires_RUG_190'),
 ('invite_accepted', NULL::timestamp, 'unavailable', 'requires_RUG_190'),
 ('retained_recipient', NULL::timestamp, 'unavailable', 'requires_RUG_190')
) AS m(stage, stamp, evidence, availability)
WHERE by_entry OR e.entry = 'all'
GROUP BY w.week, e.entry, clock.stamp, m.stage, m.evidence, m.availability
ORDER BY w.week DESC, e.entry, m.stage
$reef$""",
    """DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_onboarding_weeks(boolean) OWNER TO %I', authz); END $authz$""",
    "REVOKE ALL ON FUNCTION public.reef_onboarding_weeks(boolean) FROM PUBLIC",
    *[
        f"DO $grant$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks(boolean) TO {role}; END IF; END $grant$"
        for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe")
    ],
]

BACKWARDS = [
    "DROP FUNCTION IF EXISTS public.reef_onboarding_weeks(boolean)",
    "ALTER TABLE onboarding DROP CONSTRAINT IF EXISTS onboarding_entry_allowed",
    "ALTER TABLE onboarding DROP COLUMN IF EXISTS returned_recall",
    "ALTER TABLE onboarding DROP COLUMN IF EXISTS entry",
]


async def forwards() -> MigrationManager:
    """Apply the additive schema and report atomically."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
