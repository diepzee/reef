"""Private Jumpstart batches and durable first-drop accounting."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-16T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Private Jumpstart batches"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE TABLE jumpstart_batches (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), person_id UUID NOT NULL REFERENCES persons(id) ON DELETE CASCADE ON UPDATE CASCADE, label VARCHAR(255) NOT NULL, manifest VARCHAR NOT NULL, bonus_pages INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP NOT NULL DEFAULT current_timestamp, removed_at TIMESTAMP DEFAULT NULL)",
    "ALTER TABLE persons ADD COLUMN jumpstart_first_batch UUID DEFAULT NULL",
    "ALTER TABLE attachments ADD COLUMN jumpstart_batch UUID DEFAULT NULL REFERENCES jumpstart_batches(id) ON DELETE CASCADE ON UPDATE CASCADE",
    "ALTER TABLE attachments ADD COLUMN jumpstart_item INTEGER DEFAULT NULL",
    "ALTER TABLE attachments ADD COLUMN jumpstart_embedding_spent BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE attachments ADD COLUMN jumpstart_embedding_pieces INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE jumpstart_batches ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE jumpstart_batches FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS jumpstart_owner ON jumpstart_batches",
    "CREATE POLICY jumpstart_owner ON jumpstart_batches USING (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) WITH CHECK (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)",
    "CREATE UNIQUE INDEX IF NOT EXISTS jumpstart_attachment_item ON attachments (jumpstart_batch, jumpstart_item) WHERE jumpstart_batch IS NOT NULL",
    "ALTER TABLE jumpstart_batches DROP CONSTRAINT IF EXISTS jumpstart_bonus_sane",
    "ALTER TABLE jumpstart_batches ADD CONSTRAINT jumpstart_bonus_sane CHECK (bonus_pages BETWEEN 0 AND 10000)",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO reef_app; GRANT UPDATE (jumpstart_first_batch) ON persons TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO reef; GRANT UPDATE (jumpstart_first_batch) ON persons TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO reef_probe; GRANT UPDATE (jumpstart_first_batch) ON persons TO reef_probe; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO rif_app; GRANT UPDATE (jumpstart_first_batch) ON persons TO rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO rif; GRANT UPDATE (jumpstart_first_batch) ON persons TO rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO rif_probe; GRANT UPDATE (jumpstart_first_batch) ON persons TO rif_probe; END IF; END $do$",
]


async def forwards() -> MigrationManager:
    """Install the frozen batch schema and guards.

    :returns: the atomic migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply all schema changes in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
