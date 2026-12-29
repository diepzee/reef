"""Folders shared by engrams, files and artifacts inside a space.

A folder is a database record only. Filing or moving something, or renaming
or deleting a folder, never changes a file's object-store key, or the address
or version of an artifact. Deleting a folder moves what is in it and in its
subfolders to Unsorted (``folder_id = NULL``) and never deletes a file, its
bytes or an artifact.
"""

from collections import Counter, defaultdict
from unicodedata import category, normalize
from uuid import UUID

from asyncpg import UniqueViolationError

from reef.access import (
    AccessDenied,
    Principal,
    accessible_spaces,
    alias_map,
    arm,
    resolve_writable_space,
)
from reef.limits import FOLDER_MAX_DEPTH, FOLDER_NAME_CHARS
from reef.models import (
    Artifact,
    Attachment,
    AttachmentStatus,
    Engram,
    Folder,
    Item,
    MemberRole,
    Membership,
)

#: Sentinel query value meaning files or artifacts with ``folder_id IS NULL``.
UNSORTED = "unsorted"

#: Most files or artifacts moved in a single request.
MOVE_MAX = 500

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


async def _lock_tree(space_id: UUID) -> None:
    """Serialize tree changes, including creation in an empty space.

    :param space_id: space whose folder tree is changing
    """
    await Folder.raw(
        "SELECT pg_advisory_xact_lock(hashtextextended({}, 0))",
        f"reef-folders:{space_id}",
    )


class FolderError(Exception):
    """Raised when a folder name, path, nesting depth or move is invalid."""


def _has_control_chars(text: str) -> bool:
    """Report Unicode controls, formatting marks and line separators.

    :param text: raw caller text
    :returns: True when any control character is present
    """
    # U+2065 is unassigned (Cn), but sits inside the explicitly refused
    # U+2060..U+2069 invisible formatting range.
    return any(
        category(char) in {"Cc", "Cf", "Zl", "Zp"} or char == "\u2065" for char in text
    )


def validate_folder_name(raw: str) -> str:
    """Validate, trim and normalize a single folder name to NFC.

    Control characters and slashes are checked before trimming so a leading
    newline or tab is refused rather than silently stripped.

    :param raw: proposed folder name
    :raises FolderError: when the name is empty, too long, ``.`` or ``..``,
        or contains ``/``, ``\\`` or control characters
    :returns: the trimmed NFC folder name
    """
    if _has_control_chars(raw):
        raise FolderError("A folder name cannot contain control characters.")
    if "/" in raw or "\\" in raw:
        raise FolderError("A folder name cannot contain '/' or '\\'.")
    name = normalize("NFC", raw.strip())
    if not name or name in {".", ".."}:
        raise FolderError("Enter a folder name.")
    if len(name) > FOLDER_NAME_CHARS:
        raise FolderError(
            f"A folder name can be at most {FOLDER_NAME_CHARS} characters."
        )
    return name


def parse_folder_path(raw: str | None) -> list[str]:
    """Parse a slash-separated folder path into validated segment names.

    An empty or whitespace-only value means Unsorted and returns ``[]``. A
    single trailing ``/`` is accepted; leading slashes, backslashes, empty
    segments, ``.`` or ``..`` segments, control characters, and paths deeper
    than :data:`~reef.limits.FOLDER_MAX_DEPTH` are refused.

    :param raw: optional folder path such as ``"house/contracts"``
    :raises FolderError: when the path is malformed or too deep
    :returns: validated folder names from root to leaf, or ``[]``
    """
    if raw is None:
        return []
    if _has_control_chars(raw):
        raise FolderError("A folder path cannot contain control characters.")
    if "\\" in raw:
        raise FolderError("Use '/' between folders in a path.")
    trimmed = raw.strip()
    if not trimmed:
        return []
    if trimmed.startswith("/"):
        raise FolderError("Start a folder path without '/'.")
    trimmed = trimmed.removesuffix("/")
    if not trimmed:
        raise FolderError("Enter a folder path.")
    segments: list[str] = []
    for part in trimmed.split("/"):
        cleaned = part.strip()
        if not cleaned or cleaned in {".", ".."}:
            raise FolderError("A folder path cannot contain empty, '.' or '..' parts.")
        segments.append(validate_folder_name(cleaned))
    if len(segments) > FOLDER_MAX_DEPTH:
        raise FolderError(f"Folders can nest at most {FOLDER_MAX_DEPTH} levels deep.")
    return segments


