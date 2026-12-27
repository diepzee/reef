"""Log which assistant used something (RUG-222).

``engram_access`` gets ``client``: ``claude``, ``chatgpt`` and so on, from a
fixed list in the code. It stays empty for what was used before this, on the
website, and by an assistant Reef does not know.

The previous release keeps working: it does not know the column.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-27T20:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Which assistant used something"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE engram_access ADD COLUMN IF NOT EXISTS client VARCHAR(20) DEFAULT NULL",
]
BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE engram_access DROP COLUMN IF EXISTS client",
]


async def forwards() -> MigrationManager:
    """Add the column.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Add the column in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove the column and what it holds."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
