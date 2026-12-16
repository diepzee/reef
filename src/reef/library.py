"""The file library: every stored file a person can see, across their spaces.

Read only. It lists what :class:`reef.models.Attachment` already records and
nothing else: no file content, and no text that was read from a file. A file
does not record who added it, so the library cannot filter on that.
"""

from uuid import UUID

from reef.access import Principal, accessible_spaces, alias_map
from reef.models import Attachment, AttachmentStatus, Engram

#: Most files one request returns.
PAGE_MAX = 200


def _like(text: str) -> str:
    """Turn what a person typed into a pattern that matches it literally.

    :param text: the search words
    :returns: an ``ILIKE`` pattern with ``%``, ``_`` and ``\\`` escaped
    """
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_files(
    principal: Principal,
    *,
    space: str | None = None,
    query: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """List stored files the principal can see, newest first.

    Only files whose bytes reached storage are listed, as in the index. A
    space name the principal does not have gives an empty list, not an
    error: the page offers only the person's own spaces, so anything else
    is a stale address.

    :param principal: the authenticated person
    :param space: the caller's name for one space, or None for all
    :param query: words to find in a file's name or description
    :param limit: how many files to return, at most :data:`PAGE_MAX`
    :param offset: how many files to skip
    :returns: ``total``, ``files`` and ``spaces``, the names to filter by
    """
    aliases = await alias_map(principal)
    spaces = [found.id for found in await accessible_spaces(principal)]
    names = [aliases[space_id] for space_id in spaces]
    wanted = [space_id for space_id in spaces if space in (None, aliases[space_id])]
    if not wanted:
        return {"total": 0, "files": [], "spaces": names}

    where = Attachment.space_id.is_in(wanted) & (
        Attachment.status == AttachmentStatus.READY.value
    )
    if query.strip():
        pattern = _like(query.strip())
        where = where & (
            Attachment.filename.ilike(pattern) | Attachment.description.ilike(pattern)
        )
    total = await Attachment.count().where(where)
    rows = (
        await Attachment.objects()
        .where(where)
        .order_by(Attachment.created_at, ascending=False)
        .order_by(Attachment.object_key)
        .limit(max(1, min(limit, PAGE_MAX)))
        .offset(max(0, offset))
    )
    engrams = await _engrams({row.engram_id for row in rows if row.engram_id})
    return {
        "total": total,
        "spaces": names,
        "files": [
            {
                "space": aliases[row.space_id],
                "key": row.object_key,
                "filename": row.filename or row.object_key.rsplit("/", 1)[-1],
                "mime": row.mime,
                "size": row.byte_size,
                "description": row.description,
                "added": row.created_at.isoformat(),
                "text_status": row.text_status,
                "pages": row.pages,
                "engram": engrams.get(row.engram_id),
                # Removing a drop deletes its files, so any file that still
                # names a drop came from one that exists.
                "dropped": row.jumpstart_batch is not None,
            }
            for row in rows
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
