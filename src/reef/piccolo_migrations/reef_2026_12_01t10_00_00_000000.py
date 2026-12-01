"""Store each person's memory choices under the existing self-only policies."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-01T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "per-account memory settings"

# Frozen here so later preference changes cannot break historical migrations.
COLUMNS = (
    "search_priming, search_spreading, search_semantic, search_rerank, search_file_text"
)
STATEMENTS = [
    f"ALTER TABLE persons ADD COLUMN IF NOT EXISTS {name} BOOLEAN"
    for name in COLUMNS.split(", ")
] + [
    f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
    f"THEN EXECUTE 'GRANT UPDATE ({COLUMNS}) ON persons TO {role}'; "
    "END IF; END $do$"
    for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe")
]


async def forwards() -> MigrationManager:
    """Add nullable choices and column grants together, preserving all rows."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed DDL in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