def _build_tree(
    rows: list[dict],
    space_alias: str,
    direct_counts: Counter[UUID | None],
    artifact_counts: Counter[UUID | None],
    engram_counts: Counter[UUID | None] | None = None,
) -> list[dict]:
    """Turn one space's raw folder rows into an ordered list with paths and counts.

    :param rows: dicts with ``id``, ``parent_id``, ``name`` and ``created_at``
    :param space_alias: the caller's alias for this space
    :param direct_counts: count of ready files per ``folder_id`` in this space
    :param artifact_counts: count of artifacts per ``folder_id`` in this space
    :returns: pre-order depth-first folder dicts with ``path``, ``depth``,
        ``file_count``, ``artifact_count`` and the totals of both, which
        include subfolders
    """
    if not rows:
        return []
    engram_counts = engram_counts or Counter()
    by_id = {row["id"]: row for row in rows}
    children_of: dict[UUID | None, list[dict]] = defaultdict(list)
    for row in rows:
        parent = row["parent_id"]
        if parent is not None and parent not in by_id:
            parent = None
        children_of[parent].append(row)
    for siblings in children_of.values():
        siblings.sort(
            key=lambda item: (
                item["name"].lower(),
                item["name"],
                item["created_at"],
                str(item["id"]),
            )
        )

    ordered: list[dict] = []
    visited: set[UUID] = set()

    def walk(parent_id: UUID | None, prefix: str, depth: int) -> tuple[int, int, int]:
        """Emit ``parent_id``'s subtree and return its files and its artifacts."""
        files = artifacts = engrams = 0
        for child in children_of.get(parent_id, ()):
            folder_id = child["id"]
            if folder_id in visited:
                continue
            visited.add(folder_id)
            path = f"{prefix}/{child['name']}" if prefix else child["name"]
            entry = {
                "id": str(folder_id),
                "space": space_alias,
                "parent_id": str(parent_id) if parent_id is not None else None,
                "name": child["name"],
                "path": path,
                "depth": depth,
                "file_count": direct_counts[folder_id],
                "total_file_count": 0,
                "artifact_count": artifact_counts[folder_id],
                "total_artifact_count": 0,
                "engram_count": engram_counts[folder_id],
                "total_engram_count": 0,
            }
            ordered.append(entry)
            files_below, artifacts_below, engrams_below = walk(
                folder_id, path, depth + 1
            )
            entry["total_file_count"] = entry["file_count"] + files_below
            entry["total_artifact_count"] = entry["artifact_count"] + artifacts_below
            entry["total_engram_count"] = entry["engram_count"] + engrams_below
            engrams += entry["total_engram_count"]
            files += entry["total_file_count"]
            artifacts += entry["total_artifact_count"]
        return files, artifacts, engrams

    walk(None, "", 1)
    return ordered


async def folder_paths(space_ids: list[UUID]) -> dict[UUID, dict]:
    """Return ``{folder_id: {"id", "name", "path", "space_id"}}`` across spaces.

    Assumes the caller has already armed RLS inside a transaction.

    :param space_ids: spaces to load folders for
    :returns: mapping from folder UUID to its display metadata
    """
    if not space_ids:
        return {}
    rows = await Folder.select(
        Folder.id,
        Folder.space_id,
        Folder.parent_id,
        Folder.name,
        Folder.created_at,
    ).where(Folder.space_id.is_in(space_ids))
    by_space: dict[UUID, list[dict]] = defaultdict(list)
    for row in rows:
        by_space[row["space_id"]].append(row)
    resolved: dict[UUID, dict] = {}
    for space_id, space_rows in by_space.items():
        for entry in _build_tree(space_rows, "", Counter(), Counter()):
            folder_uuid = UUID(entry["id"])
            resolved[folder_uuid] = {
                "id": entry["id"],
                "name": entry["name"],
                "path": entry["path"],
                "space_id": space_id,
            }
    return resolved


