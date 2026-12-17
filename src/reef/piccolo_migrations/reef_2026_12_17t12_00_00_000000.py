"""Space-owned folders for stored files, under row-level security."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-17T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Folders for stored files"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    (
        "CREATE TABLE folders ("
        "id UUID PRIMARY KEY DEFAULT gen_random_uuid(), "
        "space_id UUID NOT NULL REFERENCES spaces(id) ON DELETE CASCADE ON UPDATE CASCADE, "
        "parent_id UUID DEFAULT NULL REFERENCES folders(id) ON DELETE CASCADE ON UPDATE CASCADE, "
        "name VARCHAR(120) NOT NULL, "
        "created_at TIMESTAMP NOT NULL DEFAULT current_timestamp)"
    ),
    (
        "ALTER TABLE attachments ADD COLUMN folder_id UUID DEFAULT NULL "
        "REFERENCES folders(id) ON DELETE SET NULL ON UPDATE CASCADE"
    ),
    "CREATE INDEX IF NOT EXISTS folders_space_id ON folders (space_id)",
    "CREATE INDEX IF NOT EXISTS folders_parent_id ON folders (parent_id)",
    "CREATE INDEX IF NOT EXISTS attachments_folder_id ON attachments (folder_id)",
    "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_parent_same_space",
    "ALTER TABLE attachments DROP CONSTRAINT IF EXISTS attachments_folder_same_space",
    "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_id_space",
    "ALTER TABLE folders ADD CONSTRAINT folders_id_space UNIQUE (id, space_id)",
    (
        "ALTER TABLE folders ADD CONSTRAINT folders_parent_same_space "
        "FOREIGN KEY (parent_id, space_id) REFERENCES folders (id, space_id) "
        "ON DELETE CASCADE ON UPDATE CASCADE"
    ),
    (
        "ALTER TABLE attachments ADD CONSTRAINT attachments_folder_same_space "
        "FOREIGN KEY (folder_id, space_id) REFERENCES folders (id, space_id) "
        "ON DELETE SET NULL (folder_id) ON UPDATE CASCADE"
    ),
    "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_not_own_parent",
    (
        "ALTER TABLE folders ADD CONSTRAINT folders_not_own_parent "
        "CHECK (parent_id IS NULL OR parent_id <> id)"
    ),
    "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_name_sane",
    (
        "ALTER TABLE folders ADD CONSTRAINT folders_name_sane CHECK ("
        "char_length(name) BETWEEN 1 AND 120 "
        "AND name = btrim(name) "
        "AND name NOT IN ('.', '..') "
        "AND position('/' in name) = 0 "
        "AND position('\\' in name) = 0 "
        "AND name !~ '[[:cntrl:]]')"
    ),
    (
        "CREATE UNIQUE INDEX IF NOT EXISTS folders_sibling_name ON folders "
        "(space_id, COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name))"
    ),
    "ALTER TABLE folders ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE folders FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS folders_select ON folders",
    "DROP POLICY IF EXISTS folders_insert ON folders",
    "DROP POLICY IF EXISTS folders_update ON folders",
    "DROP POLICY IF EXISTS folders_delete ON folders",
    "CREATE POLICY folders_select ON folders FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
    "CREATE POLICY folders_insert ON folders FOR INSERT WITH CHECK (space_id IN (SELECT reef_member_space_ids()))",
    (
        "CREATE POLICY folders_update ON folders FOR UPDATE "
        "USING (space_id IN (SELECT reef_member_space_ids())) "
        "WITH CHECK (space_id IN (SELECT reef_member_space_ids()))"
    ),
    "CREATE POLICY folders_delete ON folders FOR DELETE USING (space_id IN (SELECT reef_member_space_ids()))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO reef_probe; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO rif_probe; END IF; END $do$",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE attachments DROP CONSTRAINT IF EXISTS attachments_folder_same_space",
    "ALTER TABLE attachments DROP COLUMN IF EXISTS folder_id",
    "DROP TABLE IF EXISTS folders",
]


async def forwards() -> MigrationManager:
    """Install the ``folders`` table, ``attachments.folder_id`` and row security.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply all folder schema changes in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove ``attachments.folder_id`` and ``folders`` in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
