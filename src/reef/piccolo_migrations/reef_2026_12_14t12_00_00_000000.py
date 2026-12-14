"""Store gather provenance on current text and revision history.

Adding constant-default JSONB columns is metadata-only on supported PostgreSQL.
Each ALTER briefly takes ACCESS EXCLUSIVE on engrams or revisions; a five-second
lock timeout rolls back the transaction instead of waiting behind live traffic.
Backwards drops both columns and their provenance, leaving all text intact.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-14T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "gather overview provenance and history"


async def forwards() -> MigrationManager:
    """Add reversible provenance columns atomically.

    :returns: configured migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Add constant-default columns with bounded lock waiting."""
        await run_ddl_atomically(
            [
                "SET LOCAL lock_timeout = '5s'",
                "ALTER TABLE public.engrams ADD COLUMN dream_provenance jsonb NOT NULL DEFAULT '{}'::jsonb",
                "ALTER TABLE public.revisions ADD COLUMN dream_provenance jsonb NOT NULL DEFAULT '{}'::jsonb",
            ]
        )

    async def undo() -> None:
        """Remove provenance without changing engram text."""
        await run_ddl_atomically(
            [
                "SET LOCAL lock_timeout = '5s'",
                "ALTER TABLE public.engrams DROP COLUMN dream_provenance",
                "ALTER TABLE public.revisions DROP COLUMN dream_provenance",
            ]
        )

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