async def file_folder_paths(keys: list[str]) -> dict[str, str | None]:
    """Resolve only the folders and ancestors of the final visible file hits.

    The caller must arm RLS inside its transaction. Both attachment and folder
    reads obey that binding; no unrelated folder tree is loaded.

    :param keys: immutable object keys from the final search results
    :returns: visible file keys mapped to their folder path, or None for Unsorted
    """
    if not keys:
        return {}
    rows = await Folder.raw(
        "WITH RECURSIVE paths AS ("
        "SELECT a.object_key, a.space_id, f.parent_id, f.name::text AS path, "
        "1 AS depth FROM attachments a LEFT JOIN folders f ON f.id = a.folder_id "
        "AND f.space_id = a.space_id WHERE a.object_key = ANY({}::varchar[]) "
        "UNION ALL SELECT p.object_key, p.space_id, f.parent_id, "
        "f.name || '/' || p.path, p.depth + 1 FROM paths p "
        "JOIN folders f ON f.id = p.parent_id AND f.space_id = p.space_id "
        "WHERE p.depth < {}) "
        "SELECT DISTINCT ON (object_key) object_key, path FROM paths "
        "ORDER BY object_key, depth DESC",
        keys,
        FOLDER_MAX_DEPTH,
    )
    return {row["object_key"]: row["path"] for row in rows}


async def subtree_ids(space_ids: list[UUID], root_id: UUID) -> set[UUID]:
    """Return ``root_id`` and every descendant folder UUID in reachable spaces.

    When ``root_id`` is absent or outside ``space_ids``, returns an empty set
    so callers filter to zero files without leaking whether the id exists
    elsewhere.

    :param space_ids: reachable space ids
    :param root_id: the chosen folder's UUID
    :returns: ``root_id`` plus all of its descendants, or ``set()``
    """
    if not space_ids:
        return set()
    rows = await Folder.select(Folder.id, Folder.parent_id).where(
        Folder.space_id.is_in(space_ids)
    )
    present = {row["id"] for row in rows}
    if root_id not in present:
        return set()
    children: dict[UUID | None, list[UUID]] = defaultdict(list)
    for row in rows:
        children[row["parent_id"]].append(row["id"])
    collected: set[UUID] = set()
    stack = [root_id]
    while stack:
        current = stack.pop()
        if current in collected:
            continue
        collected.add(current)
        stack.extend(children.get(current, ()))
    return collected


async def ensure_folder_path(
    principal: Principal, space_id: UUID, path: str | None
) -> tuple[UUID | None, str | None]:
    """Resolve or create every folder along ``path`` inside ``space_id``.

    Existing segments match without regard to case and keep their stored
    spelling; missing segments are created in order. Safe under concurrent
    calls creating the same path. Assumes an armed transaction on a writable
    space.

    :param principal: the authenticated person
    :param space_id: target space UUID, already verified writable
    :param path: optional slash-separated path such as ``"house/contracts"``
    :raises FolderError: when ``path`` is malformed or exceeds max depth
    :returns: ``(leaf_folder_id, resolved_path)``, or ``(None, None)`` when
        ``path`` is None or empty
    """
    await arm(principal)
    segments = parse_folder_path(path)
    if not segments:
        return None, None

    await _lock_tree(space_id)

    parent_id: UUID | None = None
    actual_parts: list[str] = []
    for segment in segments:
        try:
            inserted = await Folder.raw(
                "INSERT INTO folders (id, space_id, parent_id, name, created_at) "
                "VALUES (gen_random_uuid(), {}, {}, {}, LOCALTIMESTAMP) "
                f"ON CONFLICT (space_id, COALESCE(parent_id, '{_NIL_UUID}'::uuid), lower(name)) "
                "DO NOTHING RETURNING id, name",
                space_id,
                parent_id,
                segment,
            )
        except UniqueViolationError:
            raise FolderError("A folder with this name already exists here.") from None
        if inserted:
            parent_id = inserted[0]["id"]
            actual_parts.append(inserted[0]["name"])
            continue
        found = await Folder.raw(
            "SELECT id, name FROM folders "
            "WHERE space_id = {} AND parent_id IS NOT DISTINCT FROM {} "
            "AND lower(name) = lower({})",
            space_id,
            parent_id,
            segment,
        )
        if not found:
            raise FolderError("Could not create folder in this space.")
        parent_id = found[0]["id"]
        actual_parts.append(found[0]["name"])
    return parent_id, "/".join(actual_parts)


