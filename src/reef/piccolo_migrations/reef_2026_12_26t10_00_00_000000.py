"""One row for every engram, file and artifact, kept by the database (RUG-217).

``items`` gets a row with the id, space and kind of each, and triggers keep it
that way. Nothing reads it yet. The previous release keeps working: it does not
know the table, and the triggers serve its writes too.

The rows are copied in the same transaction, after the triggers are in place, so
nothing written meanwhile is missed. The owner of the tables is subject to row
security as well and would copy nothing, so it is lifted from the owner for the
copy.

Reading and writing the three tables, and writing ``spaces``, waits until the
migration commits; the copy reads only ids. The three are locked first, and
completely: a save writes its engram before its space, so taking ``spaces``
first, or a weaker lock first, could leave the two waiting for each other. The
migration fails, and changes nothing, when it does not get a lock within five
seconds, when Postgres still finds a deadlock, or when the rows do not match
afterwards.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-26T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Items: what engrams, files and artifacts share"

#: Written out in full: what :mod:`reef.item_schema` says later must not change
#: what this migration did.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "LOCK TABLE engrams, attachments, artifacts IN ACCESS EXCLUSIVE MODE",
    "CREATE TABLE IF NOT EXISTS items (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), space_id UUID NOT NULL REFERENCES spaces(id) ON DELETE CASCADE ON UPDATE CASCADE, kind VARCHAR(20) NOT NULL DEFAULT '')",
    "ALTER TABLE items DROP CONSTRAINT IF EXISTS items_kind_known",
    "ALTER TABLE items ADD CONSTRAINT items_kind_known CHECK (kind IN ('engram', 'file', 'artifact'))",
    "CREATE INDEX IF NOT EXISTS items_space_id ON items (space_id)",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON items TO %I', authz); END $authz$",
    """CREATE OR REPLACE FUNCTION public.reef_keep_item() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                DELETE FROM public.items WHERE id = OLD.id;
            ELSIF TG_OP = 'UPDATE' THEN
                UPDATE public.items SET id = NEW.id, space_id = NEW.space_id WHERE id = OLD.id;
            ELSE
                INSERT INTO public.items (id, space_id, kind) VALUES (NEW.id, NEW.space_id, TG_ARGV[0]);
            END IF;
            RETURN NULL;
        END
        $reef$""",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_keep_item() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_keep_item() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS keep_item ON engrams",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON engrams FOR EACH ROW EXECUTE FUNCTION reef_keep_item('engram')",
    "DROP TRIGGER IF EXISTS keep_item ON attachments",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON attachments FOR EACH ROW EXECUTE FUNCTION reef_keep_item('file')",
    "DROP TRIGGER IF EXISTS keep_item ON artifacts",
    "CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_keep_item('artifact')",
    "ALTER TABLE items ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE items FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS items_select ON items",
    "CREATE POLICY items_select ON items FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
    "DROP POLICY IF EXISTS items_dream ON items",
    "CREATE POLICY items_dream ON items AS RESTRICTIVE FOR SELECT USING (kind <> 'engram' OR NULLIF(current_setting('app.dream_id', true), '') IS NULL OR (space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid AND space_id IN (SELECT id FROM spaces WHERE owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT ON items TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT ON items TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT ON items TO reef_probe; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT ON items TO rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT ON items TO rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT ON items TO rif_probe; END IF; END $do$",
    "ALTER TABLE engrams NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE attachments NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE artifacts NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE items NO FORCE ROW LEVEL SECURITY",
    "INSERT INTO items (id, space_id, kind) SELECT id, space_id, 'engram' AS kind FROM engrams UNION ALL SELECT id, space_id, 'file' FROM attachments UNION ALL SELECT id, space_id, 'artifact' FROM artifacts ON CONFLICT (id) DO NOTHING",
    "DO $do$ BEGIN IF EXISTS ((SELECT id, space_id, 'engram' AS kind FROM engrams UNION ALL SELECT id, space_id, 'file' FROM attachments UNION ALL SELECT id, space_id, 'artifact' FROM artifacts) EXCEPT SELECT id, space_id, kind FROM items) OR EXISTS (SELECT id, space_id, kind FROM items EXCEPT (SELECT id, space_id, 'engram' AS kind FROM engrams UNION ALL SELECT id, space_id, 'file' FROM attachments UNION ALL SELECT id, space_id, 'artifact' FROM artifacts)) THEN RAISE EXCEPTION 'items differ from engrams, files and artifacts'; END IF; END $do$",
    "ALTER TABLE engrams FORCE ROW LEVEL SECURITY",
    "ALTER TABLE attachments FORCE ROW LEVEL SECURITY",
    "ALTER TABLE artifacts FORCE ROW LEVEL SECURITY",
    "ALTER TABLE items FORCE ROW LEVEL SECURITY",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "DROP FUNCTION IF EXISTS reef_keep_item() CASCADE",
    "DROP TABLE IF EXISTS items",
]


async def forwards() -> MigrationManager:
    """Add the table, its rules, its triggers and its rows.

    :returns: the reversible migration; a rollback loses nothing, because every
        row follows from the three tables
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Do all of it in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove the triggers and the table."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
