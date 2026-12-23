"""Row security, constraints and the search column for artifacts."""

from reef.models import ArtifactKind
from reef.search import _vector

#: Production's role, the owner in local development, and the test stand-in.
_ROLES = ("reef_app", "reef", "reef_probe")

_READ = "space_id IN (SELECT reef_space_ids())"
_WRITE = "space_id IN (SELECT reef_member_space_ids())"


def _constraint(table: str, name: str, definition: str) -> list[str]:
    """Return DDL that puts one constraint in place, whatever was there.

    :param table: the table
    :param name: the constraint's name
    :param definition: what follows the name
    :returns: two statements
    """
    return [
        f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}",
        f"ALTER TABLE {table} ADD CONSTRAINT {name} {definition}",
    ]


def _policies(
    table: str, read: str, write: str, insert: str, update: bool
) -> list[str]:
    """Return DDL that arms row security on one table.

    :param table: the table
    :param read: which rows a person may read
    :param write: which rows a person may update or delete
    :param insert: which rows a person may add
    :param update: whether rows may be changed at all
    :returns: SQL statements to execute in order
    """
    statements = [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        *(
            f"DROP POLICY IF EXISTS {table}_{action} ON {table}"
            for action in ("select", "insert", "update", "delete")
        ),
        f"CREATE POLICY {table}_select ON {table} FOR SELECT USING ({read})",
        f"CREATE POLICY {table}_insert ON {table} FOR INSERT WITH CHECK ({insert})",
        f"CREATE POLICY {table}_delete ON {table} FOR DELETE USING ({write})",
    ]
    if update:
        statements.append(
            f"CREATE POLICY {table}_update ON {table} FOR UPDATE "
            f"USING ({write}) WITH CHECK ({write})"
        )
    rights = "SELECT, INSERT, UPDATE, DELETE" if update else "SELECT, INSERT, DELETE"
    statements.extend(
        f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
        f"THEN GRANT {rights} ON {table} TO {role}; END IF; END $do$"
        for role in _ROLES
    )
    return statements


def artifact_statements() -> list[str]:
    """Return idempotent DDL for the three artifact tables.

    Members of the space read, members who may write write, viewers only read.
    A version follows its artifact and a source row follows its version.
    Neither can be changed once stored: they get no update policy and no
    ``UPDATE`` right. A source must be an engram in the artifact's own space,
    or none at all, which is what a deleted engram leaves behind.

    :returns: SQL statements to apply after the three tables exist
    """
    kinds = ", ".join(f"'{kind.value}'" for kind in ArtifactKind)
    version = "artifact_id IN (SELECT id FROM artifacts WHERE {})"
    source = (
        "artifact_version_id IN (SELECT v.id FROM artifact_versions v "
        "JOIN artifacts a ON a.id = v.artifact_id WHERE a.{})"
    )
    same_space = (
        "EXISTS (SELECT 1 FROM artifact_versions v "
        "JOIN artifacts a ON a.id = v.artifact_id "
        "LEFT JOIN engrams e ON e.id = artifact_sources.engram_id "
        "WHERE v.id = artifact_sources.artifact_version_id "
        f"AND a.{_WRITE} "
        "AND (artifact_sources.engram_id IS NULL OR e.space_id = a.space_id))"
    )
    return [
        *_constraint("artifacts", "artifacts_kind_known", f"CHECK (kind IN ({kinds}))"),
        *_constraint("artifacts", "artifacts_version_positive", "CHECK (version >= 1)"),
        *_constraint(
            "artifact_versions",
            "artifact_versions_number_positive",
            "CHECK (number >= 1)",
        ),
        *_constraint(
            "artifact_versions",
            "artifact_versions_number_once",
            "UNIQUE (artifact_id, number)",
        ),
        *_constraint(
            "artifact_sources",
            "artifact_sources_engram_once",
            "UNIQUE (artifact_version_id, engram_id)",
        ),
        (
            "CREATE INDEX IF NOT EXISTS artifacts_space_updated "
            "ON artifacts (space_id, updated_at)"
        ),
        (
            "CREATE INDEX IF NOT EXISTS artifact_sources_engram_id "
            "ON artifact_sources (engram_id)"
        ),
        (
            "ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS search_vector tsvector "
            f"GENERATED ALWAYS AS ({_vector('title', 'description')}) STORED"
        ),
        *_policies("artifacts", _READ, _WRITE, _WRITE, update=True),
        *_policies(
            "artifact_versions",
            version.format(_READ),
            version.format(_WRITE),
            version.format(_WRITE),
            update=False,
        ),
        *_policies(
            "artifact_sources",
            source.format(_READ),
            source.format(_WRITE),
            same_space,
            update=False,
        ),
    ]
