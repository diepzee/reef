"""Durable time-dream attempts and consent reset on ownership changes."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-04T15:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "dream attempt versions and owner consent reset"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS attempted_versions VARCHAR[] NOT NULL DEFAULT '{}'",
    "CREATE INDEX IF NOT EXISTS dreams_attempted_versions ON dreams USING gin (attempted_versions)",
    "CREATE OR REPLACE FUNCTION reef_reset_outside_consent() RETURNS trigger\n        LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $reef$\n        BEGIN\n          IF NEW.owner_person_id IS DISTINCT FROM OLD.owner_person_id THEN\n            NEW.allow_outside_model := false;\n          END IF;\n          RETURN NEW;\n        END $reef$",
    "REVOKE ALL ON FUNCTION reef_reset_outside_consent() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS spaces_reset_outside_consent ON spaces",
    "CREATE TRIGGER spaces_reset_outside_consent BEFORE UPDATE OF owner_person_id ON spaces FOR EACH ROW EXECUTE FUNCTION reef_reset_outside_consent()",
    "CREATE OR REPLACE FUNCTION reef_transfer_space_ownership(p_space uuid, p_successor uuid) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$\nBEGIN\n  -- Take the same first lock as removal, before checking the successor.\n  PERFORM 1 FROM spaces WHERE id = p_space FOR UPDATE;\n  IF NOT EXISTS (SELECT 1 FROM spaces WHERE id = p_space\n                 AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN\n    RETURN false;\n  END IF;\n  -- The successor must already belong to the space. Without this an owner\n  -- could hand a space to any uuid that satisfies the foreign key, including\n  -- somebody who has never seen it.\n  IF NOT EXISTS (SELECT 1 FROM memberships WHERE space_id = p_space\n                 AND person_id = p_successor) THEN\n    RETURN false;\n  END IF;\n  UPDATE memberships SET role = 'member'\n   WHERE space_id = p_space AND person_id = p_successor AND role <> 'member';\n  UPDATE spaces SET owner_person_id = p_successor,\n    allow_outside_model = CASE WHEN owner_person_id IS DISTINCT FROM p_successor\n      THEN false ELSE allow_outside_model END WHERE id = p_space;\n  RETURN true;\nEND\n$reef$",
]


async def forwards():
    """Install frozen SQL after the outside-model consent column exists.

    :returns: migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def install():
        """Apply the complete change atomically."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(install)
    return manager
