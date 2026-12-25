"""Artifacts in the folders of their space, beside its files."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-25T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Folders for artifacts"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    (
        "ALTER TABLE artifacts ADD COLUMN folder_id UUID DEFAULT NULL "
        "REFERENCES folders(id) ON DELETE SET NULL ON UPDATE CASCADE"
    ),
    "CREATE INDEX IF NOT EXISTS artifacts_folder_id ON artifacts (folder_id)",
    (
        "ALTER TABLE artifacts ADD CONSTRAINT artifacts_folder_same_space "
        "FOREIGN KEY (folder_id, space_id) REFERENCES folders (id, space_id) "
        "ON DELETE SET NULL (folder_id) ON UPDATE CASCADE"
    ),
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE artifacts DROP COLUMN folder_id",
]


async def forwards() -> MigrationManager:
    """Add the folder of an artifact; every existing one starts in Unsorted.

    :returns: the reversible migration; a rollback forgets the filing only
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Add the column, its index and the rule on spaces together."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove the column, and its index and constraints with it."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
