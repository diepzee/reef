"""Stored files as a reader sees them: their names, their kinds and their text.

Read only. A file does not record who added it, so nothing here says so.
"""

import re
from pathlib import PurePosixPath
from uuid import UUID

from reef.access import Principal
from reef.attachments import get_attachment, key_of
from reef.models import Attachment, Engram, FilePage
from reef.tags import tags_of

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
    :returns: ``pdf``, ``image``, ``document``, ``text`` or ``other``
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


#: What a file without a usable name is called, by kind.
_UNTITLED = {
    "pdf": "Untitled PDF",
    "image": "Untitled image",
    "document": "Untitled document",
    "text": "Untitled text",
    "other": "Untitled file",
}


def display_name(filename: str, object_key: str = "", mime: str = "") -> str:
    """Give the name a reader should see for a stored file.

    The page and the assistant must call a file the same thing, so both
    use this: the plain basename, or "Untitled PDF" and the like when the
    file has no name of its own. Never a storage key or a folder path.

    :param filename: the raw filename stored on the attachment row
    :param object_key: the attachment's storage key, never to be surfaced
    :param mime: the stored content type, to say what kind of file it is
    :returns: a name that is never empty
    """
    name = clean_filename(filename, object_key)
    return name or _UNTITLED[kind_of(mime, name)]


async def describe_files(
    ids: list[UUID], aliases: dict[UUID, str], paths: dict[UUID, dict]
) -> dict[UUID, dict]:
    """Say what the website shows of some files, without their content.

    :param ids: the files, in a transaction armed for the reader
    :param aliases: the reader's name for each of their spaces
    :param paths: the folders, as :func:`reef.folders.folder_paths` returns them
    :returns: per file what :func:`reef.items.list_items` puts under ``file``
    """
    rows = await Attachment.objects().where(Attachment.id.is_in(ids))
    tags = await tags_of(ids)
    engrams = await _engrams({row.engram_id for row in rows if row.engram_id})
    described = {}
    for row in rows:
        name = clean_filename(row.filename, row.object_key)
        folder = paths.get(row.folder_id)
        described[row.id] = {
            "space": aliases[row.space_id],
            "key": row.object_key,
            "filename": name,
            "kind": kind_of(row.mime, name),
            "mime": row.mime,
            "size": row.byte_size,
            "description": row.description,
            "tags": tags.get(row.id, []),
            "added": row.created_at.isoformat(),
            "text_status": row.text_status,
            "pages": row.pages,
            "engram": engrams.get(row.engram_id),
            "folder": folder and {key: folder[key] for key in ("id", "name", "path")},
            # Removing a drop deletes its files, so any file that still
            # names a drop came from one that exists.
            "dropped": row.jumpstart_batch is not None,
            # True when a small picture of the file can be asked for.
            "thumbnail": row.thumbnail_status == "ready",
        }
    return described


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


async def read_page(
    principal: Principal, space: str, key: str, number: int
) -> dict | None:
    """Give one page of the text read from a file, for the preview panel.

    :param principal: the signed-in person
    :param space: their name for the file's space
    :param key: the file's key
    :param number: the page wanted, counted from 1
    :returns: ``page``, ``pages`` (how many pages were read; 0 when the file
        was not read) and ``text``, or None when they cannot see the file
    :raises AccessDenied: when the person has no space of that name
    """
    attachment = await get_attachment(principal, space, key)
    if attachment is None:
        return None
    rows = await FilePage.raw(
        "SELECT number, text, count(*) OVER () AS pages FROM file_pages "
        "WHERE attachment_id = {} ORDER BY number LIMIT 1 OFFSET {}",
        attachment.id,
        max(number, 1) - 1,
    )
    if not rows:
        total = await FilePage.count().where(FilePage.attachment_id == attachment.id)
        return {"page": 0, "pages": total, "text": ""}
    return {"page": number, "pages": rows[0]["pages"], "text": rows[0]["text"]}


async def thumbnail_key(principal: Principal, space: str, key: str) -> str | None:
    """Give the key of a file's stored thumbnail, for the website.

    :param principal: the signed-in person
    :param space: their name for the file's space
    :param key: the file's key
    :returns: the thumbnail's key, or None when they cannot see the file or
        it has no thumbnail
    :raises AccessDenied: when the person has no space of that name
    """
    attachment = await get_attachment(principal, space, key)
    if attachment is None or attachment.thumbnail_status != "ready":
        return None
    return key_of(key)