async def _count_rows(space_ids: list[UUID]) -> list[dict]:
    """Read visible items eligible for filing; exclude pending files and meta."""
    return await Item.raw(
        "SELECT i.id, i.space_id, i.folder_id, i.kind FROM items i "
        "LEFT JOIN attachments f ON f.id = i.id "
        "LEFT JOIN engrams e ON e.id = i.id "
        "WHERE i.space_id = ANY({}) AND (f.id IS NULL OR f.status = 'ready') "
        "AND (e.id IS NULL OR e.path NOT LIKE 'meta/%')",
        space_ids,
    )


async def item_folders(ids: list[UUID]) -> dict[UUID, UUID | None]:
    """Return the canonical folder of each readable item."""
    if not ids:
        return {}
    return {
        row["id"]: row["folder_id"]
        for row in await Item.select(Item.id, Item.folder_id).where(Item.id.is_in(ids))
    }


async def list_folders(principal: Principal, *, space: str | None = None) -> dict:
    """List the caller's folder tree per space, counting all three kinds.

    :param principal: the authenticated person
    :param space: optional space alias to narrow the response to one space
    :returns: ``{"spaces": [...]}``, ordered personal first
    """
    aliases = await alias_map(principal)
    spaces = await accessible_spaces(principal)
    roles = {
        row["space_id"]: row["role"]
        for row in await Membership.select(Membership.space_id, Membership.role).where(
            Membership.person_id == principal.person_id
        )
    }
    wanted = [found for found in spaces if space in (None, aliases[found.id])]
    if not wanted:
        return {"spaces": []}

    wanted_ids = [found.id for found in wanted]
    folder_rows = await Folder.select(
        Folder.id,
        Folder.space_id,
        Folder.parent_id,
        Folder.name,
        Folder.created_at,
    ).where(Folder.space_id.is_in(wanted_ids))
    item_rows = await _count_rows(wanted_ids)

    folders_by_space: dict[UUID, list[dict]] = defaultdict(list)
    for row in folder_rows:
        folders_by_space[row["space_id"]].append(row)

    by_kind = {kind: defaultdict(Counter) for kind in ("file", "artifact", "engram")}
    for row in item_rows:
        by_kind[row["kind"]][row["space_id"]][row["folder_id"]] += 1

    known_folders = {row["id"] for row in folder_rows}
    payload_spaces: list[dict] = []
    for found in wanted:
        alias = aliases[found.id]
        counts = by_kind["file"][found.id]
        artifacts = by_kind["artifact"][found.id]
        engrams = by_kind["engram"][found.id]
        unsorted_files, unsorted_artifacts, unsorted_engrams = (
            sum(n for folder_id, n in kind.items() if folder_id not in known_folders)
            for kind in (counts, artifacts, engrams)
        )
        payload_spaces.append(
            {
                "space": alias,
                "writable": roles.get(found.id) == MemberRole.MEMBER.value,
                "total_files": counts.total(),
                "unsorted_files": unsorted_files,
                "total_artifacts": artifacts.total(),
                "unsorted_artifacts": unsorted_artifacts,
                "total_engrams": engrams.total(),
                "unsorted_engrams": unsorted_engrams,
                "folders": _build_tree(
                    folders_by_space[found.id], alias, counts, artifacts, engrams
                ),
            }
        )
    return {"spaces": payload_spaces}


