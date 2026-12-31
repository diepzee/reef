"""File attachments: metadata in Postgres, bytes in object storage.

:func:`add_attachment` is the one function in this codebase that manages its
own transactions rather than running inside a caller's
:func:`reef.db.transaction_scope`. It has to: the pending row must be
*committed* before the bytes are written, and a commit is what ends a
transaction. Callers must therefore not wrap it.
"""

import asyncio
import logging
import re
from hashlib import sha256
from typing import Protocol
from uuid import UUID, uuid4

import boto3

from reef import onboarding, usage
from reef.access import Principal, arm, resolve_space, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.models import AccessKind, Attachment, AttachmentStatus, Engram
from reef.reading.kinds import HEAD_BYTES
from reef.tags import clean_tags, set_tags

logger = logging.getLogger(__name__)

MIME_RE = re.compile(r"[A-Za-z0-9][\w.+-]*/[A-Za-z0-9][\w.+-]*\Z")
"""A content type, and nothing else.

The value is echoed into an S3 ``ContentType`` and into a signed URL's query
string, so it is matched against a shape rather than merely length-checked.
"""

INLINE_MIMES = frozenset(
    {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"}
)
"""Types a browser may render in place, because a page embeds them.

Raster images only. ``image/svg+xml`` is deliberately absent: an SVG is a
document that can carry script, and it is embedded by exactly the same
Markdown syntax as a PNG, so a co-member could hand a reader a drawing that
is really a program. Everything outside this set is delivered as an opaque
download instead -- which is what the ``/api/files`` link surface wants
anyway.
"""

_DOWNLOAD_MIME = "application/octet-stream"

_DELETE_ATTEMPTS = 3
"""How often deletion tries to remove each file's bytes after its row is gone."""

_DELETE_PAUSE = 0.5
"""Seconds to wait before the second try. The third waits twice as long."""


def _delivery(mime: str, filename: str) -> tuple[str, str]:
    """Return the content type and disposition a stored file is served with.

    Bytes arrive with a caller-supplied type and are stored with it, so
    ``store_file`` can be told a ``receipt.pdf`` is ``text/html`` and the
    object store will faithfully serve it as a document. The bucket is a
    different origin from the app, so this is not an XSS into reef -- but it
    is a reader clicking a file their space described as a receipt and getting
    a live engram, which is a good enough phishing primitive to close.

    Overriding at signing time rather than at upload keeps the stored bytes
    and their declared type intact for export, and fixes the existing objects
    too: every fetch goes through a fresh signature.

    :param mime: the stored content type
    :param filename: the stored filename, for the download's name
    :returns: the ``Content-Type`` and ``Content-Disposition`` to sign with
    """
    safe_name = _header_safe(filename) or "download"
    if mime in INLINE_MIMES:
        return mime, f'inline; filename="{safe_name}"'
    return _DOWNLOAD_MIME, f'attachment; filename="{safe_name}"'


def _header_safe(value: str) -> str:
    """Strip what must never reach a ``Content-Disposition`` header.

    Quotes and separators would end the quoted filename early; control
    characters -- carriage return and newline above all -- are the classic
    header-splitting payload. Both are removed rather than escaped, because
    a filename is a label here and nothing depends on it round-tripping.

    :param value: the stored filename
    :returns: the filename with unsafe characters removed
    """
    return "".join(
        char for char in value if ord(char) >= 32 and char not in '"\\;\x7f'
    ).strip()


class ObjectStore(Protocol):
    """Blob storage for attachment bytes."""

    async def put(self, key: str, data: bytes, mime: str) -> None:
        """Store bytes under a key."""

    async def signed_url(
        self, key: str, expires_in: int, *, mime: str = "", filename: str = ""
    ) -> str:
        """Return a time-limited URL for a key, with safe delivery headers."""

    async def get(self, key: str) -> bytes:
        """Return the bytes stored under a key."""

    async def delete(self, key: str) -> None:
        """Remove the bytes stored under a key."""


async def _storage_thread(function, *args, **kwargs):
    """Keep the public operation lease until uncancellable storage IO stops."""
    from reef import workload

    op = workload.current()
    if op is None or op.id is None:
        return await asyncio.to_thread(function, *args, **kwargs)
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Cancelling to_thread only detaches its waiter. Do not let another
        # export/upload start while the old storage request still runs.
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:  # noqa: BLE001 — preserve the caller cancellation.
                break
        if not task.cancelled():
            task.exception()
        raise


class S3ObjectStore:
    """R2 via the S3 API; blocking boto3 calls offloaded from the event loop."""

    def __init__(self) -> None:
        settings = get_settings()
        self._bucket = settings.files.bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.files.endpoint,
            aws_access_key_id=settings.files.access_key,
            aws_secret_access_key=settings.files.secret_key,
            # R2 signs against the pseudo-region "auto". Pinned rather than
            # left to boto3's resolution, which reads AWS_REGION and
            # ~/.aws/config: a developer machine with either set signs with a
            # different region than the container, which has neither and falls
            # back to us-east-1. Same code, two signatures, one of them only
            # failing in production.
            region_name="auto",
        )

    async def put(self, key: str, data: bytes, mime: str) -> None:
        """Store bytes under a key.

        :param key: object key
        :param data: raw bytes
        :param mime: content type
        """

        def write():
            try:
                self._client.put_object(
                    Bucket=self._bucket, Key=key, Body=data, ContentType=mime
                )
            except Exception:
                # A timeout can follow an accepted write. Attachment keys
                # are unique to this attempt. Thumbnails may be replacements.
                if key.startswith("attachments/"):
                    self._delete(key)
                raise

        await _storage_thread(write)

    async def signed_url(
        self, key: str, expires_in: int, *, mime: str = "", filename: str = ""
    ) -> str:
        """Return a presigned URL that dictates how the bytes are delivered.

        ``response-content-type`` and ``response-content-disposition`` are
        part of the signature, so a reader cannot strip them off the URL to
        get the stored type back -- an altered query string simply fails to
        verify. See :func:`_delivery` for what is chosen and why.

        Called without a ``mime`` (an export, a caller that has no row) the
        object is delivered as an opaque download, which is the safe default.

        :param key: object key
        :param expires_in: lifetime in seconds
        :param mime: the stored content type, when the caller has the row
        :param filename: the stored filename, for the download's name
        :returns: the URL
        """
        content_type, disposition = _delivery(mime, filename)
        return await _storage_thread(
            self._client.generate_presigned_url,
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ResponseContentType": content_type,
                "ResponseContentDisposition": disposition,
            },
            ExpiresIn=expires_in,
        )

    async def get(self, key: str) -> bytes:
        """Read an object's bytes, primarily for a full data export.

        :param key: object key
        :returns: raw stored bytes
        """

        def read() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            body = response["Body"]
            try:
                return body.read()
            finally:
                body.close()

        return await _storage_thread(read)

    async def delete(self, key: str) -> None:
        """Remove the object stored under a key.

        S3 delete is idempotent -- removing a key that is already gone
        succeeds -- which is what the caller wants after a partial failure.

        :param key: object key
        """
        await _storage_thread(self._delete, key)

    def _delete(self, key):
        self._client.delete_object(Bucket=self._bucket, Key=key)


