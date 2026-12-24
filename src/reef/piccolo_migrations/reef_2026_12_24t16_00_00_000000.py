"""Allow React source beside the existing artifact kinds."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-24T16:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "React artifacts"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE artifacts DROP CONSTRAINT artifacts_kind_known",
    "ALTER TABLE artifacts ADD CONSTRAINT artifacts_kind_known CHECK (kind IN ('html', 'svg', 'mermaid', 'markdown', 'react'))",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE artifacts DROP CONSTRAINT artifacts_kind_known",
    "ALTER TABLE artifacts ADD CONSTRAINT artifacts_kind_known CHECK (kind IN ('html', 'svg', 'mermaid', 'markdown'))",
]


async def forwards() -> MigrationManager:
    """Change the constraint without rewriting any stored artifact.

    A rollback refuses while React artifacts exist, preserving their source.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Accept React in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Restore the earlier constraint only when all rows satisfy it."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
