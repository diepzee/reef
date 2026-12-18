"""Join a document that was stored in parts back into one PDF.

Until 20 August 2026 the transport refused an upload over 4 MiB, so larger
PDFs were cut into parts first and stored as ``name.pdf (part1of4)``,
``name.pdf (part2of4)`` and so on. A chat assistant can still be made to do
that by its own limits. Reef never cuts a stored file itself.

A set is offered for joining when it is complete and unambiguous
(:func:`sets`). The worker joins it in the sandboxed child that reads files
(:mod:`reef.reading.sandbox`), stores the joined PDF as a new file in the
parts' space, folder and engram, queues it for reading, and removes the
parts' rows, all in the job's one transaction. The parts' bytes are erased
after that commit. Joining follows the reading switch: it needs the sandbox.
"""

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

from reef.access import Principal, arm
from reef.attachments import ObjectStore, S3ObjectStore, _erase_object, erase_objects
from reef.config import get_settings
from reef.db import after_commit
from reef.jobs import JOIN_PARTS, enqueue
from reef.models import Attachment, AttachmentStatus, Job
from reef.reading import ReadFailed, local
from reef.reading.kinds import HEAD_BYTES

__all__ = ["PartSet", "drop_covered", "join", "request", "sets", "summary"]

PDF = "application/pdf"

_PART = re.compile(
    r"^(?P<name>.*?)\s*\(\s*part\s*(?P<number>\d+)\s*of\s*(?P<total>\d+)\s*\)\s*$",
    re.IGNORECASE | re.DOTALL,
)
"""A part's file name: the document's name, then which part of how many."""

_MARK = re.compile(r"part\s*\d+\s*of\s*\d+", re.IGNORECASE)
"""The part mark, as a description may repeat it."""

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

MAX_SIZE_FACTOR = 2
"""A joined file may be this many times the upload limit. The limit bounds
what one request may carry; a joined file arrived in several. The worker
holds the parts, their concatenation and the child's answer at once, about
five times the parts' size, so this bounds its memory."""

_erasing: set[asyncio.Task] = set()
"""Erasures still running after their job's commit, kept so they finish."""


@dataclass(frozen=True)
class PartSet:
    """One document stored in parts, complete and ready to join."""

    space_id: UUID
    folder_id: UUID | None
    engram_id: UUID | None
    name: str
    """The joined file's name: a part's name without its mark."""
    ids: tuple[UUID, ...]
    """The parts, first to last."""
    stored_at: datetime
    """When the first of the parts was stored."""


def _described(descriptions: list[str]) -> str:
    """Make one description from the parts' descriptions.

    A sentence that says which part a file is belongs to no joined file, so
    it is left out. What remains is usually the same for every part.

    :param descriptions: the parts' descriptions, first to last
    :returns: the remaining text of each part, once each, in order
    """
    kept: list[str] = []
    for description in descriptions:
        sentences = _SENTENCE_END.split(description.strip())
        text = " ".join(s for s in sentences if not _MARK.search(s)).strip()
        if text and text not in kept:
            kept.append(text)
    return "\n".join(kept)


