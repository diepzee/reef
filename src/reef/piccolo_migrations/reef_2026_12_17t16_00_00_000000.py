"""Whether a small picture of a stored file exists: ``attachments.thumbnail_status``."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-17T16:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Thumbnails for stored files"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS thumbnail_status VARCHAR(255) DEFAULT null",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE attachments DROP COLUMN IF EXISTS thumbnail_status",
]


async def forwards() -> MigrationManager:
    """Add ``attachments.thumbnail_status``.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Add the column in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove the column in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
