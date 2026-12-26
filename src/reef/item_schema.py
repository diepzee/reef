"""The one row that engrams, files and artifacts have in common.

Each of the three is a thing kept in a space, and keeps its content in a table
of its own. ``items`` holds one row per thing, with the same id, so that
whatever applies to all of them can hang off one table and one set of rules.

**The database keeps it, not the code.** Triggers add, move and delete the row
together with its thing, also when a cascade deletes the thing. They run with
the rights of the helpers' owner, after the policies of the thing's own table
have allowed the write. The application's role can read, and change one column:
the tags of a file or an artifact, in a space where the person may write.

**Tags of an engram** stay on the engram, whose history holds them, and a trigger
copies them here. So every search for tags reads one table.

**A new kind** needs a table with ``id`` and ``space_id``, and a line in
:data:`TABLES_BY_KIND`.
"""

from reef.models import ItemKind
from reef.rls import _EXECUTOR_ROLES, PRINCIPAL, _for_authz
from reef.share_schema import _trigger

#: Which table holds the content of each kind.
TABLES_BY_KIND: dict[ItemKind, str] = {
    ItemKind.ENGRAM: "engrams",
    ItemKind.FILE: "attachments",
    ItemKind.ARTIFACT: "artifacts",
}

_KEEP = """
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
        """


_COPY_TAGS = """
        BEGIN
            UPDATE public.items SET tags = NEW.tags WHERE id = NEW.id AND tags IS DISTINCT FROM NEW.tags;
            RETURN NULL;
        END
        """

#: Weight A, as a title has, in both languages of :data:`reef.search.SEARCH_CONFIGS`.
#: ``log`` is left out: Reef puts it on every log, which the word must not find.
_INDEX_TAGS = """
        DECLARE words text := array_to_string(array_remove(NEW.tags, 'log'), ' ');
        BEGIN
            NEW.search_vector := setweight(to_tsvector('english', words) || to_tsvector('dutch', words), 'A');
            RETURN NEW;
        END
        """


def item_statements() -> list[str]:
    """Return idempotent DDL for the rules and triggers of ``items``.

    A dream sees only the engrams of its own space, by a policy on
    ``engrams``. The same limit stands here for the items of engrams.

    :returns: SQL statements to apply after ``items`` and the tables of
        :data:`TABLES_BY_KIND` exist, and after the policies of ``engrams``
    """
    kinds = ", ".join(f"'{kind.value}'" for kind in ItemKind)
    statements = [
        "ALTER TABLE items DROP CONSTRAINT IF EXISTS items_kind_known",
        f"ALTER TABLE items ADD CONSTRAINT items_kind_known CHECK (kind IN ({kinds}))",
        "CREATE INDEX IF NOT EXISTS items_space_id ON items (space_id)",
        _for_authz("GRANT SELECT, INSERT, UPDATE, DELETE ON items TO %I"),
        *_trigger("reef_keep_item", _KEEP),
        "ALTER TABLE items ADD COLUMN IF NOT EXISTS search_vector tsvector NOT NULL DEFAULT ''",
        *_trigger("reef_index_tags", _INDEX_TAGS, definer=False),
        "DROP TRIGGER IF EXISTS index_tags ON items",
        "CREATE TRIGGER index_tags BEFORE INSERT OR UPDATE OF tags ON items FOR EACH ROW EXECUTE FUNCTION reef_index_tags()",
        *_trigger("reef_copy_tags", _COPY_TAGS),
    ]
    for kind, table in TABLES_BY_KIND.items():
        statements += [
            f"DROP TRIGGER IF EXISTS keep_item ON {table}",
            (
                f"CREATE TRIGGER keep_item AFTER INSERT OR DELETE OR UPDATE OF id, space_id "
                f"ON {table} FOR EACH ROW EXECUTE FUNCTION reef_keep_item('{kind.value}')"
            ),
        ]
    # Triggers of one event run in the order of their names: the item is there.
    statements += [
        "DROP TRIGGER IF EXISTS keep_item_tags ON engrams",
        "CREATE TRIGGER keep_item_tags AFTER INSERT OR UPDATE OF tags ON engrams FOR EACH ROW EXECUTE FUNCTION reef_copy_tags()",
        "ALTER TABLE items ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE items FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS items_select ON items",
        "CREATE POLICY items_select ON items FOR SELECT USING (space_id IN (SELECT reef_space_ids()))",
        "DROP POLICY IF EXISTS items_update ON items",
        (
            "CREATE POLICY items_update ON items FOR UPDATE USING (kind <> 'engram' "
            "AND space_id IN (SELECT reef_member_space_ids()))"
        ),
        "DROP POLICY IF EXISTS items_dream ON items",
        (
            "CREATE POLICY items_dream ON items AS RESTRICTIVE FOR SELECT USING ("
            "kind <> 'engram' OR "
            "NULLIF(current_setting('app.dream_id', true), '') IS NULL OR "
            "(space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid AND "
            f"space_id IN (SELECT id FROM spaces WHERE owner_person_id = {PRINCIPAL})))"
        ),
    ]
    statements += [
        f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
        f"THEN GRANT SELECT, UPDATE (tags) ON items TO {role}; END IF; END $do$"
        for role in _EXECUTOR_ROLES
    ]
    return statements


def drop_item_triggers() -> list[str]:
    """Return DDL that takes the triggers and their function away.

    :returns: SQL statements to execute in order
    """
    return [
        f"DROP FUNCTION IF EXISTS {name}() CASCADE"
        for name in ("reef_keep_item", "reef_copy_tags", "reef_index_tags")
    ]