async def add_attachment(
    principal: Principal, alias: str, data: bytes, mime: str, **kwargs
) -> Attachment:
    """Account once for every file path, including replaced Jumpstart uploads."""
    from reef import workload

    async with workload.operation(principal):
        await workload.upload(principal, len(data))
        return await _add_attachment(principal, alias, data, mime, **kwargs)


async def _add_attachment(
    principal: Principal,
    alias: str,
    data: bytes,
    mime: str,
    *,
    filename: str = "",
    description: str,
    store: ObjectStore,
    engram_path: str | None = None,
    folder: str | None = None,
    folder_id: UUID | None = None,
    tags: list[str] | None = None,
    jumpstart_batch: UUID | None = None,
    jumpstart_item: int | None = None,
    via: AccessKind | None = AccessKind.WRITE,
) -> Attachment:
    """Store a file: pending row committed, bytes to storage, then flip to ready.

    The mandatory description makes arbitrary files useful in an index-first
    design — bytes cannot go into context every turn, but descriptions can.
    The pending row is committed on its own before the bytes ever reach
    storage, so a crash at any point after that — including the narrow
    window right after ``store.put`` succeeds but before the ready flip
    commits — leaves, at worst, a pending row (invisible to the readers,
    which filter on ready) and an orphan object; it never loses the row
    entirely and never leaves a ready row with missing bytes. Because the
    principal binding is transaction-local, each of the two transactions
    below arms RLS for itself.

    **Must not be called inside an open transaction** — it opens two.

    :param principal: the authenticated person
    :param alias: ``personal`` or a shared-space slug
    :param data: file bytes
    :param mime: content type
    :param filename: original human-readable filename, when known
    :param description: text description, always required
    :param store: object store to write to
    :param engram_path: engram in the same space to associate with, if any
    :param folder: optional folder path; missing folders are created
    :param folder_id: an existing folder selected in the app; takes precedence
    :param tags: its tags, if any
    :param jumpstart_batch: private drop, only supplied by the Jumpstart upload
    :param jumpstart_item: immutable manifest slot within that drop
    :param via: how to record this as use, or None when no person did it
    :raises reef.tags.TagsRefused: for a tag that is too long, or too many
    :returns: the stored attachment, status READY
    """
    retired_keys = []
    timestamp = {}
    async with transaction_scope():
        if jumpstart_batch is not None:
            from reef import jumpstart

            if alias != "personal" or jumpstart_item is None:
                raise jumpstart.JumpstartRefused("Drops go to the personal space only.")
            await jumpstart.prepare(principal, jumpstart_batch, jumpstart_item)
            retired_keys = await jumpstart.retire_upload(
                jumpstart_batch, jumpstart_item
            )
            # Jumpstart expiry reads this same database clock, not the host timezone.
            timestamp = (await Attachment.raw("SELECT LOCALTIMESTAMP AS created_at"))[0]
        space = await resolve_writable_space(principal, alias)
        from reef.folders import ensure_folder_path, existing_destination

        if folder_id is not None:
            folder_id = await existing_destination(principal, space.id, folder_id)
        else:
            folder_id, _ = await ensure_folder_path(principal, space.id, folder)
        engram_id = None
        if engram_path is not None:
            engram = (
                await Engram.objects()
                .where(Engram.space_id == space.id, Engram.path == engram_path)
                .first()
            )
            engram_id = engram.id if engram else None
        # Opaque: never derived from space.id, which must not cross the tool
        # boundary (it would let two keys sharing a prefix reveal they're the
        # same space, an internal-identifier correlation leak).
        #
        # The constant "attachments/" prefix is safe for that reason too --
        # every attachment carries it, so it distinguishes nothing. The
        # prefix may not be locked: forgetting a file erases its object. The
        # recovery copies live in the backups bucket, see reef.recovery.
        key = f"attachments/{uuid4().hex}-{sha256(data).hexdigest()[:16]}"
        attachment = Attachment(
            space_id=space.id,
            engram_id=engram_id,
            folder_id=folder_id,
            object_key=key,
            filename=filename,
            mime=mime,
            byte_size=len(data),
            description=description,
            status=AttachmentStatus.PENDING.value,
            jumpstart_batch=jumpstart_batch,
            jumpstart_item=jumpstart_item,
            **timestamp,
        )
        await attachment.save()
        if tags:
            await set_tags(attachment.id, clean_tags(tags))

    await erase_objects(retired_keys, store)
    try:
        await store.put(key, data, mime)
    except (Exception, asyncio.CancelledError):
        # The row is committed and the bytes are not coming. Left PENDING it
        # is indistinguishable from an upload still in flight, so it sits
        # there forever: invisible to every reader, counted by nothing,
        # cleanable by nobody. FAILED says what happened, and is a state a
        # sweep can act on. Best effort -- if this write fails too the
        # original error is still what the caller must hear, so it is
        # swallowed rather than allowed to mask the cause.
        try:
            async with transaction_scope():
                await arm(principal)
                attachment.status = AttachmentStatus.FAILED.value
                await attachment.save(columns=[Attachment.status])
        except Exception:
            logger.exception("could not mark attachment %s failed", key)
        raise

    # A second transaction, because the first one had to commit. The RLS
    # principal was bound transaction-locally and is therefore gone; without
    # re-arming, FORCE RLS hides the pending row and the flip updates nothing.
    #
    # Reading is queued in the same transaction, so a ready file always has
    # its job, or its status says why it needs none. Imported here because
    # reef.filetext reads the bytes through this module's object store.
    from reef.filetext import queue_reading

    try:
        async with transaction_scope():
            await arm(principal)
            if jumpstart_batch is not None:
                from reef import jumpstart

                await jumpstart.locked(principal, jumpstart_batch)
                if not await Attachment.exists().where(Attachment.id == attachment.id):
                    raise jumpstart.JumpstartRefused(
                        "This upload expired; its replacement is kept."
                    )
            attachment.status = AttachmentStatus.READY.value
            await attachment.save(columns=[Attachment.status])
            if jumpstart_batch is not None:
                await jumpstart.claim(principal, attachment.id)
            await queue_reading(principal, attachment, data[:HEAD_BYTES])
            if via is not None and jumpstart_batch is None:
                await usage.record(principal, attachment.id, via, kind="file")
            await onboarding.saved(principal)
    except (Exception, asyncio.CancelledError):
        # No ready row committed: release the reservation and remove the
        # object even for ordinary uploads. The caller still gets the error.
        try:
            async with transaction_scope():
                await arm(principal)
                await Attachment.delete().where(Attachment.id == attachment.id)
            await erase_objects([key], store)
        except Exception:  # noqa: BLE001 -- preserve the original failure
            logger.warning("could not clean up an unfinished upload")
        raise
    return attachment


