"""Share one artifact through narrow, revocable grants."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-24T18:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Artifact shares and narrow read and edit functions"

# Frozen SQL: later policy changes require a new migration.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE artifacts ADD COLUMN shares_blocked_at TIMESTAMP DEFAULT NULL",
    "CREATE TABLE artifact_shares (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), artifact_id UUID NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE ON UPDATE CASCADE, recipient_email VARCHAR(254) DEFAULT NULL, token_hash VARCHAR(64) DEFAULT NULL, level VARCHAR(20) NOT NULL DEFAULT 'view', version INTEGER DEFAULT NULL, expires_at TIMESTAMP DEFAULT NULL, created_by UUID NOT NULL REFERENCES persons(id) ON DELETE CASCADE ON UPDATE CASCADE, created_at TIMESTAMP NOT NULL DEFAULT current_timestamp, stopped_at TIMESTAMP DEFAULT NULL)",
    "ALTER TABLE artifact_shares ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE artifact_shares FORCE ROW LEVEL SECURITY",
    "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_target",
    "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_target CHECK ((recipient_email IS NULL) <> (token_hash IS NULL))",
    "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_email",
    "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_email CHECK (recipient_email IS NULL OR (recipient_email = lower(btrim(recipient_email)) AND recipient_email ~ '^[^[:space:]@]+@[^[:space:]@]+$'))",
    "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_hash",
    "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_hash CHECK (token_hash IS NULL OR token_hash ~ '^[0-9a-f]{64}$')",
    "CREATE UNIQUE INDEX IF NOT EXISTS artifact_shares_token_hash ON artifact_shares (token_hash) WHERE token_hash IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS artifact_shares_recipient ON artifact_shares (recipient_email) WHERE recipient_email IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS artifact_shares_artifact ON artifact_shares (artifact_id)",
    "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_level",
    "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_level CHECK (level IN ('view', 'comment', 'edit') AND (token_hash IS NULL OR level = 'view') AND (level <> 'edit' OR version IS NULL))",
    "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_version",
    "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_version FOREIGN KEY (artifact_id, version) REFERENCES artifact_versions (artifact_id, number) ON DELETE CASCADE",
    "DROP POLICY IF EXISTS artifact_shares_select ON artifact_shares",
    "CREATE POLICY artifact_shares_select ON artifact_shares FOR SELECT USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_space_ids())))",
    "DROP POLICY IF EXISTS artifact_shares_insert ON artifact_shares",
    "CREATE POLICY artifact_shares_insert ON artifact_shares FOR INSERT WITH CHECK (created_by = NULLIF(current_setting('app.person_id', true), '')::uuid AND stopped_at IS NULL AND artifact_id IN (SELECT id FROM artifacts WHERE shares_blocked_at IS NULL AND space_id IN (SELECT reef_member_space_ids())))",
    "DROP POLICY IF EXISTS artifact_shares_update ON artifact_shares",
    "CREATE POLICY artifact_shares_update ON artifact_shares FOR UPDATE USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_member_space_ids()))) WITH CHECK (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_member_space_ids())))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='reef_app') THEN REVOKE ALL ON artifact_shares FROM reef_app; GRANT SELECT (id, artifact_id, recipient_email, level, version, expires_at, created_by, created_at, stopped_at), INSERT, UPDATE (stopped_at) ON artifact_shares TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='reef_probe') THEN REVOKE ALL ON artifact_shares FROM reef_probe; GRANT SELECT (id, artifact_id, recipient_email, level, version, expires_at, created_by, created_at, stopped_at), INSERT, UPDATE (stopped_at) ON artifact_shares TO reef_probe; END IF; END $do$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT, DELETE ON artifact_shares TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT UPDATE (stopped_at) ON artifact_shares TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON artifacts, artifact_versions, artifact_sources, memberships, persons TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT UPDATE (title, description, version, updated_at) ON artifacts TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT INSERT ON artifact_versions, artifact_sources TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT UPDATE (version) ON spaces TO %I', authz); END $authz$",
    "CREATE OR REPLACE FUNCTION public.reef_link_artifact(p_hash text) RETURNS TABLE (title text, description text, kind text, source text, version integer, created_at timestamp, level text) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT v.title::text, v.description::text, a.kind::text, v.source::text, v.number, v.created_at, s.level::text FROM public.artifact_shares s\n    JOIN public.artifacts a ON a.id = s.artifact_id\n    JOIN public.artifact_versions v ON v.artifact_id = a.id\n        AND v.number = COALESCE(s.version, a.version) WHERE s.token_hash = p_hash AND \n    s.stopped_at IS NULL\n    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')\n    AND a.shares_blocked_at IS NULL\n    AND EXISTS (SELECT 1 FROM public.memberships m\n        WHERE m.person_id = s.created_by AND m.space_id = a.space_id\n        AND m.role = 'member')\n$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_link_artifact(p_hash text) OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_link_artifact(p_hash text) FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_link_artifact(p_hash text) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_link_artifact(p_hash text) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_link_artifact(p_hash text) TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_link_artifact(p_hash text) TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_link_artifact(p_hash text) TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_link_artifact(p_hash text) TO rif_probe'; END IF; END $do$",
    "CREATE OR REPLACE FUNCTION public.reef_shared_artifact(p_share uuid) RETURNS TABLE (share_id uuid, title text, description text, kind text, source text, version integer, created_at timestamp, level text) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT s.id, v.title::text, v.description::text, a.kind::text, v.source::text, v.number, v.created_at, s.level::text FROM public.artifact_shares s\n    JOIN public.artifacts a ON a.id = s.artifact_id\n    JOIN public.artifact_versions v ON v.artifact_id = a.id\n        AND v.number = COALESCE(s.version, a.version) WHERE s.id = p_share AND s.recipient_email = (\n    SELECT lower(p.email) FROM public.persons p WHERE p.id = NULLIF(current_setting('app.person_id', true), '')::uuid) AND \n    s.stopped_at IS NULL\n    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')\n    AND a.shares_blocked_at IS NULL\n    AND EXISTS (SELECT 1 FROM public.memberships m\n        WHERE m.person_id = s.created_by AND m.space_id = a.space_id\n        AND m.role = 'member')\n$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_shared_artifact(p_share uuid) OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_shared_artifact(p_share uuid) FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifact(p_share uuid) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifact(p_share uuid) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifact(p_share uuid) TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifact(p_share uuid) TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifact(p_share uuid) TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifact(p_share uuid) TO rif_probe'; END IF; END $do$",
    "CREATE OR REPLACE FUNCTION public.reef_shared_artifacts() RETURNS TABLE (share_id uuid, title text, description text, kind text, source text, version integer, created_at timestamp, level text) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT s.id, v.title::text, v.description::text, a.kind::text, v.source::text, v.number, v.created_at, s.level::text FROM public.artifact_shares s\n    JOIN public.artifacts a ON a.id = s.artifact_id\n    JOIN public.artifact_versions v ON v.artifact_id = a.id\n        AND v.number = COALESCE(s.version, a.version) WHERE s.recipient_email = (\n    SELECT lower(p.email) FROM public.persons p WHERE p.id = NULLIF(current_setting('app.person_id', true), '')::uuid) AND \n    s.stopped_at IS NULL\n    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')\n    AND a.shares_blocked_at IS NULL\n    AND EXISTS (SELECT 1 FROM public.memberships m\n        WHERE m.person_id = s.created_by AND m.space_id = a.space_id\n        AND m.role = 'member')\n ORDER BY v.created_at DESC, s.id$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_shared_artifacts() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_shared_artifacts() FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifacts() TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifacts() TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifacts() TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifacts() TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifacts() TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_shared_artifacts() TO rif_probe'; END IF; END $do$",
    "CREATE OR REPLACE FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) RETURNS TABLE (share_id uuid, title text, description text, kind text, source text, version integer, created_at timestamp, level text) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\nDECLARE\n    grant_row public.artifact_shares%ROWTYPE;\n    item public.artifacts%ROWTYPE;\n    previous_id uuid;\n    next_id uuid := gen_random_uuid();\n    at_time timestamp;\nBEGIN\n    SELECT s.* INTO grant_row FROM public.artifact_shares s\n        JOIN public.artifacts a ON a.id=s.artifact_id\n        WHERE s.id = p_share AND s.recipient_email = (\n    SELECT lower(p.email) FROM public.persons p WHERE p.id = NULLIF(current_setting('app.person_id', true), '')::uuid) AND \n    s.stopped_at IS NULL\n    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')\n    AND a.shares_blocked_at IS NULL\n    AND EXISTS (SELECT 1 FROM public.memberships m\n        WHERE m.person_id = s.created_by AND m.space_id = a.space_id\n        AND m.role = 'member')\n\n            AND s.level = 'edit' AND s.version IS NULL FOR UPDATE OF s;\n    IF NOT FOUND THEN RETURN; END IF;\n    SELECT * INTO item FROM public.artifacts WHERE id = grant_row.artifact_id FOR UPDATE;\n    IF NOT FOUND OR NOT EXISTS (\n        SELECT 1 FROM public.artifact_shares s JOIN public.artifacts a ON a.id = s.artifact_id\n        WHERE s.id = p_share AND s.recipient_email = (\n    SELECT lower(p.email) FROM public.persons p WHERE p.id = NULLIF(current_setting('app.person_id', true), '')::uuid) AND \n    s.stopped_at IS NULL\n    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')\n    AND a.shares_blocked_at IS NULL\n    AND EXISTS (SELECT 1 FROM public.memberships m\n        WHERE m.person_id = s.created_by AND m.space_id = a.space_id\n        AND m.role = 'member')\n AND s.level = 'edit' AND s.version IS NULL\n    ) THEN RETURN; END IF;\n    IF p_expected IS DISTINCT FROM item.version THEN\n        RAISE EXCEPTION 'version_conflict' USING ERRCODE = 'P0001';\n    END IF;\n    IF p_title IS NULL OR length(btrim(p_title, U&'\\0009\\000a\\000b\\000c\\000d\\001c\\001d\\001e\\001f\\0020\\0085\\00a0\\1680\\2000\\2001\\2002\\2003\\2004\\2005\\2006\\2007\\2008\\2009\\200a\\2028\\2029\\202f\\205f\\3000')) = 0 OR length(p_title) > 200 THEN\n        RAISE EXCEPTION 'artifact_title' USING ERRCODE = 'P0001';\n    END IF;\n    IF p_description IS NULL OR length(btrim(p_description, U&'\\0009\\000a\\000b\\000c\\000d\\001c\\001d\\001e\\001f\\0020\\0085\\00a0\\1680\\2000\\2001\\2002\\2003\\2004\\2005\\2006\\2007\\2008\\2009\\200a\\2028\\2029\\202f\\205f\\3000')) = 0 OR length(p_description) > 2000 THEN\n        RAISE EXCEPTION 'artifact_description' USING ERRCODE = 'P0001';\n    END IF;\n    IF p_source IS NULL OR length(btrim(p_source, U&'\\0009\\000a\\000b\\000c\\000d\\001c\\001d\\001e\\001f\\0020\\0085\\00a0\\1680\\2000\\2001\\2002\\2003\\2004\\2005\\2006\\2007\\2008\\2009\\200a\\2028\\2029\\202f\\205f\\3000')) = 0 OR length(p_source) > 100000 THEN\n        RAISE EXCEPTION 'artifact_source' USING ERRCODE = 'P0001';\n    END IF;\n    SELECT v.id INTO previous_id FROM public.artifact_versions v WHERE v.artifact_id = item.id AND v.number = item.version;\n    at_time := clock_timestamp() AT TIME ZONE 'UTC';\n    UPDATE public.artifacts SET title=p_title, description=p_description, version=item.version+1, updated_at=at_time WHERE id=item.id;\n    INSERT INTO public.artifact_versions (id, artifact_id, number, title, description, source, message, author_id, channel, created_at)\n        VALUES (next_id, item.id, item.version+1, p_title, p_description, p_source, 'Edited through a share', NULLIF(current_setting('app.person_id', true), '')::uuid, 'share', at_time);\n    INSERT INTO public.artifact_sources (id, artifact_version_id, engram_id, engram_version)\n        SELECT gen_random_uuid(), next_id, engram_id, engram_version FROM public.artifact_sources WHERE artifact_version_id = previous_id;\n    UPDATE public.spaces SET version = public.spaces.version + 1 WHERE id = item.space_id;\n    RETURN QUERY SELECT * FROM public.reef_shared_artifact(p_share);\nEND\n$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text) TO rif_probe'; END IF; END $do$",
    "CREATE OR REPLACE FUNCTION public.reef_artifact_block_guard() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF ((TG_OP = 'INSERT' AND NEW.shares_blocked_at IS NOT NULL)\n                OR (TG_OP = 'UPDATE' AND NEW.shares_blocked_at IS DISTINCT FROM OLD.shares_blocked_at))\n                AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = current_user AND (rolbypassrls OR rolsuper)) THEN\n                RAISE EXCEPTION 'Only the operator can change sharing blocks' USING ERRCODE = '42501';\n            END IF;\n            RETURN NEW;\n        END\n        $reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_artifact_block_guard() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_artifact_block_guard() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS artifact_block_guard ON artifacts",
    "CREATE TRIGGER artifact_block_guard BEFORE INSERT OR UPDATE OF shares_blocked_at ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_artifact_block_guard()",
    "CREATE OR REPLACE FUNCTION public.reef_share_stop_guard() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF OLD.stopped_at IS NOT NULL AND NEW.stopped_at IS DISTINCT FROM OLD.stopped_at THEN\n                RAISE EXCEPTION 'A stopped share stays stopped' USING ERRCODE = '42501';\n            END IF;\n            RETURN NEW;\n        END\n        $reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_share_stop_guard() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_share_stop_guard() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS share_stop_guard ON artifact_shares",
    "CREATE TRIGGER share_stop_guard BEFORE UPDATE ON artifact_shares FOR EACH ROW EXECUTE FUNCTION reef_share_stop_guard()",
    "CREATE OR REPLACE FUNCTION public.reef_erase_person_shares() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            DELETE FROM public.artifact_shares WHERE created_by = OLD.id OR recipient_email = lower(OLD.email);\n            RETURN OLD;\n        END\n        $reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_erase_person_shares() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_erase_person_shares() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS erase_person_shares ON persons",
    "CREATE TRIGGER erase_person_shares BEFORE DELETE ON persons FOR EACH ROW EXECUTE FUNCTION reef_erase_person_shares()",
    "CREATE OR REPLACE FUNCTION public.reef_stop_departed_shares() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF TG_OP = 'DELETE' OR (OLD.role = 'member' AND\n                (NEW.role <> 'member' OR NEW.person_id <> OLD.person_id OR NEW.space_id <> OLD.space_id)) THEN\n                UPDATE public.artifact_shares s SET stopped_at = clock_timestamp() AT TIME ZONE 'UTC'\n                FROM public.artifacts a WHERE s.artifact_id = a.id AND a.space_id = OLD.space_id\n                    AND s.created_by = OLD.person_id AND s.stopped_at IS NULL;\n            END IF;\n            RETURN NULL;\n        END\n        $reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_stop_departed_shares() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_stop_departed_shares() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS stop_departed_shares ON memberships",
    "CREATE TRIGGER stop_departed_shares AFTER DELETE OR UPDATE ON memberships FOR EACH ROW EXECUTE FUNCTION reef_stop_departed_shares()",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "DROP FUNCTION IF EXISTS public.reef_link_artifact(text) CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_shared_artifact(uuid) CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_shared_artifacts() CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_edit_shared_artifact(uuid, integer, text, text, text) CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_artifact_block_guard() CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_share_stop_guard() CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_erase_person_shares() CASCADE",
    "DROP FUNCTION IF EXISTS public.reef_stop_departed_shares() CASCADE",
    "DROP TABLE artifact_shares",
    "ALTER TABLE artifacts DROP COLUMN shares_blocked_at",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('REVOKE SELECT, UPDATE ON artifacts FROM %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('REVOKE UPDATE (title, description, version, updated_at) ON artifacts FROM %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('REVOKE SELECT, INSERT ON artifact_versions, artifact_sources FROM %I', authz); END $authz$",
]


async def forwards() -> MigrationManager:
    """Install the table, policies and narrow functions atomically.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Create sharing with all its access checks in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove shares and their helpers while preserving every artifact."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
