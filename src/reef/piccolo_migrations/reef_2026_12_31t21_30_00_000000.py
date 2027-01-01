"""Private shared public-account request and upload budgets."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically
from reef.workload_schema import drop_workload_functions, workload_statements

ID = "2026-12-31T21:30:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Shared public workload reservations"

TABLES = [
    "CREATE TABLE workload_events (id uuid PRIMARY KEY NOT NULL DEFAULT gen_random_uuid(), person_id uuid REFERENCES persons(id) ON DELETE SET NULL, kind varchar(16) NOT NULL DEFAULT 'work', created_at timestamp NOT NULL DEFAULT current_timestamp, upload_at timestamp, upload_bytes bigint NOT NULL DEFAULT 0)",
    "CREATE TABLE workload_leases (id uuid PRIMARY KEY NOT NULL DEFAULT gen_random_uuid(), event_id uuid NOT NULL REFERENCES workload_events(id) ON DELETE CASCADE, expires_at timestamp NOT NULL DEFAULT current_timestamp, uploading boolean NOT NULL DEFAULT false)",
]


async def forwards() -> MigrationManager:
    """Keep the old app compatible; the feature defaults off."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run():
        await run_ddl_atomically(TABLES + workload_statements())

    async def undo():
        await run_ddl_atomically(
            drop_workload_functions() + ["DROP TABLE workload_leases, workload_events"]
        )

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