async def _describe_folder(space_id: UUID, space_alias: str, folder_id: UUID) -> dict:
    """Return one folder's full API representation inside ``space_id``.

    :param space_id: the folder's space UUID
    :param space_alias: the caller's alias for that space
    :param folder_id: the folder's UUID
    :returns: folder dict matching :func:`list_folders`
    """
    folder_rows = await Folder.select(
        Folder.id,
        Folder.parent_id,
        Folder.name,
        Folder.created_at,
    ).where(Folder.space_id == space_id)
    rows = await _count_rows([space_id])
    counts = {
        kind: Counter(row["folder_id"] for row in rows if row["kind"] == kind)
        for kind in ("file", "artifact", "engram")
    }
    tree = _build_tree(
        folder_rows, space_alias, counts["file"], counts["artifact"], counts["engram"]
    )
    wanted = str(folder_id)
    return next(entry for entry in tree if entry["id"] == wanted)


def _depth_of(parent_id: UUID | None, by_id: dict[UUID, dict]) -> int:
    """Return the depth a child under ``parent_id`` would sit at (1 at root).

    :param parent_id: parent folder UUID, or None for root
    :param by_id: all folders in the space keyed by UUID
    :returns: 1-based depth
    """
    depth = 1
    cursor = parent_id
    seen: set[UUID] = set()
    while cursor is not None and cursor in by_id and cursor not in seen:
        seen.add(cursor)
        depth += 1
        cursor = by_id[cursor]["parent_id"]
    return depth


def _subtree_height(root_id: UUID, by_id: dict[UUID, dict]) -> int:
    """Return the number of additional levels below ``root_id`` (0 for a leaf).

    :param root_id: folder being moved
    :param by_id: all folders in the space keyed by UUID
    :returns: extra depth below ``root_id``
    """
    children: dict[UUID | None, list[UUID]] = defaultdict(list)
    for row in by_id.values():
        children[row["parent_id"]].append(row["id"])

    def height(node: UUID, seen: set[UUID]) -> int:
        """Return the longest remaining descendant path from ``node``."""
        child_ids = [cid for cid in children.get(node, ()) if cid not in seen]
        if not child_ids:
            return 0
        return 1 + max(height(cid, seen | {cid}) for cid in child_ids)

    return height(root_id, {root_id})


async def create_folder(
    principal: Principal,
    space_alias: str,
    name: str,
    *,
    parent_id: UUID | None = None,
) -> dict:
    """Create a folder inside ``space_alias``, optionally under ``parent_id``.

    :param principal: the authenticated person
    :param space_alias: the caller's name for the space
    :param name: folder name
    :param parent_id: parent folder UUID in the same space, or None for root
    :raises AccessDenied: if ``space_alias`` or an invisible ``parent_id`` is
        not reachable
    :raises ReadOnlyMembership: if the caller is a read-only viewer
    :raises FolderError: on invalid name, cross-space parent, depth overflow,
        or sibling name clash
    :returns: the created folder representation
    """
    clean_name = validate_folder_name(name)
    space = await resolve_writable_space(principal, space_alias)
    await _lock_tree(space.id)
    await Folder.raw("SELECT id FROM folders WHERE space_id = {} FOR UPDATE", space.id)
    rows = await Folder.select(
        Folder.id, Folder.parent_id, Folder.name, Folder.created_at
    ).where(Folder.space_id == space.id)
    by_id = {row["id"]: row for row in rows}

    if parent_id is not None and parent_id not in by_id:
        other = (
            await Folder.select(Folder.space_id).where(Folder.id == parent_id).first()
        )
        if other is not None:
            raise FolderError("A folder's parent must be in the same space.")
        raise AccessDenied("parent folder not found")

    depth = _depth_of(parent_id, by_id)
    if depth > FOLDER_MAX_DEPTH:
        raise FolderError(f"Folders can nest at most {FOLDER_MAX_DEPTH} levels deep.")

    lowered = clean_name.lower()
    if any(
        row["parent_id"] == parent_id and row["name"].lower() == lowered for row in rows
    ):
        raise FolderError("A folder with this name already exists here.")

    folder = Folder(space_id=space.id, parent_id=parent_id, name=clean_name)
    try:
        await folder.save()
    except UniqueViolationError:
        raise FolderError("A folder with this name already exists here.") from None
    return await _describe_folder(space.id, space_alias, folder.id)