def key_of(object_key: str) -> str:
    """Give the key a file's thumbnail is stored under.

    It follows from the file's own key, so erasing a file never needs to
    look a thumbnail up. Under a prefix of its own, because the bucket's
    lock rules go by prefix (see :func:`add_attachment`) and a thumbnail can
    always be made again.

    :param object_key: the file's key
    :returns: the thumbnail's key, whether or not one is stored
    """
    return f"thumbnails/{object_key}"


async def erase_objects(keys: list[str], store: ObjectStore | None = None) -> None:
    """Best-effort removal of object bytes whose rows are already gone.

    Call this *after* the transaction that removed the rows has committed,
    for the reason :func:`delete_attachment` sets out: the two stores cannot
    be made atomic, and bytes with no row are the safer wreckage. Each key is
    retried independently, as for individual file deletion. Exhausted retries
    are logged without file details or a traceback, and processing continues
    with the next key. The rows are gone either way, so raising a storage
    error here would report a failure for an operation that already succeeded.
    Cancellation still propagates.

    Each file's thumbnail goes with it (:func:`key_of`); erasing one that
    was never made does nothing.

    :param keys: object keys to erase
    :param store: object store; defaults to the real S3 one
    """
    if not keys:
        return
    store = store or S3ObjectStore()
    for key in keys:
        await _erase_object(key, store)
        await _erase_object(key_of(key), store)


