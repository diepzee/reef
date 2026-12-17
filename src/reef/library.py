"""The file library: every stored file a person can see, across their spaces.

Read only. It lists what :class:`reef.models.Attachment` already records and
nothing else: no file content, and no text that was read from a file. A file
does not record who added it, so the library cannot filter on that.
"""

import re
from datetime import UTC, datetime
from pathlib import PurePosixPath
from uuid import UUID

from reef import folders
from reef.access import Principal, accessible_spaces, alias_map
from reef.models import Attachment, AttachmentStatus, Engram

#: Most files one request returns.
PAGE_MAX = 200

#: File kinds offered as filters and groups, in display order.
KINDS: tuple[str, ...] = ("pdf", "image", "document", "text", "other")

#: Sort orders accepted by :func:`list_files`.
SORTS: tuple[str, ...] = ("newest", "oldest", "name", "largest")

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC).replace(tzinfo=None)

#: Matches opaque machine-made storage keys: reef's ``<uuid4>-<sha256[:16]>``,
#: a bare UUID, or a 32+ character hex digest without a file extension.
_STORAGE_KEY_RE = re.compile(
    r"^(?:[0-9a-f]{32}-[0-9a-f]{16}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32,})$",
    re.IGNORECASE,
)

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")

_DOCUMENT_MIMES = frozenset(
    {
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
        "application/rtf",
        "text/rtf",
    }
)

_TEXT_MIMES = frozenset(
    {
        "application/json",
        "application/xml",
        "application/yaml",
        "application/x-yaml",
    }
)

_IMAGE_SUFFIXES = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".heic",
        ".heif",
        ".tif",
        ".tiff",
        ".avif",
        ".bmp",
        ".svg",
    }
)

_DOCUMENT_SUFFIXES = frozenset(
    {
        ".docx",
        ".doc",
        ".xlsx",
        ".xls",
        ".pptx",
        ".ppt",
        ".odt",
        ".ods",
        ".odp",
        ".rtf",
        ".pages",
        ".numbers",
        ".key",
    }
)

_TEXT_SUFFIXES = frozenset(
    {
        ".txt",
        ".text",
        ".md",
        ".markdown",
        ".html",
        ".htm",
        ".csv",
        ".tsv",
        ".json",
        ".yaml",
        ".yml",
        ".xml",
        ".log",
    }
)


def _like(text: str) -> str:
    """Turn what a person typed into a pattern that matches it literally.

    :param text: the search words
    :returns: an ``ILIKE`` pattern with ``%``, ``_`` and ``\\`` escaped
    """
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def clean_filename(filename: str, object_key: str = "") -> str:
    """Turn a stored filename into a plain basename, never a storage key.

    Assistants sometimes pass a local path (Unix or Windows) or leave the
    name empty. Directories are stripped and an empty or machine-made
    key-like name becomes ``""`` so the UI can label it honestly instead of
    printing a storage key.

    :param filename: the raw filename stored on the attachment row
    :param object_key: the attachment's storage key, never to be surfaced
    :returns: the clean basename, or ``""`` when no human name is present
    """
    raw = _CONTROL_RE.sub(" ", filename or "").strip()
    if not raw:
        return ""
    if object_key and raw == object_key and "/" in object_key:
        return ""
    segments = [part.strip() for part in re.split(r"[/\\]+", raw) if part.strip()]
    if not segments:
        return ""
    name = " ".join(segments[-1].split())
    if not name or _STORAGE_KEY_RE.fullmatch(name):
        return ""
    return name


def kind_of(mime: str, filename: str = "") -> str:
    """Classify a file into a coarse kind from its MIME type and name.

    Specific MIME types decide first; generic or unrecognized types fall
    back to the filename suffix so browser uploads typed as
    ``application/octet-stream`` still land in the right group.

    :param mime: the stored content type
    :param filename: the cleaned display filename, if any
    :returns: one of :data:`KINDS`
    """
    media = (mime or "").split(";", 1)[0].strip().lower()
    if media == "application/pdf":
        return "pdf"
    if media.startswith("image/"):
        return "image"
    if media in _DOCUMENT_MIMES:
        return "document"
    if media.startswith("text/") or media in _TEXT_MIMES:
        return "text"

    suffix = PurePosixPath(filename).suffix.lower() if filename else ""
    if suffix == ".pdf":
        return "pdf"
    if suffix in _IMAGE_SUFFIXES:
        return "image"
    if suffix in _DOCUMENT_SUFFIXES:
        return "document"
    if suffix in _TEXT_SUFFIXES:
        return "text"
    return "other"


def _sort_key(item: dict, sort: str) -> tuple:
    """Build a deterministic sort key for one indexed library entry.

    :param item: metadata dict for a single attachment
    :param sort: one of :data:`SORTS`
    :returns: a tuple suitable for ``list.sort``
    """
    seconds = (item["created_at"] - _EPOCH).total_seconds()
    key = item["object_key"]
    if sort == "oldest":
        return (seconds, key)
    if sort == "name":
        name = item["filename"]
        return (name == "", name.casefold(), -seconds, key)
    if sort == "largest":
        return (-item["byte_size"], -seconds, key)
    return (-seconds, key)


