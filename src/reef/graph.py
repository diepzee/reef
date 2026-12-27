"""What the graph shows besides engrams: files and artifacts with a connection.

The index already names every engram and what it links to. This adds the files
and artifacts that belong with an engram, and says how:

- ``text``: the engram's text links to it, as ``artifact/<id>`` or
  ``attachments/<key>``.
- ``made``: the artifact's latest version names the engram as a source, or the
  file is attached to the engram.

Both ends are always in the same space, so whoever sees one sees the other.
"""

import re
from collections import defaultdict
from uuid import UUID

from reef import usage
from reef.access import Principal, alias_map
from reef.artifacts import ARTIFACT_PREFIX, linked_ids
from reef.library import clean_filename
from reef.models import (
    Artifact,
    ArtifactSource,
    Attachment,
    AttachmentStatus,
    Engram,
    ItemKind,
)
from reef.tags import tags_of

#: How many things count as used lately: those the person used most, with recent
#: use counting more. The same order as the row on Home.
USED_LATELY = 25

_FILE_PREFIX = "attachments/"
_FILE_LINK = re.compile(rf"(?<![\w/]){_FILE_PREFIX}[\w./-]*\w")

_SOURCES_SQL = (
    "SELECT a.id, e.path FROM artifact_sources s "
    "JOIN artifact_versions v ON v.id = s.artifact_version_id "
    "JOIN artifacts a ON a.id = v.artifact_id AND a.version = v.number "
    "JOIN engrams e ON e.id = s.engram_id AND e.space_id = a.space_id "
    "WHERE a.space_id = ANY({})"
)

_ATTACHED_SQL = (
    "SELECT f.id, e.path FROM attachments f JOIN engrams e "
    "ON e.id = f.engram_id AND e.space_id = f.space_id "
    f"WHERE f.space_id = ANY({{}}) AND f.status = '{AttachmentStatus.READY.value}'"
)

#: Looking for the prefixes first spares reading most engrams.
_LINKING_SQL = (
    "SELECT space_id, path, body FROM engrams WHERE space_id = ANY({}) "
    "AND (position({} in body) > 0 OR position({} in body) > 0)"
)


def _ref(row: dict, aliases: dict[UUID, str]) -> str:
    """Name one used thing as the website does.

    :param row: a row of :func:`reef.usage.used_lately`
    :param aliases: the reader's name for each of their spaces
    :returns: ``<space>/<path>``, ``<space>/file/<key>`` or
        ``<space>/artifact/<id>``
    """
    match row["kind"]:
        case ItemKind.ENGRAM.value:
            rest = row["path"]
        case ItemKind.FILE.value:
            rest = f"file/{row['object_key']}"
        case _:
            rest = f"{ARTIFACT_PREFIX}{row['id']}"
    return f"{aliases[row['space_id']]}/{rest}"


async def graph_things(principal: Principal) -> dict:
    """List the files and artifacts that are connected to an engram.

    :param principal: the reader
    :returns: ``artifacts`` and ``files``, each with its ``space``, what names
        it, and ``links``: the ``path`` of each engram and ``how``; ``loose``,
        how many files and artifacts have no connection; and ``used``, what the
        reader used lately, of all kinds
    """
    aliases = await alias_map(principal)
    spaces = list(aliases)
    artifacts = await Artifact.select(
        Artifact.id, Artifact.space_id, Artifact.title, Artifact.description
    ).where(Artifact.space_id.is_in(spaces))
    files = await Attachment.select(
        Attachment.id,
        Attachment.space_id,
        Attachment.object_key,
        Attachment.filename,
        Attachment.mime,
        Attachment.description,
    ).where(
        Attachment.space_id.is_in(spaces),
        Attachment.status == AttachmentStatus.READY.value,
    )
    home = {artifact["id"]: artifact["space_id"] for artifact in artifacts}
    stored = {(file["space_id"], file["object_key"]): file["id"] for file in files}

    links: dict[UUID, dict[str, str]] = defaultdict(dict)
    for row in await ArtifactSource.raw(_SOURCES_SQL, spaces):
        links[row["id"]][row["path"]] = "made"
    for row in await Attachment.raw(_ATTACHED_SQL, spaces):
        links[row["id"]][row["path"]] = "made"
    # A link somebody wrote says more than the other two, so it comes last.
    for row in await Engram.raw(_LINKING_SQL, spaces, ARTIFACT_PREFIX, _FILE_PREFIX):
        for artifact in linked_ids(row["body"]):
            if home.get(artifact) == row["space_id"]:
                links[artifact][row["path"]] = "text"
        for key in _FILE_LINK.findall(row["body"]):
            if file_id := stored.get((row["space_id"], key)):
                links[file_id][row["path"]] = "text"

    tags = await tags_of(list(links))

    def shown(row: dict) -> dict:
        """Describe what a file and an artifact have in common."""
        return {
            "space": aliases[row["space_id"]],
            "description": row["description"],
            "tags": tags.get(row["id"], []),
            "links": [
                {"path": path, "how": how}
                for path, how in sorted(links[row["id"]].items())
            ],
        }

    return {
        "artifacts": [
            shown(row) | {"artifact": str(row["id"]), "title": row["title"]}
            for row in artifacts
            if row["id"] in links
        ],
        "files": [
            shown(row)
            | {
                "key": row["object_key"],
                "filename": clean_filename(row["filename"], row["object_key"]),
                "mime": row["mime"],
            }
            for row in files
            if row["id"] in links
        ],
        "loose": len(artifacts) + len(files) - len(links),
        "used": [
            _ref(row, aliases)
            for row in await usage.used_lately(principal, USED_LATELY)
        ],
    }
