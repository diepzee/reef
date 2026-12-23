"""Tables for artifacts: things an assistant made, kept beside engrams."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-24T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Artifacts, their versions and their sources"

#: Written out in full: what :mod:`reef.artifact_schema` says later must not
#: change what this migration did.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE TABLE artifacts (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), space_id UUID NOT NULL REFERENCES spaces(id) ON DELETE CASCADE ON UPDATE CASCADE, title VARCHAR(200) NOT NULL DEFAULT '', kind VARCHAR(20) NOT NULL DEFAULT '', description VARCHAR(2000) NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, created_at TIMESTAMP NOT NULL DEFAULT current_timestamp, updated_at TIMESTAMP NOT NULL DEFAULT current_timestamp)",
    "CREATE TABLE artifact_versions (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), artifact_id UUID NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE ON UPDATE CASCADE, number INTEGER NOT NULL DEFAULT 0, title VARCHAR(200) NOT NULL DEFAULT '', description VARCHAR(2000) NOT NULL DEFAULT '', source VARCHAR NOT NULL DEFAULT '', message VARCHAR NOT NULL DEFAULT '', author_id UUID DEFAULT NULL REFERENCES persons(id) ON DELETE SET NULL ON UPDATE CASCADE, channel VARCHAR(255) DEFAULT NULL, created_at TIMESTAMP NOT NULL DEFAULT current_timestamp)",
    "CREATE TABLE artifact_sources (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), artifact_version_id UUID NOT NULL REFERENCES artifact_versions(id) ON DELETE CASCADE ON UPDATE CASCADE, engram_id UUID DEFAULT NULL REFERENCES engrams(id) ON DELETE SET NULL ON UPDATE CASCADE, engram_version INTEGER NOT NULL DEFAULT 0)",
    "ALTER TABLE artifacts DROP CONSTRAINT IF EXISTS artifacts_kind_known",
    "ALTER TABLE artifacts ADD CONSTRAINT artifacts_kind_known CHECK (kind IN ('html', 'svg', 'mermaid', 'markdown'))",
    "ALTER TABLE artifacts DROP CONSTRAINT IF EXISTS artifacts_version_positive",
    "ALTER TABLE artifacts ADD CONSTRAINT artifacts_version_positive CHECK (version >= 1)",
    "ALTER TABLE artifact_versions DROP CONSTRAINT IF EXISTS artifact_versions_number_positive",
    "ALTER TABLE artifact_versions ADD CONSTRAINT artifact_versions_number_positive CHECK (number >= 1)",
    "ALTER TABLE artifact_versions DROP CONSTRAINT IF EXISTS artifact_versions_number_once",
    "ALTER TABLE artifact_versions ADD CONSTRAINT artifact_versions_number_once UNIQUE (artifact_id, number)",
    "ALTER TABLE artifact_sources DROP CONSTRAINT IF EXISTS artifact_sources_engram_once",
    "ALTER TABLE artifact_sources ADD CONSTRAINT artifact_sources_engram_once UNIQUE (artifact_version_id, engram_id)",
    "CREATE INDEX IF NOT EXISTS artifacts_space_updated ON artifacts (space_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS artifact_sources_engram_id ON artifact_sources (engram_id)",
    "ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS search_vector tsvector GENERATED ALWAYS AS (setweight(to_tsvector('english', coalesce(title, '')), 'A') || setweight(to_tsvector('english', left(coalesce(description, ''), 200000)), 'B') || setweight(to_tsvector('dutch', coalesce(title, '')), 'A') || setweight(to_tsvector('dutch', left(coalesce(description, ''), 200000)), 'B')) STORED",
    "ALTER TABLE artifacts ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE artifacts FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS artifacts_select ON artifacts",
    "DROP POLICY IF EXISTS artifacts_insert ON artifacts",
    "DROP POLICY IF EXISTS artifacts_update ON artifacts",
    "DROP POLICY IF EXISTS artifacts_delete ON artifacts",
    "CREATE POLICY artifacts_select ON artifacts FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
    "CREATE POLICY artifacts_insert ON artifacts FOR INSERT WITH CHECK (space_id IN (SELECT reef_member_space_ids()))",
    "CREATE POLICY artifacts_delete ON artifacts FOR DELETE USING (space_id IN (SELECT reef_member_space_ids()))",
    "CREATE POLICY artifacts_update ON artifacts FOR UPDATE USING (space_id IN (SELECT reef_member_space_ids())) WITH CHECK (space_id IN (SELECT reef_member_space_ids()))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON artifacts TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON artifacts TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON artifacts TO reef_probe; END IF; END $do$",
    "ALTER TABLE artifact_versions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE artifact_versions FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS artifact_versions_select ON artifact_versions",
    "DROP POLICY IF EXISTS artifact_versions_insert ON artifact_versions",
    "DROP POLICY IF EXISTS artifact_versions_update ON artifact_versions",
    "DROP POLICY IF EXISTS artifact_versions_delete ON artifact_versions",
    "CREATE POLICY artifact_versions_select ON artifact_versions FOR SELECT USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_space_ids())))",
    "CREATE POLICY artifact_versions_insert ON artifact_versions FOR INSERT WITH CHECK (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_member_space_ids())))",
    "CREATE POLICY artifact_versions_delete ON artifact_versions FOR DELETE USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_member_space_ids())))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, DELETE ON artifact_versions TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, DELETE ON artifact_versions TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, DELETE ON artifact_versions TO reef_probe; END IF; END $do$",
    "ALTER TABLE artifact_sources ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE artifact_sources FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS artifact_sources_select ON artifact_sources",
    "DROP POLICY IF EXISTS artifact_sources_insert ON artifact_sources",
    "DROP POLICY IF EXISTS artifact_sources_update ON artifact_sources",
    "DROP POLICY IF EXISTS artifact_sources_delete ON artifact_sources",
    "CREATE POLICY artifact_sources_select ON artifact_sources FOR SELECT USING (artifact_version_id IN (SELECT v.id FROM artifact_versions v JOIN artifacts a ON a.id = v.artifact_id WHERE a.space_id IN (SELECT reef_space_ids())))",
    "CREATE POLICY artifact_sources_insert ON artifact_sources FOR INSERT WITH CHECK (EXISTS (SELECT 1 FROM artifact_versions v JOIN artifacts a ON a.id = v.artifact_id LEFT JOIN engrams e ON e.id = artifact_sources.engram_id WHERE v.id = artifact_sources.artifact_version_id AND a.space_id IN (SELECT reef_member_space_ids()) AND (artifact_sources.engram_id IS NULL OR e.space_id = a.space_id)))",
    "CREATE POLICY artifact_sources_delete ON artifact_sources FOR DELETE USING (artifact_version_id IN (SELECT v.id FROM artifact_versions v JOIN artifacts a ON a.id = v.artifact_id WHERE a.space_id IN (SELECT reef_member_space_ids())))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, DELETE ON artifact_sources TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, DELETE ON artifact_sources TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, DELETE ON artifact_sources TO reef_probe; END IF; END $do$",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "DROP TABLE IF EXISTS artifact_sources",
    "DROP TABLE IF EXISTS artifact_versions",
    "DROP TABLE IF EXISTS artifacts",
]


async def forwards() -> MigrationManager:
    """Create the three tables with their row security.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Create everything in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Drop the three tables in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