async def update_folder(
    principal: Principal,
    folder_id: UUID,
    *,
    name: str | None = None,
    parent_id: UUID | None = None,
    move_parent: bool = False,
) -> dict:
    """Rename a folder and/or move it under another parent in the same space.

    :param principal: the authenticated person
    :param folder_id: UUID of the folder to update
    :param name: new name, when renaming
    :param parent_id: new parent UUID (or None for root) when ``move_parent``
        is True
    :param move_parent: whether ``parent_id`` was supplied by the caller
    :raises AccessDenied: when ``folder_id`` or a non-visible ``parent_id`` is
        not reachable
    :raises ReadOnlyMembership: when the caller is a viewer in the space
    :raises FolderError: on invalid name, cross-space move, cycle, depth
        overflow, or sibling name clash
    :returns: the updated folder representation
    """
    if name is None and not move_parent:
        raise FolderError("Provide a new name or parent folder.")

    aliases = await alias_map(principal)
    target = await Folder.objects().where(Folder.id == folder_id).first()
    if target is None or target.space_id not in aliases:
        raise AccessDenied("folder not found")
    space_alias = aliases[target.space_id]
    await resolve_writable_space(principal, space_alias)
    await _lock_tree(target.space_id)

    await Folder.raw(
        "SELECT id FROM folders WHERE space_id = {} FOR UPDATE", target.space_id
    )
    rows = await Folder.select(
        Folder.id, Folder.parent_id, Folder.name, Folder.created_at
    ).where(Folder.space_id == target.space_id)
    by_id = {row["id"]: row for row in rows}
    if folder_id not in by_id:
        raise AccessDenied("folder not found")

    next_name = (
        validate_folder_name(name) if name is not None else by_id[folder_id]["name"]
    )
    next_parent = parent_id if move_parent else by_id[folder_id]["parent_id"]

    if move_parent and next_parent is not None:
        if next_parent == folder_id:
            raise FolderError("A folder cannot move inside itself.")
        if next_parent not in by_id:
            other = (
                await Folder.select(Folder.space_id)
                .where(Folder.id == next_parent)
                .first()
            )
            if other is not None:
                raise FolderError("A folder cannot move to another space.")
            raise AccessDenied("parent folder not found")
        cursor: UUID | None = next_parent
        seen: set[UUID] = set()
        while cursor is not None and cursor in by_id and cursor not in seen:
            if cursor == folder_id:
                raise FolderError("A folder cannot move inside itself.")
            seen.add(cursor)
            cursor = by_id[cursor]["parent_id"]

    new_depth = _depth_of(next_parent, by_id)
    extra_height = _subtree_height(folder_id, by_id)
    if new_depth + extra_height > FOLDER_MAX_DEPTH:
        raise FolderError(f"Folders can nest at most {FOLDER_MAX_DEPTH} levels deep.")

    lowered = next_name.lower()
    if any(
        row["id"] != folder_id
        and row["parent_id"] == next_parent
        and row["name"].lower() == lowered
        for row in rows
    ):
        raise FolderError("A folder with this name already exists here.")

    try:
        await Folder.update(
            {Folder.name: next_name, Folder.parent_id: next_parent}
        ).where(Folder.id == folder_id, Folder.space_id == target.space_id)
    except UniqueViolationError:
        raise FolderError("A folder with this name already exists here.") from None

    return await _describe_folder(target.space_id, space_alias, folder_id)


async def delete_folder(principal: Principal, folder_id: UUID) -> dict:
    """Delete a folder (and its subfolders), moving what they hold to Unsorted.

    Files, their object-store bytes and artifacts are never deleted or renamed.

    :param principal: the authenticated person
    :param folder_id: UUID of the folder to delete
    :raises AccessDenied: when ``folder_id`` is absent or in an unreachable space
    :raises ReadOnlyMembership: when the caller is a viewer in the space
    :returns: ``deleted``, ``id``, ``moved_to_unsorted`` (how many files) and
        ``artifacts_moved_to_unsorted``
    """
    aliases = await alias_map(principal)
    target = await Folder.objects().where(Folder.id == folder_id).first()
    if target is None or target.space_id not in aliases:
        raise AccessDenied("folder not found")
    await resolve_writable_space(principal, aliases[target.space_id])
    await _lock_tree(target.space_id)

    await Folder.raw(
        "SELECT id FROM folders WHERE space_id = {} FOR UPDATE", target.space_id
    )
    subtree = await subtree_ids([target.space_id], folder_id)
    if not subtree:
        raise AccessDenied("folder not found")

    subtree_list = list(subtree)
    rows = await _count_rows([target.space_id])
    moved = Counter(row["kind"] for row in rows if row["folder_id"] in subtree_list)
    # The foreign keys clear every item's folder, including nested folders.
    # Rollout triggers mirror that change to the old file/artifact columns.
    await Folder.delete().where(
        Folder.id == folder_id, Folder.space_id == target.space_id
    )
    return {
        "deleted": True,
        "id": str(folder_id),
        "moved_to_unsorted": moved["file"],
        "artifacts_moved_to_unsorted": moved["artifact"],
        "engrams_moved_to_unsorted": moved["engram"],
    }


