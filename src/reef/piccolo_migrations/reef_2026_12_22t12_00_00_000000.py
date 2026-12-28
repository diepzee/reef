"""Add separate gather history without altering the hot content tables."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-22T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "separate gather provenance and topic tombstones"

STATEMENTS = [
    (
        "CREATE TABLE gather_provenance (id uuid PRIMARY KEY NOT NULL DEFAULT gen_random_uuid(), "
        "engram_id uuid NOT NULL DEFAULT gen_random_uuid(), version integer NOT NULL DEFAULT 0, "
        "revision_id uuid NOT NULL DEFAULT gen_random_uuid(), "
        "space_id uuid REFERENCES spaces(id) ON DELETE CASCADE ON UPDATE CASCADE DEFAULT null, "
        "topic varchar(255) NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb)"
    ),
    "CREATE INDEX gather_provenance_engram_id ON gather_provenance (engram_id)",
    "CREATE INDEX gather_provenance_revision_id ON gather_provenance (revision_id)",
    "CREATE INDEX gather_provenance_space_id ON gather_provenance (space_id)",
    "ALTER TABLE gather_provenance ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE gather_provenance FORCE ROW LEVEL SECURITY",
    "CREATE UNIQUE INDEX IF NOT EXISTS gather_provenance_version ON gather_provenance (engram_id, version)",
    "DROP POLICY IF EXISTS gather_provenance_select ON gather_provenance",
    "CREATE POLICY gather_provenance_select ON gather_provenance FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
    "DROP POLICY IF EXISTS gather_provenance_insert ON gather_provenance",
    "CREATE POLICY gather_provenance_insert ON gather_provenance FOR INSERT WITH CHECK (space_id IN (SELECT reef_member_space_ids()))",
    "DROP POLICY IF EXISTS gather_provenance_update ON gather_provenance",
    "CREATE POLICY gather_provenance_update ON gather_provenance FOR UPDATE USING (space_id IN (SELECT reef_member_space_ids())) WITH CHECK (space_id IN (SELECT reef_member_space_ids()))",
    "DROP POLICY IF EXISTS gather_provenance_delete ON gather_provenance",
    "CREATE POLICY gather_provenance_delete ON gather_provenance FOR DELETE USING (space_id IN (SELECT reef_member_space_ids()))",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO reef_app; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO reef; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO reef_probe; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO rif_app; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO rif; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO rif_probe; END IF; END $$",
]


async def forwards() -> MigrationManager:
    """Create the isolated table and space policies atomically.

    :returns: migration manager with reversible DDL
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Create provenance without locking engrams or revisions exclusively."""
        await run_ddl_atomically(["SET LOCAL lock_timeout = '5s'", *STATEMENTS])

    async def undo() -> None:
        """Drop attribution and suppression history, retaining all stored text."""
        await run_ddl_atomically(["DROP TABLE gather_provenance"])

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
