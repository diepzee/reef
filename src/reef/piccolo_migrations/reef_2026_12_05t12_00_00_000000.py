"""A pause after a dream stops on the model account's quota or reachability."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-05T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "dream pause after quota, free-tier or unreachable model"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS paused_until TIMESTAMP",
]


async def forwards():
    """Add the nullable pause column.

    :returns: migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def install():
        """Apply the change atomically."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(install)
    return manager
