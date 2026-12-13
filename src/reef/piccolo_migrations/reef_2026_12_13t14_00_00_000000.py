"""Let a person mark the what's-new panel as read on their own row."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-13T14:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "column grant for persons.last_seen_release"

STATEMENTS = [
    f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
    f"THEN EXECUTE 'GRANT UPDATE (last_seen_release) ON persons TO {role}'; "
    "END IF; END $do$"
    for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe")
]


async def forwards() -> MigrationManager:
    """Add the column grant; no row and no other grant changes."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed DDL in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
