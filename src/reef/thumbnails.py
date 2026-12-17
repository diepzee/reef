"""Small pictures of stored files, for the Files page.

The worker makes one after a PDF or an image is stored: the PDF's first
page, or the image itself, at most :data:`SIDE` pixels on its longer side.
The file is decoded in the same sandboxed child that reads its text
(:mod:`reef.reading.sandbox`), never in the worker or the app. What comes
back is a fresh colour PNG that holds pixels only, so it is safe to show in
a page, also for a PDF, which is itself never shown in place.

A thumbnail's key follows from the file's (:func:`key_of`), so every path
that erases a file's bytes erases its thumbnail with it
(:func:`reef.attachments.erase_objects`), with no list of its own to keep.
Thumbnails follow the reading switch: they need the same sandbox.
"""

from datetime import timedelta
from uuid import UUID

from reef.access import Principal, arm
from reef.attachments import ObjectStore, S3ObjectStore, _erase_object, key_of
from reef.config import get_settings
from reef.jobs import MAKE_THUMBNAIL, enqueue
from reef.models import Attachment, Job
from reef.reading import FileKind, ReadFailed, local
from reef.reading.kinds import HEAD_BYTES, likely_kind

__all__ = ["MIME", "SIDE", "key_of", "lacking", "make", "request"]

SIDE = 640
"""The most pixels on a thumbnail's longer side: sharp in the preview panel
on a dense screen, and at most about 1.3 MB before compression."""

MIME = "image/png"

RETRY_AFTER = timedelta(hours=24)
"""How long a file whose thumbnail job failed for good waits before the
backfill queues it again."""

READY = "ready"
NONE = "none"

_WRITABLE = "space_id IN (SELECT reef_member_space_ids())"
"""The file is in a space the person may write to. A fixed literal."""


async def request(principal: Principal, attachment_id: UUID) -> bool:
    """Ask for a file's thumbnail, unless a job of this person's already waits.

    :param principal: the person the job runs as
    :param attachment_id: the file
    :returns: True if a job was added; False with reading switched off, or
        when one waits or runs already
    """
    if not get_settings().reading.enabled:
        return False
    await arm(principal)
    waiting = await Job.raw(
        "SELECT 1 FROM jobs WHERE person_id = {} AND kind = {} "
        "AND status IN ('queued', 'running') AND subject_ids = ARRAY[{}]::uuid[]",
        principal.person_id,
        MAKE_THUMBNAIL,
        str(attachment_id),
    )
    if waiting:
        return False
    return await enqueue(principal, MAKE_THUMBNAIL, (attachment_id,))


async def lacking(principal: Principal, limit: int | None = None) -> list[UUID]:
    """List the person's files that could have a thumbnail and have none yet.

    A file whose job failed for good, say because the sandbox could not
    start or its bytes are missing, keeps no status. It is listed again a
    day after that job was queued, not sooner: otherwise every load of the
    index would queue it anew, and a file that makes the worker fail could
    keep it busy without end.

    :param principal: the person
    :param limit: the most files to give; all of them by default
    :returns: ready PDFs and images in spaces the person may write to, with
        no thumbnail status, no job of this person's waiting or running, and
        none queued in the last :data:`RETRY_AFTER`; empty with reading
        switched off
    """
    if not get_settings().reading.enabled:
        return []
    await arm(principal)
    rows = await Attachment.raw(
        "SELECT a.id FROM attachments a WHERE a.status = 'ready' "
        "AND a.thumbnail_status IS NULL "
        "AND (a.mime = 'application/pdf' OR a.mime LIKE 'image/%') "
        "AND a.space_id IN (SELECT reef_member_space_ids()) AND NOT EXISTS ("
        "SELECT 1 FROM jobs j WHERE j.person_id = {} AND j.kind = {} "
        "AND j.subject_ids = ARRAY[a.id] AND (j.status IN ('queued', 'running') "
        "OR j.created_at > LOCALTIMESTAMP - make_interval(secs => {}))) "
        "ORDER BY a.created_at DESC LIMIT {}",
        principal.person_id,
        MAKE_THUMBNAIL,
        RETRY_AFTER.total_seconds(),
        limit if limit is not None else 2**31 - 1,
    )
    return [row["id"] for row in rows]


async def make(
    principal: Principal, attachment_id: UUID, store: ObjectStore | None = None
) -> str | None:
    """Make and store one file's thumbnail.

    A file that is not a PDF or an image, or that cannot be decoded, is
    marked ``none`` and never tried again. Any other failure, such as a
    sandbox that cannot start, is raised: the job fails and is retried.

    :param principal: the person the job runs as
    :param attachment_id: the file
    :param store: where the bytes are; the object store by default
    :returns: ``ready`` or ``none``; also when it was settled before this
        call. None with reading switched off, or for a file that is gone,
        not ready, or not in a space the person may write to.
    :raises SandboxUnavailable: when no child can be started safely
    """
    if not get_settings().reading.enabled:
        return None
    await arm(principal)
    rows = await Attachment.raw(
        "SELECT object_key, filename, thumbnail_status FROM attachments "
        f"WHERE id = {{}} AND status = 'ready' AND {_WRITABLE}",
        attachment_id,
    )
    if not rows:
        return None
    file = rows[0]
    if file["thumbnail_status"] is not None:
        return file["thumbnail_status"]
    store = store or S3ObjectStore()
    data = await store.get(file["object_key"])
    kind = likely_kind(data[:HEAD_BYTES], file["filename"] or "")
    status = NONE
    if kind in (FileKind.PDF, FileKind.IMAGE):
        try:
            picture = await local.thumbnail(data, kind, SIDE)
        except ReadFailed:
            picture = None
        if picture is not None:
            await store.put(key_of(file["object_key"]), picture, MIME)
            status = READY
    # The row may be gone by now: then nothing is updated, and the picture
    # just stored is an orphan under the deleted file's key. Erase it.
    kept = await Attachment.raw(
        "UPDATE attachments SET thumbnail_status = {} WHERE id = {} RETURNING id",
        status,
        attachment_id,
    )
    if not kept and status == READY:
        await _erase_object(key_of(file["object_key"]), store)
        return None
    return status
