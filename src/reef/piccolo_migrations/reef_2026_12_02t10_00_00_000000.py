"""Store each person's choice for typed codes under the existing self-only policies."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-02T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "per-account choice for typed codes"

STATEMENTS = [
    "ALTER TABLE persons ADD COLUMN IF NOT EXISTS search_codes_first BOOLEAN"
] + [
    f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
    f"THEN EXECUTE 'GRANT UPDATE (search_codes_first) ON persons TO {role}'; "
    "END IF; END $do$"
    for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe")
]


async def forwards() -> MigrationManager:
    """Add the nullable choice and its column grant together, preserving all rows."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed DDL in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