async def list_files(
    principal: Principal,
    *,
    space: str | None = None,
    query: str = "",
    kind: str | None = None,
    folder: str | None = None,
    subfolders: bool = False,
    sort: str = "newest",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """List stored files the principal can see, with filters and counts.

    Only files whose bytes reached storage are listed, as in the index. A
    space name or folder id the principal does not have gives an empty list,
    not an error: the page offers only the person's own spaces and folders,
    so anything else is a stale address.

    :param principal: the authenticated person
    :param space: the caller's name for one space, or None for all
    :param query: words to find in a file's name or description
    :param kind: one of :data:`KINDS`, or None for all kinds
    :param folder: a folder UUID string, ``"unsorted"``, or None for all
    :param subfolders: when ``folder`` is a UUID, include files in descendant
        subfolders as well
    :param sort: one of :data:`SORTS`, defaulting to ``"newest"``
    :param limit: how many files to return, at most :data:`PAGE_MAX`
    :param offset: how many files to skip
    :raises ValueError: when ``kind``, ``folder`` or ``sort`` is not recognized
    :returns: ``total``, ``files``, ``spaces``, ``space_counts`` and
        ``kind_counts``
    """
    if kind is not None and kind not in KINDS:
        raise ValueError(f"unknown kind: {kind!r}")
    if sort not in SORTS:
        raise ValueError(f"unknown sort: {sort!r}")
    folder_uuid: UUID | None = None
    if folder is not None and folder != folders.UNSORTED:
        try:
            folder_uuid = UUID(folder)
        except ValueError:
            raise ValueError(f"unknown folder: {folder!r}") from None

    aliases = await alias_map(principal)
    spaces = [found.id for found in await accessible_spaces(principal)]
    names = [aliases[space_id] for space_id in spaces]
    wanted = [space_id for space_id in spaces if space in (None, aliases[space_id])]
    if not wanted:
        return {
            "total": 0,
            "files": [],
            "spaces": names,
            "space_counts": {name: 0 for name in names},
            "kind_counts": {entry: 0 for entry in KINDS},
        }

    paths: dict[UUID, dict] | None = None
    matching_folders: set[UUID] | None = None
    if folder_uuid is not None:
        if subfolders:
            matching_folders = await folders.subtree_ids(spaces, folder_uuid)
        else:
            paths = await folders.folder_paths(spaces)
            matching_folders = {folder_uuid} if folder_uuid in paths else set()

    where = Attachment.space_id.is_in(spaces) & (
        Attachment.status == AttachmentStatus.READY.value
    )
    if query.strip():
        pattern = _like(query.strip())
        where = where & (
            Attachment.filename.ilike(pattern) | Attachment.description.ilike(pattern)
        )

    meta_rows = await Attachment.select(
        Attachment.id,
        Attachment.space_id,
        Attachment.folder_id,
        Attachment.object_key,
        Attachment.filename,
        Attachment.mime,
        Attachment.byte_size,
        Attachment.created_at,
    ).where(where)

    entries: list[dict] = []
    space_counts = {name: 0 for name in names}
    kind_counts = {entry: 0 for entry in KINDS}
    for row in meta_rows:
        row_folder = row["folder_id"]
        if folder == folders.UNSORTED and row_folder is not None:
            continue
        if matching_folders is not None and row_folder not in matching_folders:
            continue
        alias = aliases[row["space_id"]]
        name = clean_filename(row["filename"], row["object_key"])
        file_kind = kind_of(row["mime"], name)
        if kind is None or file_kind == kind:
            space_counts[alias] += 1
        if space is None or alias == space:
            kind_counts[file_kind] += 1
        if (space is None or alias == space) and (kind is None or file_kind == kind):
            entries.append(
                {
                    "id": row["id"],
                    "space": alias,
                    "object_key": row["object_key"],
                    "filename": name,
                    "kind": file_kind,
                    "byte_size": row["byte_size"],
                    "created_at": row["created_at"],
                }
            )

    total = len(entries)
    entries.sort(key=lambda item: _sort_key(item, sort))
    start = max(0, offset)
    end = start + max(1, min(limit, PAGE_MAX))
    page = entries[start:end]

    if not page:
        return {
            "total": total,
            "spaces": names,
            "space_counts": space_counts,
            "kind_counts": kind_counts,
            "files": [],
        }

    rows = await Attachment.objects().where(
        Attachment.id.is_in([item["id"] for item in page])
    )
    by_id = {row.id: row for row in rows}
    engrams = await _engrams({row.engram_id for row in rows if row.engram_id})
    if paths is None:
        paths = (
            await folders.folder_paths(spaces)
            if any(row.folder_id is not None for row in rows)
            else {}
        )
    return {
        "total": total,
        "spaces": names,
        "space_counts": space_counts,
        "kind_counts": kind_counts,
        "files": [
            {
                "space": item["space"],
                "key": row.object_key,
                "filename": item["filename"],
                "kind": item["kind"],
                "mime": row.mime,
                "size": row.byte_size,
                "description": row.description,
                "added": row.created_at.isoformat(),
                "text_status": row.text_status,
                "pages": row.pages,
                "engram": engrams.get(row.engram_id),
                "folder": (
                    {
                        "id": info["id"],
                        "name": info["name"],
                        "path": info["path"],
                    }
                    if row.folder_id is not None
                    and (info := paths.get(row.folder_id)) is not None
                    else None
                ),
                # Removing a drop deletes its files, so any file that still
                # names a drop came from one that exists.
                "dropped": row.jumpstart_batch is not None,
            }
            for item in page
            if (row := by_id.get(item["id"])) is not None
        ],
    }


async def _engrams(ids: set[UUID]) -> dict[UUID, dict]:
    """Look up the engrams some files belong to.

    A file's engram is in the file's own space, so whoever sees the file
    sees the engram.

    :param ids: engram ids
    :returns: engram id to its ``path`` and ``title``
    """
    if not ids:
        return {}
    rows = await Engram.select(Engram.id, Engram.path, Engram.title).where(
        Engram.id.is_in(list(ids))
    )
    return {row["id"]: {"path": row["path"], "title": row["title"]} for row in rows}