async def sets(principal: Principal, *, covered: bool = False) -> list[PartSet]:
    """List the person's documents that are stored in parts and can be joined.

    A set is listed when every part from 1 to its total is there exactly
    once, as a ready PDF, in one space the person may write to, in one
    folder and linked to one engram or to none. It is left out when a ready
    file already has the joined name in that space, as after a join that
    was cut short, and when the parts together exceed
    :data:`MAX_SIZE_FACTOR` times the upload limit.

    With ``covered`` the answer is the other sets: those whose whole
    document is stored as well, so that the parts are copies to drop and not
    to join (:func:`drop_covered`). A set counts as covered when exactly one
    ready PDF has the joined name in that space, in the parts' folder and
    linked to the parts' engram, and it has as many pages as the parts have
    together.

    :param principal: the person
    :param covered: list the covered sets instead
    :returns: the sets, oldest first; empty with reading switched off
    """
    if not get_settings().reading.enabled:
        return []
    await arm(principal)
    rows = await Attachment.raw(
        "SELECT id, space_id, folder_id, engram_id, filename, byte_size, pages, "
        "created_at FROM attachments WHERE status = 'ready' AND mime = {} "
        "AND filename ~* '\\(\\s*part\\s*\\d+\\s*of\\s*\\d+\\s*\\)\\s*$' "
        "AND space_id IN (SELECT reef_member_space_ids())",
        PDF,
    )
    grouped: dict[tuple, list[tuple[int, dict]]] = {}
    for row in rows:
        found = _PART.match(row["filename"])
        if not found or not found["name"]:
            continue
        key = (
            row["space_id"],
            row["folder_id"],
            row["engram_id"],
            found["name"],
            int(found["total"]),
        )
        grouped.setdefault(key, []).append((int(found["number"]), row))
    if not grouped:
        return []
    taken = await Attachment.raw(
        "SELECT space_id, filename, folder_id, engram_id, mime, pages "
        "FROM attachments WHERE status = 'ready' "
        "AND filename = ANY({}) AND space_id IN (SELECT reef_member_space_ids())",
        sorted({key[3] for key in grouped}),
    )
    names_taken: dict[tuple, list[dict]] = {}
    for row in taken:
        names_taken.setdefault((row["space_id"], row["filename"]), []).append(row)
    limit = MAX_SIZE_FACTOR * get_settings().files.max_bytes
    found_sets: list[PartSet] = []
    for (space_id, folder_id, engram_id, name, total), parts in grouped.items():
        parts.sort(key=lambda part: part[0])
        # The count comes first: a name may claim any number of parts.
        if total < 2 or len(parts) != total:
            continue
        if [number for number, _ in parts] != list(range(1, total + 1)):
            continue
        wholes = names_taken.get((space_id, name), [])
        if covered:
            pages = [row["pages"] for _, row in parts]
            if (
                len(wholes) != 1
                or wholes[0]["mime"] != PDF
                or wholes[0]["folder_id"] != folder_id
                or wholes[0]["engram_id"] != engram_id
                or None in pages
                or wholes[0]["pages"] != sum(pages)
            ):
                continue
        elif wholes or sum(row["byte_size"] for _, row in parts) > limit:
            continue
        found_sets.append(
            PartSet(
                space_id=space_id,
                folder_id=folder_id,
                engram_id=engram_id,
                name=name,
                ids=tuple(row["id"] for _, row in parts),
                stored_at=min(row["created_at"] for _, row in parts),
            )
        )
    return sorted(found_sets, key=lambda found: (found.stored_at, found.name))


async def drop_covered(principal: Principal) -> list[str]:
    """Remove the rows of parts whose whole document is stored as well.

    Call this inside a transaction, and erase the returned objects only
    after it has committed (:func:`reef.attachments.erase_objects`).

    :param principal: the person
    :returns: the object keys of the removed parts
    """
    keys: list[str] = []
    for one in await sets(principal, covered=True):
        gone = await Attachment.raw(
            "DELETE FROM attachments WHERE id = ANY({}) RETURNING object_key",
            list(one.ids),
        )
        keys.extend(row["object_key"] for row in gone)
    return keys


async def _waiting(principal: Principal) -> set[tuple[UUID, ...]]:
    """Return the sets of parts a join job of this person's waits or runs for.

    :param principal: the person, armed
    :returns: the jobs' subjects
    """
    rows = await Job.raw(
        "SELECT subject_ids FROM jobs WHERE person_id = {} AND kind = {} "
        "AND status IN ('queued', 'running')",
        principal.person_id,
        JOIN_PARTS,
    )
    return {tuple(row["subject_ids"]) for row in rows}


async def _tried(principal: Principal) -> set[tuple[UUID, ...]]:
    """Return the sets of parts a join job of this person's has ended for.

    A set that is still there after its job ended could not be joined: a
    part cannot be opened, say. It is not offered again, or every click
    would fetch all its parts once more for nothing.

    :param principal: the person, armed
    :returns: the ended jobs' subjects
    """
    rows = await Job.raw(
        "SELECT subject_ids FROM jobs WHERE person_id = {} AND kind = {} "
        "AND status NOT IN ('queued', 'running')",
        principal.person_id,
        JOIN_PARTS,
    )
    return {tuple(row["subject_ids"]) for row in rows}