async def _destination(
    aliases: dict[UUID, str], principal: Principal, folder_id: UUID | None
) -> Folder | None:
    """Fetch the folder to move to, and hold its tree until the transaction ends.

    :param aliases: the person's name for each space they can read
    :param principal: the authenticated person
    :param folder_id: the folder, or None for Unsorted
    :raises AccessDenied: when the folder is not reachable
    :raises ReadOnlyMembership: when its space is read-only
    :returns: the folder, or None for Unsorted
    """
    if folder_id is None:
        return None
    folder = await Folder.objects().where(Folder.id == folder_id).first()
    if folder is None or folder.space_id not in aliases:
        raise AccessDenied("folder not found")
    await resolve_writable_space(principal, aliases[folder.space_id])
    await _lock_tree(folder.space_id)
    folder = await Folder.objects().where(Folder.id == folder_id).first()
    if folder is None:
        raise AccessDenied("folder not found")
    return folder


async def existing_destination(
    principal: Principal, space_id: UUID, folder_id: UUID
) -> UUID:
    """Lock a selected existing folder; never recreate a deleted destination."""
    folder = await _destination(await alias_map(principal), principal, folder_id)
    if folder.space_id != space_id:
        raise FolderError("Items can only be filed in their own space.")
    return folder.id


async def _folder_meta(folder: Folder | None) -> dict | None:
    """Describe the folder something moved to.

    :param folder: the folder, whose tree the caller holds, or None
    :returns: its ``id``, ``name`` and ``path``, or None for Unsorted
    """
    if folder is None:
        return None
    info = (await folder_paths([folder.space_id]))[folder.id]
    return {"id": info["id"], "name": info["name"], "path": info["path"]}


async def move_files(
    principal: Principal,
    keys: list[str],
    folder_id: UUID | None,
) -> dict:
    """Move one or many files to ``folder_id`` or to Unsorted, all or nothing.

    Refuses the entire request when any named file is missing or not reachable
    by ``principal``, when any touched space is read-only to ``principal``, or
    when any file belongs to a different space than ``folder_id``.

    :param principal: the authenticated person
    :param keys: non-empty list of attachment ``object_key`` strings
    :param folder_id: destination folder UUID, or None for Unsorted
    :raises FolderError: when ``keys`` is empty/oversize or any file is in a
        different space than ``folder_id``
    :raises AccessDenied: when ``folder_id`` or any file is not reachable
    :raises ReadOnlyMembership: when any touched space is read-only
    :returns: ``{"moved": count, "folder": folder_meta_or_none}``
    """
    if not keys:
        raise FolderError("Choose at least one file to move.")
    if len(keys) > MOVE_MAX:
        raise FolderError(f"Move at most {MOVE_MAX} files at a time.")
    unique_keys = list(dict.fromkeys(keys))
    if any(not key or not isinstance(key, str) for key in unique_keys):
        raise FolderError("Choose listed files to move.")

    aliases = await alias_map(principal)
    rows = await Attachment.select(Attachment.space_id, Attachment.object_key).where(
        Attachment.object_key.is_in(unique_keys),
        Attachment.status == AttachmentStatus.READY.value,
        Attachment.space_id.is_in(list(aliases)),
    )
    if len(rows) != len(unique_keys):
        raise AccessDenied("file not found")
    return await move_items(
        principal,
        [f"{aliases[row['space_id']]}/file/{row['object_key']}" for row in rows],
        folder_id,
    )


