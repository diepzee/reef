"""Per-space dream spend, thinking tokens, request counts and note refusals."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-07T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "dream space, thinking tokens, requests and per-note refusals"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS space_id UUID",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS thought_tokens BIGINT",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS requests INTEGER",
    "ALTER TABLE dreams ADD COLUMN IF NOT EXISTS refusals VARCHAR[]",
]


async def forwards():
    """Add four nullable columns; existing rows keep null.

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