async def _erase_object(key: str, store: ObjectStore) -> None:
    """Retry removal of bytes after commit, reporting only the error class.

    Error messages, chained exceptions and traceback details can name the
    file, so none belong in the log. Catching Exception leaves cancellation
    free to propagate, including during backoff.

    :param key: object key whose metadata has already been removed
    :param store: object store to delete from
    """
    for attempt in range(1, _DELETE_ATTEMPTS + 1):
        try:
            await store.delete(key)
            return
        # Broad on purpose: whatever the store raises, the row is gone.
        except Exception as error:  # noqa: BLE001
            if attempt == _DELETE_ATTEMPTS:
                logger.error(
                    "could not remove a deleted file's bytes in %d attempts (%s)",
                    attempt,
                    type(error).__name__,
                )
            else:
                await asyncio.sleep(_DELETE_PAUSE * 2 ** (attempt - 1))


async def delete_attachment(
    principal: Principal,
    alias: str,
    key: str,
    store: ObjectStore,
    *,
    expected_space_id: str | None = None,
) -> bool:
    """Remove an attachment's row and its bytes.

    The row is deleted and committed *before* the object, deliberately. The
    two stores cannot be made atomic, so the choice is which half-failure to
    prefer:

    - object first: a crash leaves a row whose bytes 404. The index advertises
      a file that cannot be fetched, and nothing detects it until something
      reaches for the pixels. This happened once by hand on 7 Aug 2026.
    - row first: a crash leaves bytes with no row. They cost storage and
      nothing else -- unreachable, since keys are opaque and only ever read
      back through the metadata that no longer exists.

    The second is strictly the safer wreckage, so the row goes first.

    Once the row is gone the file is deleted, whatever the object store does
    next: a retry would find no row and could not reach the bytes again. So
    a failing store is tried :data:`_DELETE_ATTEMPTS` times here, and never
    raises. If every try fails the bytes stay, and the log says so with the
    class of the error only: the key and the error's message both name the
    file.

    :param principal: the authenticated person
    :param alias: ``personal`` or a shared-space slug
    :param key: object key
    :param store: object store to delete the bytes from
    :param expected_space_id: the space identity a confirmation was issued for,
        as text; None when no confirmation check is needed
    :returns: True if an attachment was removed, False if it was not found
        or the space no longer matches the confirmation
    """
    async with transaction_scope():
        await arm(principal)
        space = await resolve_writable_space(principal, alias)
        if expected_space_id is not None and str(space.id) != expected_space_id:
            return False
        existing = (
            await Attachment.objects()
            .where(Attachment.space_id == space.id, Attachment.object_key == key)
            .lock_rows()
            .first()
        )
        if existing is None:
            return False
        await Attachment.delete().where(
            Attachment.space_id == space.id, Attachment.object_key == key
        )

    await _erase_object(key, store)
    await _erase_object(key_of(key), store)
    return True


async def get_attachment(
    principal: Principal, alias: str, key: str
) -> Attachment | None:
    """Fetch attachment metadata, scoped to a space the principal can see.

    READY only, matching the index. A PENDING row's bytes have not reached
    the object store yet -- or never did, because the upload failed between the
    two transactions :func:`add_attachment` uses. Handing back a signed URL
    for one produces a link that 404s at the bucket, which reads as reef
    losing a file rather than as an upload that never finished.

    :param principal: the authenticated person
    :param alias: ``personal`` or a shared-space slug
    :param key: object key
    :returns: the attachment, or None
    """
    space = await resolve_space(principal, alias)
    return (
        await Attachment.objects()
        .where(
            Attachment.space_id == space.id,
            Attachment.object_key == key,
            Attachment.status == AttachmentStatus.READY.value,
        )
        .first()
    )