async def move_artifacts(
    principal: Principal, artifact_ids: list[UUID], folder_id: UUID | None
) -> dict:
    """Move artifacts to ``folder_id`` or to Unsorted, all or nothing.

    Only the folder changes: not the version, and not the date changed.

    :param principal: the authenticated person
    :param artifact_ids: the artifacts
    :param folder_id: destination folder UUID, or None for Unsorted
    :raises FolderError: for no artifacts, too many, or one that is in another
        space than the folder
    :raises AccessDenied: when the folder or any artifact is not reachable
    :raises ReadOnlyMembership: when any touched space is read-only
    :returns: ``{"moved": count, "folder": folder_meta_or_none}``
    """
    wanted = list(dict.fromkeys(artifact_ids))
    if not wanted:
        raise FolderError("Choose at least one artifact to move.")
    if len(wanted) > MOVE_MAX:
        raise FolderError(f"Move at most {MOVE_MAX} artifacts at a time.")
    aliases = await alias_map(principal)
    rows = await Artifact.select(Artifact.id, Artifact.space_id).where(
        Artifact.id.is_in(wanted),
        Artifact.space_id.is_in(list(aliases)),
    )
    if len(rows) != len(wanted):
        raise AccessDenied("artifact not found")
    return await move_items(
        principal,
        [f"{aliases[row['space_id']]}/artifact/{row['id']}" for row in rows],
        folder_id,
    )


async def move_items(
    principal: Principal, refs: list[str], folder_id: UUID | None
) -> dict:
    """File mixed items atomically, preserving their identities and content.

    All content rows are held before their item rows, matching the rollout
    triggers' lock order. Every item must be writable and in the destination's
    space. A stale selection refuses the whole operation.
    """
    from reef.methods.find import _parse_ref

    if not 1 <= len(refs) <= MOVE_MAX or any(not isinstance(ref, str) for ref in refs):
        raise FolderError(f"Choose between 1 and {MOVE_MAX} items to move.")
    aliases = await alias_map(principal)
    folder = await _destination(aliases, principal, folder_id)
    wanted: dict[type, set[UUID]] = {Engram: set(), Attachment: set(), Artifact: set()}
    for ref in dict.fromkeys(refs):
        parsed = _parse_ref(ref)
        if parsed is None or parsed.page is not None or parsed.part is not None:
            raise FolderError("Choose listed items to move.")
        space = await resolve_writable_space(principal, parsed.space)
        if parsed.kind == "engram":
            if parsed.locator.startswith("meta/"):
                raise FolderError("Assistant instructions cannot be filed.")
            table, condition = Engram, Engram.path == parsed.locator
        elif parsed.kind == "file":
            table = Attachment
            condition = (Attachment.object_key == parsed.locator) & (
                Attachment.status == AttachmentStatus.READY.value
            )
        else:
            table, condition = Artifact, Artifact.id == UUID(parsed.locator)
        row = await table.objects().where(table.space_id == space.id, condition).first()
        if row is None:
            raise AccessDenied("item not found")
        wanted[table].add(row.id)

    held = []
    for table, ids in wanted.items():
        if not ids:
            continue
        rows = (
            await table.objects()
            .where(table.id.is_in(list(ids)))
            .order_by(table.id)
            .lock_rows()
        )
        if len(rows) != len(ids):
            raise AccessDenied("item not found")
        for row in rows:
            if row.space_id not in aliases:
                raise AccessDenied("item not found")
            await resolve_writable_space(principal, aliases[row.space_id])
            if folder is not None and row.space_id != folder.space_id:
                raise FolderError("Items can only move to a folder in their own space.")
            if table is Attachment and row.status != AttachmentStatus.READY.value:
                raise AccessDenied("item not found")
        held.extend(row.id for row in rows)
    changed = (
        await Item.update({Item.folder_id: folder_id})
        .where(Item.id.is_in(held))
        .returning(Item.id)
    )
    if len(changed) != len(held):
        raise AccessDenied("item not found")
    return {"moved": len(changed), "folder": await _folder_meta(folder)}
