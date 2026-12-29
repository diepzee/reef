"""One folder for every kind, with compatibility mirrors for older releases.

Rollback refuses to discard engram filing. Application rollback needs no
schema rollback: the previous release can use its existing folder columns.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-29T16:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Shared folders for engrams, files and artifacts"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "LOCK TABLE engrams, attachments, artifacts, items, folders IN ACCESS EXCLUSIVE MODE",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS folder_id UUID DEFAULT NULL REFERENCES folders(id) ON DELETE SET NULL ON UPDATE CASCADE",
    "ALTER TABLE items DROP CONSTRAINT IF EXISTS items_kind_known",
    "ALTER TABLE items ADD CONSTRAINT items_kind_known CHECK (kind IN ('engram', 'file', 'artifact'))",
    "CREATE INDEX IF NOT EXISTS items_space_id ON items (space_id)",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON items TO reef_authz",
    "CREATE OR REPLACE FUNCTION public.reef_keep_item() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF TG_OP = 'DELETE' THEN\n                DELETE FROM public.items WHERE id = OLD.id;\n            ELSIF TG_OP = 'UPDATE' THEN\n                UPDATE public.items SET id = NEW.id,\n                    folder_id = CASE WHEN space_id <> NEW.space_id THEN NULL ELSE folder_id END,\n                    space_id = NEW.space_id WHERE id = OLD.id;\n            ELSE\n                INSERT INTO public.items (id, space_id, kind) VALUES (NEW.id, NEW.space_id, TG_ARGV[0]);\n            END IF;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_keep_item() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_keep_item() FROM PUBLIC",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS search_vector tsvector NOT NULL DEFAULT ''",
    "CREATE OR REPLACE FUNCTION public.reef_index_tags() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        DECLARE words text := array_to_string(array_remove(NEW.tags, 'log'), ' ');\n        BEGIN\n            NEW.search_vector := setweight(to_tsvector('english', words) || to_tsvector('dutch', words), 'A');\n            RETURN NEW;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_index_tags() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_index_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS index_tags ON items",
    "CREATE TRIGGER index_tags BEFORE INSERT OR UPDATE OF tags ON items FOR EACH ROW EXECUTE FUNCTION reef_index_tags()",
    "CREATE OR REPLACE FUNCTION public.reef_copy_tags() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            UPDATE public.items SET tags = NEW.tags WHERE id = NEW.id AND tags IS DISTINCT FROM NEW.tags;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_copy_tags() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_copy_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS keep_item ON engrams",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON engrams FOR EACH ROW EXECUTE FUNCTION reef_keep_item('engram')",
    "DROP TRIGGER IF EXISTS keep_item ON attachments",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON attachments FOR EACH ROW EXECUTE FUNCTION reef_keep_item('file')",
    "DROP TRIGGER IF EXISTS keep_item ON artifacts",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_keep_item('artifact')",
    "DROP TRIGGER IF EXISTS keep_item_tags ON engrams",
    "CREATE TRIGGER keep_item_tags AFTER INSERT OR UPDATE OF tags ON engrams FOR EACH ROW EXECUTE FUNCTION reef_copy_tags()",
    "ALTER TABLE items ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE items FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS items_select ON items",
    "CREATE POLICY items_select ON items FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
    "DROP POLICY IF EXISTS items_update ON items",
    "CREATE POLICY items_update ON items FOR UPDATE USING (space_id IN (SELECT reef_member_space_ids()))",
    "DROP POLICY IF EXISTS items_dream ON items",
    "CREATE POLICY items_dream ON items AS RESTRICTIVE FOR SELECT USING (kind <> 'engram' OR NULLIF(current_setting('app.dream_id', true), '') IS NULL OR (space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid AND space_id IN (SELECT id FROM spaces WHERE owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, UPDATE (tags, folder_id) ON items TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, UPDATE (tags, folder_id) ON items TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, UPDATE (tags, folder_id) ON items TO reef_probe; END IF; END $do$",
    "GRANT UPDATE (folder_id) ON attachments, artifacts TO reef_authz",
    "CREATE INDEX IF NOT EXISTS items_folder_id ON items (folder_id)",
    "ALTER TABLE items DROP CONSTRAINT IF EXISTS items_folder_same_space",
    "ALTER TABLE items ADD CONSTRAINT items_folder_same_space FOREIGN KEY (folder_id, space_id) REFERENCES folders (id, space_id) ON DELETE SET NULL (folder_id) ON UPDATE CASCADE",
    "CREATE OR REPLACE FUNCTION public.reef_guard_engram_tags() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF NEW.kind = 'engram' AND NEW.tags IS DISTINCT FROM OLD.tags\n                AND NOT EXISTS (SELECT 1 FROM public.engrams WHERE id = NEW.id AND tags = NEW.tags) THEN\n                RAISE EXCEPTION 'Engram tags require a versioned write' USING ERRCODE = '42501';\n            END IF;\n            RETURN NEW;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_guard_engram_tags() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_guard_engram_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS guard_engram_tags ON items",
    "CREATE TRIGGER guard_engram_tags BEFORE UPDATE OF tags ON items FOR EACH ROW EXECUTE FUNCTION reef_guard_engram_tags()",
    "CREATE OR REPLACE FUNCTION public.reef_copy_folder_to_item() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            UPDATE public.items SET folder_id = NEW.folder_id\n            WHERE id = NEW.id AND folder_id IS DISTINCT FROM NEW.folder_id;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_copy_folder_to_item() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_copy_folder_to_item() FROM PUBLIC",
    "CREATE OR REPLACE FUNCTION public.reef_copy_folder_from_item() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF NEW.kind = 'file' THEN\n                UPDATE public.attachments SET folder_id = NEW.folder_id\n                WHERE id = NEW.id AND folder_id IS DISTINCT FROM NEW.folder_id;\n            ELSIF NEW.kind = 'artifact' THEN\n                UPDATE public.artifacts SET folder_id = NEW.folder_id\n                WHERE id = NEW.id AND folder_id IS DISTINCT FROM NEW.folder_id;\n            END IF;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_copy_folder_from_item() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_copy_folder_from_item() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS copy_folder_from_item ON items",
    "CREATE TRIGGER copy_folder_from_item AFTER UPDATE OF folder_id ON items FOR EACH ROW EXECUTE FUNCTION reef_copy_folder_from_item()",
    "DROP TRIGGER IF EXISTS keep_item_folder ON attachments",
    "CREATE TRIGGER keep_item_folder AFTER INSERT OR UPDATE OF folder_id ON attachments FOR EACH ROW EXECUTE FUNCTION reef_copy_folder_to_item()",
    "DROP TRIGGER IF EXISTS keep_item_folder ON artifacts",
    "CREATE TRIGGER keep_item_folder AFTER INSERT OR UPDATE OF folder_id ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_copy_folder_to_item()",
    "ALTER TABLE attachments NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE artifacts NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE items NO FORCE ROW LEVEL SECURITY",
    "UPDATE items SET folder_id = a.folder_id FROM attachments a WHERE items.id = a.id",
    "UPDATE items SET folder_id = a.folder_id FROM artifacts a WHERE items.id = a.id",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM items JOIN (SELECT id,folder_id FROM attachments UNION ALL SELECT id,folder_id FROM artifacts) a USING(id) WHERE items.folder_id IS DISTINCT FROM a.folder_id) THEN RAISE EXCEPTION 'item filing differs from existing filing'; END IF; END $$",
    "ALTER TABLE attachments FORCE ROW LEVEL SECURITY",
    "ALTER TABLE artifacts FORCE ROW LEVEL SECURITY",
    "ALTER TABLE items FORCE ROW LEVEL SECURITY",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "LOCK TABLE engrams, attachments, artifacts, items, folders IN ACCESS EXCLUSIVE MODE",
    "ALTER TABLE items NO FORCE ROW LEVEL SECURITY",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM items WHERE kind = 'engram' AND folder_id IS NOT NULL) THEN RAISE EXCEPTION 'Unfile engrams before rolling back their folder column; the previous app release can run on this schema without rollback'; END IF; END $$",
    "DROP FUNCTION IF EXISTS reef_guard_engram_tags() CASCADE",
    "DROP FUNCTION IF EXISTS reef_copy_folder_to_item() CASCADE",
    "DROP FUNCTION IF EXISTS reef_copy_folder_from_item() CASCADE",
    "ALTER TABLE items DROP CONSTRAINT IF EXISTS items_kind_known",
    "ALTER TABLE items ADD CONSTRAINT items_kind_known CHECK (kind IN ('engram', 'file', 'artifact'))",
    "CREATE INDEX IF NOT EXISTS items_space_id ON items (space_id)",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON items TO reef_authz",
    "CREATE OR REPLACE FUNCTION public.reef_keep_item() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF TG_OP = 'DELETE' THEN\n                DELETE FROM public.items WHERE id = OLD.id;\n            ELSIF TG_OP = 'UPDATE' THEN\n                UPDATE public.items SET id = NEW.id, space_id = NEW.space_id WHERE id = OLD.id;\n            ELSE\n                INSERT INTO public.items (id, space_id, kind) VALUES (NEW.id, NEW.space_id, TG_ARGV[0]);\n            END IF;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_keep_item() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_keep_item() FROM PUBLIC",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS search_vector tsvector NOT NULL DEFAULT ''",
    "CREATE OR REPLACE FUNCTION public.reef_index_tags() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        DECLARE words text := array_to_string(array_remove(NEW.tags, 'log'), ' ');\n        BEGIN\n            NEW.search_vector := setweight(to_tsvector('english', words) || to_tsvector('dutch', words), 'A');\n            RETURN NEW;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_index_tags() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_index_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS index_tags ON items",
    "CREATE TRIGGER index_tags BEFORE INSERT OR UPDATE OF tags ON items FOR EACH ROW EXECUTE FUNCTION reef_index_tags()",
    "CREATE OR REPLACE FUNCTION public.reef_copy_tags() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            UPDATE public.items SET tags = NEW.tags WHERE id = NEW.id AND tags IS DISTINCT FROM NEW.tags;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_copy_tags() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_copy_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS keep_item ON engrams",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON engrams FOR EACH ROW EXECUTE FUNCTION reef_keep_item('engram')",
    "DROP TRIGGER IF EXISTS keep_item ON attachments",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON attachments FOR EACH ROW EXECUTE FUNCTION reef_keep_item('file')",
    "DROP TRIGGER IF EXISTS keep_item ON artifacts",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_keep_item('artifact')",
    "DROP TRIGGER IF EXISTS keep_item_tags ON engrams",
    "CREATE TRIGGER keep_item_tags AFTER INSERT OR UPDATE OF tags ON engrams FOR EACH ROW EXECUTE FUNCTION reef_copy_tags()",
    "ALTER TABLE items ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE items FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS items_select ON items",
    "CREATE POLICY items_select ON items FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
    "DROP POLICY IF EXISTS items_update ON items",
    "CREATE POLICY items_update ON items FOR UPDATE USING (kind <> 'engram' AND space_id IN (SELECT reef_member_space_ids()))",
    "DROP POLICY IF EXISTS items_dream ON items",
    "CREATE POLICY items_dream ON items AS RESTRICTIVE FOR SELECT USING (kind <> 'engram' OR NULLIF(current_setting('app.dream_id', true), '') IS NULL OR (space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid AND space_id IN (SELECT id FROM spaces WHERE owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, UPDATE (tags) ON items TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, UPDATE (tags) ON items TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, UPDATE (tags) ON items TO reef_probe; END IF; END $do$",
    "ALTER TABLE items DROP COLUMN folder_id",
    "REVOKE UPDATE (folder_id) ON attachments, artifacts FROM reef_authz",
]


async def forwards() -> MigrationManager:
    """Install the frozen schema changes atomically."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
