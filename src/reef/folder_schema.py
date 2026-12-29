"""Row security and constraints for the folders of a space."""

from reef.limits import FOLDER_NAME_CHARS
from reef.rls import _EXECUTOR_ROLES

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


def statements() -> list[str]:
    """Return idempotent constraints, indexes, grants and policies for ``folders``.

    Folders belong to one space and follow the exact row-level security pattern
    of :class:`reef.models.Attachment` and :class:`reef.models.Engram`: any
    member of the space (viewer included) may read its folder tree, and only a
    full ``member`` may create, rename, move or delete folders in it.

    Composite foreign keys enforce at the database level that a folder's parent
    and the folder of a file or an artifact belong to the same space, while
    ``ON DELETE SET NULL (folder_id)`` returns them to Unsorted whenever a
    folder (or an ancestor folder that cascades to it) is deleted.

    :returns: SQL statements to apply after ``folders``,
        ``attachments.folder_id`` and ``artifacts.folder_id`` exist
    """
    read = "space_id IN (SELECT reef_space_ids())"
    write = "space_id IN (SELECT reef_member_space_ids())"
    result = [
        "CREATE INDEX IF NOT EXISTS folders_space_id ON folders (space_id)",
        "CREATE INDEX IF NOT EXISTS folders_parent_id ON folders (parent_id)",
        "CREATE INDEX IF NOT EXISTS attachments_folder_id ON attachments (folder_id)",
        "CREATE INDEX IF NOT EXISTS artifacts_folder_id ON artifacts (folder_id)",
        "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_parent_same_space",
        "ALTER TABLE attachments DROP CONSTRAINT IF EXISTS attachments_folder_same_space",
        "ALTER TABLE artifacts DROP CONSTRAINT IF EXISTS artifacts_folder_same_space",
        "ALTER TABLE items DROP CONSTRAINT IF EXISTS items_folder_same_space",
        "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_id_space",
        "ALTER TABLE folders ADD CONSTRAINT folders_id_space UNIQUE (id, space_id)",
        (
            "ALTER TABLE folders ADD CONSTRAINT folders_parent_same_space "
            "FOREIGN KEY (parent_id, space_id) REFERENCES folders (id, space_id) "
            "ON DELETE CASCADE ON UPDATE CASCADE"
        ),
        (
            "ALTER TABLE attachments ADD CONSTRAINT attachments_folder_same_space "
            "FOREIGN KEY (folder_id, space_id) REFERENCES folders (id, space_id) "
            "ON DELETE SET NULL (folder_id) ON UPDATE CASCADE"
        ),
        (
            "ALTER TABLE artifacts ADD CONSTRAINT artifacts_folder_same_space "
            "FOREIGN KEY (folder_id, space_id) REFERENCES folders (id, space_id) "
            "ON DELETE SET NULL (folder_id) ON UPDATE CASCADE"
        ),
        "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_not_own_parent",
        (
            "ALTER TABLE folders ADD CONSTRAINT folders_not_own_parent "
            "CHECK (parent_id IS NULL OR parent_id <> id)"
        ),
        "ALTER TABLE folders DROP CONSTRAINT IF EXISTS folders_name_sane",
        (
            "ALTER TABLE folders ADD CONSTRAINT folders_name_sane CHECK ("
            f"char_length(name) BETWEEN 1 AND {FOLDER_NAME_CHARS} "
            "AND name = btrim(name) "
            "AND name NOT IN ('.', '..') "
            "AND position('/' in name) = 0 "
            "AND position('\\' in name) = 0 "
            "AND name !~ '[[:cntrl:]]')"
        ),
        (
            "CREATE UNIQUE INDEX IF NOT EXISTS folders_sibling_name ON folders "
            f"(space_id, COALESCE(parent_id, '{_NIL_UUID}'::uuid), lower(name))"
        ),
        "ALTER TABLE folders ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE folders FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS folders_select ON folders",
        "DROP POLICY IF EXISTS folders_insert ON folders",
        "DROP POLICY IF EXISTS folders_update ON folders",
        "DROP POLICY IF EXISTS folders_delete ON folders",
        f"CREATE POLICY folders_select ON folders FOR SELECT USING ({read})",
        f"CREATE POLICY folders_insert ON folders FOR INSERT WITH CHECK ({write})",
        (
            f"CREATE POLICY folders_update ON folders FOR UPDATE "
            f"USING ({write}) WITH CHECK ({write})"
        ),
        f"CREATE POLICY folders_delete ON folders FOR DELETE USING ({write})",
    ]
    for role in _EXECUTOR_ROLES:
        result.append(
            f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON folders TO {role}; "
            "END IF; END $do$"
        )
    return result