async def summary(principal: Principal) -> dict:
    """Count what could be joined, for ``scripts/join_parts.py``.

    :param principal: the person
    :returns: ``sets`` still to join and the ``files`` in them, how many of
        those sets a job is ``joining`` already, and how many sets ``failed``:
        still there after a job ended for them
    """
    found = await sets(principal)
    waiting = await _waiting(principal) if found else set()
    tried = await _tried(principal) if found else set()
    open_sets = [one for one in found if one.ids not in tried]
    return {
        "sets": len(open_sets),
        "files": sum(len(one.ids) for one in open_sets),
        "joining": sum(1 for one in open_sets if one.ids in waiting),
        "failed": len(found) - len(open_sets),
    }


async def request(principal: Principal) -> int:
    """Queue a join for every set that has none waiting and none ended.

    :param principal: the person the jobs run as
    :returns: how many jobs were added
    """
    found = await sets(principal)
    if not found:
        return 0
    settled = await _waiting(principal) | await _tried(principal)
    queued = 0
    for one in found:
        if one.ids not in settled and await enqueue(principal, JOIN_PARTS, one.ids):
            queued += 1
    return queued


async def join(
    principal: Principal, ids: tuple[UUID, ...], store: ObjectStore | None = None
) -> str:
    """Join one set of parts into one stored PDF, and remove the parts.

    The set is looked up again first, so a job for parts that changed since
    it was queued does nothing. The child reports each part's page count;
    a part whose count differs from what reading found is not trusted, and
    nothing is joined. The joined file takes the parts' space, folder and
    engram, the date the first part was stored, and one description made
    from theirs. It is read anew, as any stored file is.

    Call this inside the job's transaction: the joined file's row and the
    removal of the parts' rows commit together, and the parts' bytes are
    erased only after that.

    :param principal: the person the job runs as
    :param ids: the parts, first to last
    :param store: where the bytes are; the object store by default
    :returns: ``joined``; ``skipped`` when the set is no longer there to
        join or reading is switched off; ``unreadable`` when a part cannot
        be opened or its pages do not add up
    :raises SandboxUnavailable: when no child can be started safely
    """
    if not get_settings().reading.enabled:
        return "skipped"
    await arm(principal)
    # Locked before the set is looked up again: a second job for the same
    # parts waits here, then finds them gone, and a part cannot be deleted
    # or moved while it is being joined.
    rows = await Attachment.raw(
        "SELECT id, object_key, description, pages FROM attachments "
        "WHERE id = ANY({}) ORDER BY id FOR UPDATE",
        list(ids),
    )
    found = next((one for one in await sets(principal) if one.ids == tuple(ids)), None)
    if found is None or len(rows) != len(found.ids):
        return "skipped"
    by_id = {row["id"]: row for row in rows}
    parts = [by_id[part] for part in found.ids]
    store = store or S3ObjectStore()
    data = [await store.get(part["object_key"]) for part in parts]
    try:
        pdf, counts = await local.join(data)
    except ReadFailed:
        return "unreadable"
    del data
    if any(
        part["pages"] is not None and part["pages"] != count
        for part, count in zip(parts, counts, strict=True)
    ):
        return "unreadable"
    key = f"attachments/{uuid4().hex}-{sha256(pdf).hexdigest()[:16]}"
    await store.put(key, pdf, PDF)
    try:
        attachment = Attachment(
            space_id=found.space_id,
            engram_id=found.engram_id,
            folder_id=found.folder_id,
            object_key=key,
            filename=found.name,
            mime=PDF,
            byte_size=len(pdf),
            description=_described([part["description"] for part in parts])
            or found.name,
            status=AttachmentStatus.READY.value,
            created_at=found.stored_at,
        )
        await attachment.save()
        # Imported here: reef.filetext reads through reef.attachments too.
        from reef.filetext import queue_reading

        await queue_reading(principal, attachment, pdf[:HEAD_BYTES])
        gone = await Attachment.raw(
            "DELETE FROM attachments WHERE id = ANY({}) RETURNING id", list(found.ids)
        )
        if len(gone) != len(found.ids):
            # Never keep a joined file beside parts that were not removed.
            raise RuntimeError("the parts changed while they were joined")
    except (Exception, asyncio.CancelledError):
        # No row will name the joined bytes: do not leave them behind.
        await _erase_object(key, store)
        raise
    old_keys = [part["object_key"] for part in parts]

    def erase() -> None:
        """Erase the parts' bytes, now that their rows are gone for good."""
        task = asyncio.get_running_loop().create_task(erase_objects(old_keys, store))
        _erasing.add(task)
        task.add_done_callback(_erasing.discard)

    after_commit(erase)
    return "joined"
