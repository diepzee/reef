"""Private onboarding milestones and a weekly aggregate report."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-19T20:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Measure first verified recall"

STATEMENTS = [
    """SET LOCAL lock_timeout = '5s'""",
    """CREATE TABLE IF NOT EXISTS onboarding (
    id uuid PRIMARY KEY, person_id uuid UNIQUE REFERENCES persons(id) ON DELETE CASCADE,
    started timestamp NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    verified timestamp, connected timestamp, saved timestamp, recalled timestamp,
    declined timestamp, confirmed timestamp, returned timestamp, second_client timestamp,
    first_client varchar(255)
)""",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO reef_probe; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO rif_probe; END IF; END $do$",
    """CREATE INDEX IF NOT EXISTS onboarding_started ON onboarding(started)""",
    """ALTER TABLE onboarding ENABLE ROW LEVEL SECURITY""",
    """ALTER TABLE onboarding FORCE ROW LEVEL SECURITY""",
    """DROP POLICY IF EXISTS onboarding_self ON onboarding""",
    """CREATE POLICY onboarding_self ON onboarding USING (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid OR (person_id IS NULL AND
    id = NULLIF(current_setting('app.signup_attempt', true), '')::uuid)) WITH CHECK (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid OR (person_id IS NULL AND
    id = NULLIF(current_setting('app.signup_attempt', true), '')::uuid))""",
    """CREATE OR REPLACE FUNCTION public.reef_onboarding_weeks() RETURNS TABLE(week date, stage text, starts bigint, reached bigint, pct numeric, median_seconds numeric) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$WITH cohort AS (
 SELECT date_trunc('week', o.started)::date AS week, o.*
 FROM public.onboarding o
 WHERE o.started >= date_trunc('week', now() AT TIME ZONE 'UTC') - interval '11 weeks'
 AND NOT EXISTS (SELECT 1 FROM public.test_accounts t WHERE t.person_id = o.person_id)
)
SELECT week, stage, count(*) AS starts, count(stamp) AS reached,
 round(100.0 * count(stamp) / count(*), 1) AS pct,
 round((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM stamp - started)))::numeric, 1) AS median_seconds
FROM cohort CROSS JOIN LATERAL (VALUES
 ('verified', verified), ('connected', connected), ('saved', saved),
 ('recall_hit', recalled), ('not_helpful', declined), ('confirmed', confirmed),
 ('within_5m', CASE WHEN confirmed <= started + interval '5 minutes' THEN confirmed END),
 ('second_client', second_client), ('week_two', returned)
) AS milestones(stage, stamp)
GROUP BY week, stage ORDER BY week DESC, stage$reef$""",
    """DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_onboarding_weeks() OWNER TO %I', authz); END $authz$""",
    """REVOKE ALL ON FUNCTION public.reef_onboarding_weeks() FROM PUBLIC""",
    """DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON onboarding TO %I', authz); END $authz$""",
    """DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON test_accounts TO %I', authz); END $authz$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks() TO reef_app'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks() TO reef'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks() TO reef_probe'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks() TO rif_app'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks() TO rif'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_onboarding_weeks() TO rif_probe'; END IF; END $do$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_onboarding() RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$DELETE FROM public.onboarding WHERE started < (now() AT TIME ZONE 'UTC') - interval '90 days'$reef$""",
    """DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_purge_onboarding() OWNER TO %I', authz); END $authz$""",
    """REVOKE ALL ON FUNCTION public.reef_purge_onboarding() FROM PUBLIC""",
    """DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON onboarding TO %I', authz); END $authz$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_purge_onboarding() TO reef_app'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_purge_onboarding() TO reef'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_purge_onboarding() TO reef_probe'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_purge_onboarding() TO rif_app'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_purge_onboarding() TO rif'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_purge_onboarding() TO rif_probe'; END IF; END $do$""",
]

BACKWARDS = [
    "DROP FUNCTION IF EXISTS public.reef_onboarding_weeks()",
    "DROP FUNCTION IF EXISTS public.reef_purge_onboarding()",
    "DROP TABLE IF EXISTS onboarding",
]


async def forwards() -> MigrationManager:
    """Add ``onboarding``.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Add the onboarding schema in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove the onboarding schema in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
