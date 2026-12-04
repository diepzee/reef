"""Owner-controlled outside AI consent and numeric dream usage."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-04T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "outside AI consent and time dream usage"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE spaces ADD COLUMN IF NOT EXISTS allow_outside_model BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS input_tokens BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS output_tokens BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS cost_microusd BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS duration_ms BIGINT NOT NULL DEFAULT 0",
    "CREATE OR REPLACE FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$UPDATE spaces SET allow_outside_model = p_allow\n            WHERE id = p_space AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid\n            AND id IN (SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid\n              AND role = 'member') RETURNING true$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) FROM PUBLIC",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON memberships TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON spaces TO %I', authz); END $authz$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION reef_allow_outside_model(p_space uuid, p_allow boolean) TO rif_probe'; END IF; END $do$",
]


async def forwards():
    """Install the frozen schema and owner-only setter.

    :returns: migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def install():
        """Commit the complete permission boundary atomically."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(install)
    return manager
