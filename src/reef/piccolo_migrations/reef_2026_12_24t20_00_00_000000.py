"""Resolve a live share for the fixed operator report event."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-24T20:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Narrow artifact reporting lookup"
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE OR REPLACE FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) RETURNS TABLE (artifact_id uuid, share_kind text) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT a.id, CASE WHEN s.token_hash IS NULL THEN 'named' ELSE 'link' END::text FROM public.artifact_shares s JOIN public.artifacts a ON a.id=s.artifact_id WHERE \n    s.stopped_at IS NULL\n    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')\n    AND a.shares_blocked_at IS NULL\n    AND EXISTS (SELECT 1 FROM public.memberships m\n        WHERE m.person_id = s.created_by AND m.space_id = a.space_id\n        AND m.role = 'member')\n AND ((p_hash IS NOT NULL AND p_share IS NULL AND s.token_hash=p_hash) OR (p_hash IS NULL AND p_share=s.id AND s.recipient_email = (\n    SELECT lower(p.email) FROM public.persons p WHERE p.id = NULLIF(current_setting('app.person_id', true), '')::uuid)))$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_report_artifact(p_hash text, p_share uuid) TO rif_probe'; END IF; END $do$",
]
BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "DROP FUNCTION public.reef_report_artifact(text, uuid)",
]


async def forwards() -> MigrationManager:
    """Install the report-only helper with fixed ownership and grants.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Install the helper in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove only the reporting helper."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
