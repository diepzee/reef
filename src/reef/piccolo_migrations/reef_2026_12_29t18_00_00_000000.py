"""Revocable browser sign-ins, with explicit remembered-device consent."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-29T18:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Remember devices and revoke individual browser sessions"

# Frozen: later runtime policy changes cannot rewrite this migration.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE TABLE browser_sessions (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), person_id UUID NOT NULL REFERENCES persons(id) ON DELETE CASCADE ON UPDATE CASCADE, epoch INTEGER NOT NULL DEFAULT 0, label VARCHAR(100) NOT NULL DEFAULT '', remembered BOOLEAN NOT NULL DEFAULT false, created_at TIMESTAMP NOT NULL DEFAULT current_timestamp, last_seen_at TIMESTAMP NOT NULL DEFAULT current_timestamp, revoked_at TIMESTAMP DEFAULT NULL)",
    "ALTER TABLE browser_sessions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE browser_sessions FORCE ROW LEVEL SECURITY",
    "CREATE POLICY browser_sessions_own ON browser_sessions USING (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) WITH CHECK (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)",
    "CREATE INDEX browser_sessions_person ON browser_sessions (person_id)",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON browser_sessions TO reef_app; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON browser_sessions TO reef_probe; END IF; END $$",
]


async def forwards() -> MigrationManager:
    """Install the stored browser sessions and owner-only policies."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        # Never roll back past individual revocations without invalidating
        # every cookie: old code cannot consult this table.
        await run_ddl_atomically(
            [
                "SET LOCAL lock_timeout = '5s'",
                "ALTER TABLE persons DISABLE ROW LEVEL SECURITY",
                "UPDATE persons SET session_epoch = session_epoch + 1",
                "ALTER TABLE persons ENABLE ROW LEVEL SECURITY",
                "DROP TABLE browser_sessions",
            ]
        )

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
