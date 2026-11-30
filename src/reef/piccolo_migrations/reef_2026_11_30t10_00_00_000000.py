"""Remove the two superseded timestamp invitation helpers.

The live helpers take integer window lengths. Changing their argument types
left the timestamp overloads behind on older databases. Drop only those
exact public signatures, without CASCADE: a dependent object must stop the
migration, and both drops roll back together. IF EXISTS also permits clean
installs, where the obsolete helpers were never created.

No live function, ownership, grant, table, row or policy is changed. There
is no reverse operation: the superseded API is not restored on rollback.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-11-30T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "remove obsolete timestamp invitation helpers"

STATEMENTS = [
    "DROP FUNCTION IF EXISTS public.reef_invites_minted(timestamp without time zone)",
    "DROP FUNCTION IF EXISTS public.reef_oldest_invite(timestamp without time zone)",
]


async def forwards() -> MigrationManager:
    """Remove only the obsolete signatures in one transaction."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed statements atomically."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
