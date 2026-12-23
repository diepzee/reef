"""Give the app role under its old name access to gather history."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-23T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "grant gather provenance to the rif roles"

#: Production still connects as ``rif_app``. The migration that created the
#: table granted only the ``reef`` names, so every read of it was refused.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO rif_probe; END IF; END $do$",
]


async def forwards() -> MigrationManager:
    """Grant the missing rights.

    :returns: the migration; going back keeps the rights, which do no harm
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Grant in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Keep the rights: the table's own migration drops them with it."""

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
