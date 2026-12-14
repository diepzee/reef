"""Add separate gather history without altering the hot content tables."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically
from reef.gather_schema import gather_statements

ID = "2026-12-14T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "separate gather provenance and topic tombstones"

STATEMENTS = [
    (
        "CREATE TABLE gather_provenance (id uuid PRIMARY KEY NOT NULL DEFAULT gen_random_uuid(), "
        "engram_id uuid NOT NULL DEFAULT gen_random_uuid(), version integer NOT NULL DEFAULT 0, "
        "revision_id uuid NOT NULL DEFAULT gen_random_uuid(), "
        "space_id uuid REFERENCES spaces(id) ON DELETE CASCADE ON UPDATE CASCADE DEFAULT null, "
        "topic varchar(255) NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb)"
    ),
    "CREATE INDEX gather_provenance_engram_id ON gather_provenance (engram_id)",
    "CREATE INDEX gather_provenance_revision_id ON gather_provenance (revision_id)",
    "CREATE INDEX gather_provenance_space_id ON gather_provenance (space_id)",
    *gather_statements(),
]


async def forwards() -> MigrationManager:
    """Create the isolated table and space policies atomically.

    :returns: migration manager with reversible DDL
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Create provenance without locking engrams or revisions exclusively."""
        await run_ddl_atomically(["SET LOCAL lock_timeout = '5s'", *STATEMENTS])

    async def undo() -> None:
        """Drop attribution and suppression history, retaining all stored text."""
        await run_ddl_atomically(["DROP TABLE gather_provenance"])

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
