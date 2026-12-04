"""Dream journal, revision channel, checked link undo and row security.

Frozen SQL: replaying this migration never imports current policy or model code.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-04T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "dream journal and guarded undo"

STATEMENTS = [
    "ALTER TABLE links ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1",
    (
        'CREATE TABLE IF NOT EXISTS "dreams" ("id" UUID PRIMARY KEY NOT NULL DEFAULT gen_random_uuid(), '
        '"person_id" UUID REFERENCES "persons" ("id") ON DELETE CASCADE ON UPDATE CASCADE DEFAULT null, '
        '"started_at" TIMESTAMP NOT NULL DEFAULT current_timestamp, "applied_at" TIMESTAMP DEFAULT null, '
        '"checked_at" TIMESTAMP DEFAULT null, "late_checked_at" TIMESTAMP DEFAULT null, "status" '
        "VARCHAR(255) NOT NULL DEFAULT 'planning', \"allowed_kinds\" VARCHAR(255)[] NOT NULL DEFAULT "
        '\'{}\', "search_use_pairs" INTEGER NOT NULL DEFAULT 0, "max_actions" INTEGER NOT NULL DEFAULT '
        '200, "small_cap" INTEGER NOT NULL DEFAULT 10, "reason_code" VARCHAR(255) DEFAULT null)'
    ),
    (
        'CREATE TABLE IF NOT EXISTS "dream_actions" ("id" UUID PRIMARY KEY NOT NULL DEFAULT '
        'gen_random_uuid(), "dream_id" UUID REFERENCES "dreams" ("id") ON DELETE CASCADE ON UPDATE '
        'CASCADE DEFAULT null, "position" INTEGER NOT NULL DEFAULT 0, "kind" VARCHAR(255) NOT NULL '
        'DEFAULT \'\', "space_id" UUID REFERENCES "spaces" ("id") ON DELETE CASCADE ON UPDATE CASCADE '
        'DEFAULT null, "engram_id" UUID DEFAULT null, "link_id" UUID DEFAULT null, "revision_before" UUID '
        'DEFAULT null, "revision_after" UUID DEFAULT null, "version_before" INTEGER DEFAULT null, '
        '"version_after" INTEGER DEFAULT null, "source_ids" UUID[] NOT NULL DEFAULT \'{}\', "merged_into" '
        'UUID DEFAULT null, "link_status_before" VARCHAR(255) DEFAULT null, "link_status_after" '
        'VARCHAR(255) DEFAULT null, "created_at" TIMESTAMP NOT NULL DEFAULT current_timestamp, '
        '"undone_at" TIMESTAMP DEFAULT null, "undone_by" UUID DEFAULT null, "undo_note" VARCHAR(255) '
        "DEFAULT null)"
    ),
    'CREATE INDEX IF NOT EXISTS dream_actions_dream_id ON "dream_actions" USING btree ("dream_id")',
    'CREATE INDEX IF NOT EXISTS dream_actions_space_id ON "dream_actions" USING btree ("space_id")',
    "ALTER TABLE links DROP CONSTRAINT IF EXISTS links_kind_known",
    (
        "ALTER TABLE links ADD CONSTRAINT links_kind_known CHECK (kind IN ('references', 'supersedes', "
        "'contradicts', 'derived_from', 'about', 'part_of'))"
    ),
    "ALTER TABLE links DROP CONSTRAINT IF EXISTS links_source_known",
    (
        "ALTER TABLE links ADD CONSTRAINT links_source_known CHECK (source IN ('author', 'wikilink', "
        "'dream', 'import'))"
    ),
    "ALTER TABLE links DROP CONSTRAINT IF EXISTS links_status_known",
    (
        "ALTER TABLE links ADD CONSTRAINT links_status_known CHECK (status IN ('active', 'proposed', "
        "'rejected', 'superseded'))"
    ),
    "ALTER TABLE links DROP CONSTRAINT IF EXISTS links_not_to_itself",
    "ALTER TABLE links ADD CONSTRAINT links_not_to_itself CHECK (from_engram_id <> to_engram_id)",
    (
        "CREATE UNIQUE INDEX IF NOT EXISTS links_one_active ON links (from_engram_id, to_engram_id, kind) "
        "WHERE status = 'active'"
    ),
    "CREATE INDEX IF NOT EXISTS links_inbound ON links (to_engram_id) WHERE status = 'active'",
    "ALTER TABLE links ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE links FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS links_select ON links",
    "DROP POLICY IF EXISTS links_insert ON links",
    (
        "CREATE POLICY links_select ON links FOR SELECT USING (from_engram_id IN (SELECT id FROM engrams) "
        "AND to_engram_id IN (SELECT id FROM engrams))"
    ),
    (
        "CREATE POLICY links_insert ON links FOR INSERT WITH CHECK (from_engram_id IN (SELECT id FROM "
        "engrams WHERE space_id IN (SELECT reef_member_space_ids())) AND to_engram_id IN (SELECT id FROM "
        "engrams) AND (kind <> 'supersedes' OR to_engram_id IN (SELECT id FROM engrams WHERE space_id IN "
        "(SELECT reef_member_space_ids()))) AND author_id = NULLIF(current_setting('app.person_id', "
        "true), '')::uuid AND (NOT EXISTS (SELECT 1 FROM engrams t JOIN spaces c ON c.id = t.space_id "
        "WHERE t.id = links.to_engram_id AND c.kind = 'personal') OR EXISTS (SELECT 1 FROM engrams f JOIN "
        "spaces c ON c.id = f.space_id WHERE f.id = links.from_engram_id AND c.kind = 'personal')))"
    ),
    (
        "CREATE OR REPLACE FUNCTION reef_retire_links(p_engram uuid) RETURNS void LANGUAGE sql VOLATILE "
        "SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$\n"
        "    UPDATE links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP\n"
        "    FROM engrams p\n"
        "    WHERE p.id = p_engram\n"
        "      AND l.from_engram_id = p.id\n"
        "      AND p.space_id IN (\n"
        "          SELECT space_id FROM memberships\n"
        "          WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = "
        "'member'\n"
        "      )\n"
        "      AND l.source = 'wikilink'\n"
        "      AND l.status = 'active'\n"
        "      AND NOT (l.target_text = ANY (COALESCE(p.reference_targets, '{}')))\n"
        "$reef$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('ALTER FUNCTION reef_retire_links(p_engram uuid) OWNER TO %I', authz); END "
        "$authz$"
    ),
    "REVOKE ALL ON FUNCTION reef_retire_links(p_engram uuid) FROM PUBLIC",
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON engrams TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON memberships TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON links TO %I', authz); END $authz$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_links(p_engram uuid) TO reef_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_links(p_engram uuid) TO reef'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE "
        "'GRANT EXECUTE ON FUNCTION reef_retire_links(p_engram uuid) TO reef_probe'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_links(p_engram uuid) TO rif_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_links(p_engram uuid) TO rif'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_links(p_engram uuid) TO rif_probe'; END IF; END $do$"
    ),
    (
        "CREATE OR REPLACE FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) "
        "RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, "
        "pg_temp AS $reef$\n"
        "    UPDATE links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP\n"
        "    FROM engrams p\n"
        "    WHERE p.id = p_engram\n"
        "      AND l.from_engram_id = p.id\n"
        "      AND p.space_id IN (\n"
        "          SELECT space_id FROM memberships\n"
        "          WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = "
        "'member'\n"
        "      )\n"
        "      AND l.source IN ('author', 'dream')\n"
        "      AND l.kind = p_kind\n"
        "      AND l.status = 'active'\n"
        "      AND NOT (l.to_engram_id = ANY (COALESCE(p_keep, '{}'::uuid[])))\n"
        "      AND l.to_engram_id IN (\n"
        "          SELECT e.id FROM engrams e JOIN memberships m ON m.space_id = e.space_id\n"
        "          WHERE m.person_id = NULLIF(current_setting('app.person_id', true), '')::uuid\n"
        "      )\n"
        "$reef$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('ALTER FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep "
        "uuid[]) OWNER TO %I', authz); END $authz$"
    ),
    (
        "REVOKE ALL ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) FROM "
        "PUBLIC"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON engrams TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON memberships TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON links TO %I', authz); END $authz$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) TO "
        "reef_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) TO reef'; "
        "END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE "
        "'GRANT EXECUTE ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) TO "
        "reef_probe'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) TO "
        "rif_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) TO rif'; "
        "END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) TO "
        "rif_probe'; END IF; END $do$"
    ),
    "ALTER TABLE dreams ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE dreams FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS dreams_owner ON dreams",
    (
        "CREATE POLICY dreams_owner ON dreams USING (person_id = NULLIF(current_setting('app.person_id', "
        "true), '')::uuid) WITH CHECK (person_id = NULLIF(current_setting('app.person_id', true), "
        "'')::uuid)"
    ),
    "ALTER TABLE dream_actions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE dream_actions FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS dream_actions_read ON dream_actions",
    (
        "CREATE POLICY dream_actions_read ON dream_actions FOR SELECT USING (space_id IN (SELECT "
        "reef_space_ids()))"
    ),
    "DROP POLICY IF EXISTS dream_actions_insert ON dream_actions",
    (
        "CREATE POLICY dream_actions_insert ON dream_actions FOR INSERT WITH CHECK (space_id IN (SELECT "
        "reef_member_space_ids()) AND dream_id IN (SELECT id FROM dreams) AND space_id IN (SELECT id FROM "
        "spaces WHERE owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid))"
    ),
    "DROP POLICY IF EXISTS dream_actions_undo ON dream_actions",
    (
        "CREATE POLICY dream_actions_undo ON dream_actions FOR UPDATE USING (space_id IN (SELECT "
        "reef_member_space_ids())) WITH CHECK (space_id IN (SELECT reef_member_space_ids()))"
    ),
    "CREATE UNIQUE INDEX IF NOT EXISTS dream_actions_order ON dream_actions (dream_id, position)",
    "ALTER TABLE dream_actions DROP CONSTRAINT IF EXISTS dream_actions_kind",
    (
        "ALTER TABLE dream_actions ADD CONSTRAINT dream_actions_kind CHECK (kind IN ('create', 'rewrite', "
        "'link', 'unlink'))"
    ),
    "ALTER TABLE dreams DROP CONSTRAINT IF EXISTS dreams_status",
    (
        "ALTER TABLE dreams ADD CONSTRAINT dreams_status CHECK (status IN ('planning', 'applied', "
        "'checked', 'refused', 'undone', 'partly_undone'))"
    ),
    "ALTER TABLE revisions DROP CONSTRAINT IF EXISTS revisions_channel_known",
    (
        "ALTER TABLE revisions ADD CONSTRAINT revisions_channel_known CHECK (channel IS NULL OR channel "
        "IN ('assistant', 'person', 'system', 'dream'))"
    ),
    (
        "CREATE OR REPLACE FUNCTION reef_dream_revision() RETURNS trigger\n"
        "        LANGUAGE plpgsql SET search_path = public, pg_catalog AS $$\n"
        "        BEGIN\n"
        "          IF NULLIF(current_setting('app.dream_id', true), '') IS NOT NULL THEN\n"
        "            IF NOT EXISTS (SELECT 1 FROM dreams WHERE id =\n"
        "              current_setting('app.dream_id')::uuid AND status = 'planning') THEN\n"
        "              RAISE EXCEPTION 'dream_not_planning';\n"
        "            END IF;\n"
        "            NEW.channel := 'dream';\n"
        "          ELSIF NEW.channel = 'dream' THEN\n"
        "            RAISE EXCEPTION 'dream_transaction_required';\n"
        "          END IF;\n"
        "          RETURN NEW;\n"
        "        END $$"
    ),
    "DROP TRIGGER IF EXISTS dream_revision ON revisions",
    (
        "CREATE TRIGGER dream_revision BEFORE INSERT ON revisions FOR EACH ROW EXECUTE FUNCTION "
        "reef_dream_revision()"
    ),
    (
        "CREATE OR REPLACE FUNCTION reef_link_version() RETURNS trigger\n"
        "        LANGUAGE plpgsql SET search_path = public, pg_catalog AS $$\n"
        "        BEGIN NEW.version := OLD.version + 1; RETURN NEW; END $$"
    ),
    "DROP TRIGGER IF EXISTS link_version ON links",
    (
        "CREATE TRIGGER link_version BEFORE UPDATE ON links FOR EACH ROW EXECUTE FUNCTION "
        "reef_link_version()"
    ),
    "DROP POLICY IF EXISTS dream_owner_write ON engrams",
    (
        "CREATE POLICY dream_owner_write ON engrams AS RESTRICTIVE FOR ALL USING "
        "(NULLIF(current_setting('app.dream_id', true), '') IS NULL OR space_id IN (SELECT id FROM spaces "
        "WHERE owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid))"
    ),
    (
        "CREATE OR REPLACE FUNCTION reef_dream_remove(p_action uuid) RETURNS boolean LANGUAGE plpgsql "
        "VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$DECLARE a "
        "dream_actions%ROWTYPE; current_version integer;\n"
        "            BEGIN\n"
        "              SELECT * INTO a FROM dream_actions WHERE id = p_action AND kind = 'create'\n"
        "                AND undone_at IS NULL AND space_id IN (SELECT space_id FROM memberships\n"
        "                WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND "
        "role = 'member') FOR UPDATE;\n"
        "              IF NOT FOUND THEN RETURN false; END IF;\n"
        "              SELECT version INTO current_version FROM engrams\n"
        "                WHERE id = a.engram_id AND space_id = a.space_id FOR UPDATE;\n"
        "              IF NOT FOUND OR current_version <> a.version_after THEN RETURN false; END IF;\n"
        "              IF EXISTS (SELECT 1 FROM links l WHERE\n"
        "                  (l.from_engram_id = a.engram_id OR l.to_engram_id = a.engram_id)\n"
        "                  AND (l.status = 'active' OR NOT EXISTS (SELECT 1 FROM dream_actions da\n"
        "                    WHERE da.dream_id = a.dream_id AND da.link_id = l.id AND da.undone_at IS NOT "
        "NULL)))\n"
        "                OR EXISTS (SELECT 1 FROM attachments WHERE engram_id = a.engram_id)\n"
        "              THEN RETURN false; END IF;\n"
        "              DELETE FROM revisions WHERE engram_id = a.engram_id;\n"
        "              DELETE FROM engrams WHERE id = a.engram_id;\n"
        "              UPDATE spaces SET version = version + 1 WHERE id = a.space_id;\n"
        "              UPDATE dream_actions SET undone_at = LOCALTIMESTAMP,\n"
        "                undone_by = NULLIF(current_setting('app.person_id', true), '')::uuid, undo_note "
        "= 'undone' WHERE id = a.id;\n"
        "              RETURN true;\n"
        "            END$reef$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('ALTER FUNCTION reef_dream_remove(p_action uuid) OWNER TO %I', authz); END "
        "$authz$"
    ),
    "REVOKE ALL ON FUNCTION reef_dream_remove(p_action uuid) FROM PUBLIC",
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON memberships TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON links TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON attachments TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON dream_actions TO %I', authz); END "
        "$authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON revisions TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON engrams TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON spaces TO %I', authz); END $authz$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_remove(p_action uuid) TO reef_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_remove(p_action uuid) TO reef'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE "
        "'GRANT EXECUTE ON FUNCTION reef_dream_remove(p_action uuid) TO reef_probe'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_remove(p_action uuid) TO rif_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_remove(p_action uuid) TO rif'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_remove(p_action uuid) TO rif_probe'; END IF; END $do$"
    ),
    (
        "CREATE OR REPLACE FUNCTION reef_dream_link(p_action uuid, p_undo boolean) RETURNS boolean "
        "LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS "
        "$reef$DECLARE a dream_actions%ROWTYPE; changed integer;\n"
        "            BEGIN\n"
        "              SELECT * INTO a FROM dream_actions WHERE id = p_action\n"
        "                AND space_id IN (SELECT space_id FROM memberships WHERE\n"
        "                  person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role "
        "= 'member');\n"
        "              IF NOT FOUND OR a.undone_at IS NOT NULL THEN RETURN false; END IF;\n"
        "              IF NOT p_undo AND NOT EXISTS (SELECT 1 FROM dreams WHERE\n"
        "                id = a.dream_id AND person_id = NULLIF(current_setting('app.person_id', true), "
        "'')::uuid AND status = 'planning'\n"
        "                AND id::text = current_setting('app.dream_id', true)) THEN\n"
        "                RETURN false;\n"
        "              END IF;\n"
        "              UPDATE links SET status = CASE WHEN p_undo THEN\n"
        "                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END,\n"
        "                superseded_at = CASE WHEN (CASE WHEN p_undo THEN\n"
        "                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END)\n"
        "                = 'active' THEN NULL ELSE LOCALTIMESTAMP END\n"
        "              WHERE id = a.link_id AND version = CASE WHEN p_undo THEN\n"
        "                a.version_after ELSE a.version_before END\n"
        "                AND from_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id)\n"
        "                AND to_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id);\n"
        "              GET DIAGNOSTICS changed = ROW_COUNT;\n"
        "              RETURN changed = 1;\n"
        "            END$reef$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('ALTER FUNCTION reef_dream_link(p_action uuid, p_undo boolean) OWNER TO %I', "
        "authz); END $authz$"
    ),
    "REVOKE ALL ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) FROM PUBLIC",
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON dream_actions TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON dreams TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON memberships TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT ON engrams TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = "
        "'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN "
        "EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON links TO %I', authz); END $authz$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) TO reef_app'; END IF; END "
        "$do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) TO reef'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE "
        "'GRANT EXECUTE ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) TO reef_probe'; END "
        "IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) TO rif_app'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) TO rif'; END IF; END $do$"
    ),
    (
        "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT "
        "EXECUTE ON FUNCTION reef_dream_link(p_action uuid, p_undo boolean) TO rif_probe'; END IF; END "
        "$do$"
    ),
    (
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, "
        "INSERT, UPDATE, DELETE ON dreams TO reef_app; GRANT SELECT, INSERT ON dream_actions TO reef_app; "
        "REVOKE UPDATE ON dream_actions FROM reef_app; GRANT UPDATE (undone_at, undone_by, undo_note) ON "
        "dream_actions TO reef_app; END IF; END $$"
    ),
    (
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, "
        "UPDATE, DELETE ON dreams TO reef; GRANT SELECT, INSERT ON dream_actions TO reef; REVOKE UPDATE "
        "ON dream_actions FROM reef; GRANT UPDATE (undone_at, undone_by, undo_note) ON dream_actions TO "
        "reef; END IF; END $$"
    ),
    (
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, "
        "INSERT, UPDATE, DELETE ON dreams TO reef_probe; GRANT SELECT, INSERT ON dream_actions TO "
        "reef_probe; REVOKE UPDATE ON dream_actions FROM reef_probe; GRANT UPDATE (undone_at, undone_by, "
        "undo_note) ON dream_actions TO reef_probe; END IF; END $$"
    ),
    (
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, "
        "INSERT, UPDATE, DELETE ON dreams TO rif_app; GRANT SELECT, INSERT ON dream_actions TO rif_app; "
        "REVOKE UPDATE ON dream_actions FROM rif_app; GRANT UPDATE (undone_at, undone_by, undo_note) ON "
        "dream_actions TO rif_app; END IF; END $$"
    ),
    (
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, "
        "UPDATE, DELETE ON dreams TO rif; GRANT SELECT, INSERT ON dream_actions TO rif; REVOKE UPDATE ON "
        "dream_actions FROM rif; GRANT UPDATE (undone_at, undone_by, undo_note) ON dream_actions TO rif; "
        "END IF; END $$"
    ),
    (
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, "
        "INSERT, UPDATE, DELETE ON dreams TO rif_probe; GRANT SELECT, INSERT ON dream_actions TO "
        "rif_probe; REVOKE UPDATE ON dream_actions FROM rif_probe; GRANT UPDATE (undone_at, undone_by, "
        "undo_note) ON dream_actions TO rif_probe; END IF; END $$"
    ),
]


async def forwards() -> MigrationManager:
    """Install the journal and its security boundary atomically.

    :returns: the configured migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the frozen statements together."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
