"""Tags on the shared row of engrams, files and artifacts (RUG-217).

``items`` gets ``tags`` and a ``search_vector`` of them. The tags of engrams are
copied, and a trigger keeps the copy. A person who may write in a space may set
the tags of its files and artifacts, and no other column.

The previous release keeps working: it reads neither column, and the triggers
serve its writes too.

The owner of the tables is subject to row security and would copy nothing, so
it is lifted from the owner for the copy. Reading and writing ``engrams`` and
``items`` waits until the migration commits. Both are locked first, in the order
in which saving an engram uses them, so such a save under way finishes. Saving
an artifact can use them the other way round; Postgres then cancels one of the
two. The migration fails, and changes nothing, when it is the one, when it does
not get a lock within five seconds, or when the tags do not match afterwards.
It can be run again.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-26T14:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Items: tags and their search vector"

#: Written out in full: what :mod:`reef.item_schema` says later must not change
#: what this migration did.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "LOCK TABLE engrams, items IN ACCESS EXCLUSIVE MODE",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS tags VARCHAR[] NOT NULL DEFAULT '{}'",
    "ALTER TABLE items ADD COLUMN IF NOT EXISTS search_vector tsvector NOT NULL DEFAULT ''",
    """CREATE OR REPLACE FUNCTION public.reef_index_tags() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$
        DECLARE words text := array_to_string(array_remove(NEW.tags, 'log'), ' ');
        BEGIN
            NEW.search_vector := setweight(to_tsvector('english', words) || to_tsvector('dutch', words), 'A');
            RETURN NEW;
        END
        $reef$""",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_index_tags() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_index_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS index_tags ON items",
    "CREATE TRIGGER index_tags BEFORE INSERT OR UPDATE OF tags ON items FOR EACH ROW EXECUTE FUNCTION reef_index_tags()",
    """CREATE OR REPLACE FUNCTION public.reef_copy_tags() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
        BEGIN
            UPDATE public.items SET tags = NEW.tags WHERE id = NEW.id AND tags IS DISTINCT FROM NEW.tags;
            RETURN NULL;
        END
        $reef$""",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_copy_tags() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_copy_tags() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS keep_item_tags ON engrams",
    "CREATE TRIGGER keep_item_tags AFTER INSERT OR UPDATE OF tags ON engrams FOR EACH ROW EXECUTE FUNCTION reef_copy_tags()",
    "DROP POLICY IF EXISTS items_update ON items",
    "CREATE POLICY items_update ON items FOR UPDATE USING (kind <> 'engram' AND space_id IN (SELECT reef_member_space_ids()))",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, UPDATE (tags) ON items TO reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, UPDATE (tags) ON items TO reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, UPDATE (tags) ON items TO reef_probe; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, UPDATE (tags) ON items TO rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, UPDATE (tags) ON items TO rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, UPDATE (tags) ON items TO rif_probe; END IF; END $do$",
    "ALTER TABLE engrams NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE items NO FORCE ROW LEVEL SECURITY",
    "UPDATE items SET tags = engrams.tags FROM engrams WHERE engrams.id = items.id AND engrams.tags IS DISTINCT FROM items.tags",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM engrams LEFT JOIN items ON items.id = engrams.id WHERE items.tags IS DISTINCT FROM engrams.tags) THEN RAISE EXCEPTION 'the tags of items differ from those of engrams'; END IF; END $do$",
    "ALTER TABLE engrams FORCE ROW LEVEL SECURITY",
    "ALTER TABLE items FORCE ROW LEVEL SECURITY",
]

#: Loses the tags of files and artifacts. Those of engrams are on the engrams.
BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "LOCK TABLE engrams, items IN ACCESS EXCLUSIVE MODE",
    "DROP FUNCTION IF EXISTS reef_copy_tags() CASCADE",
    "DROP FUNCTION IF EXISTS reef_index_tags() CASCADE",
    "DROP POLICY IF EXISTS items_update ON items",
    "ALTER TABLE items DROP COLUMN IF EXISTS tags, DROP COLUMN IF EXISTS search_vector",
]


async def forwards() -> MigrationManager:
    """Add the tags, their search vector, their rules and the copies.

    :returns: the reversible migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Do all of it in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Remove the triggers and the columns."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
