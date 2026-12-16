"""Personal file batches, with one first-drop reading and indexing allowance.

File contents are never interpreted here or copied into engrams or persona.
The immutable manifest bounds a drop before any bytes arrive.
"""

import json
from datetime import timedelta
from pathlib import PurePath
from uuid import UUID, uuid4

from reef.access import AccessDenied, Principal, arm
from reef.attachments import MIME_RE, ObjectStore, add_attachment, erase_objects
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.limits import FILENAME_CHARS, MIME_CHARS
from reef.models import Attachment, JumpstartBatch, Person, utc_now

BONUS_PAGES = 10_000
STALE_UPLOAD = timedelta(hours=1)


def size_limit() -> str:
    """Describe the configured decimal-byte upload ceiling.

    :returns: a human-readable maximum size
    """
    return f"{get_settings().files.max_bytes / 1_000_000:g} MB"


async def retryable(row: Attachment | None) -> bool:
    """Check pending expiry using the database clock used at admission.

    :param row: the current upload, if any
    :returns: true when missing, failed, or pending for at least one hour
    """
    if row is None or row.status == "failed":
        return True
    if row.status != "pending":
        return False
    rows = await Attachment.raw(
        "SELECT {}::timestamp <= LOCALTIMESTAMP - make_interval(secs => {}) AS stale",
        row.created_at,
        STALE_UPLOAD.total_seconds(),
    )
    return rows[0]["stale"]


class JumpstartRefused(ValueError):
    """A drop or file does not meet the declared admission rules."""


def require_enabled() -> None:
    """Hide Jumpstart operations when disabled.

    :raises AccessDenied: when the feature is off
    """
    if not get_settings().jumpstart.enabled:
        raise AccessDenied


async def create(principal: Principal, files: list[dict]) -> dict:
    """Create a fixed manifest inside the caller's transaction.

    :param principal: the authenticated person
    :param files: names, types and byte sizes, without document text
    :returns: the new batch and its file states
    :raises JumpstartRefused: for an invalid or oversized manifest
    """
    require_enabled()
    settings = get_settings()
    maximum = settings.jumpstart.max_files
    if not isinstance(files, list) or not 1 <= len(files) <= maximum:
        raise JumpstartRefused(f"Choose between 1 and {maximum} files per drop.")
    manifest = []
    for file in files:
        if not isinstance(file, dict):
            raise JumpstartRefused("Each file needs a name, type and byte size.")
        name, mime, size = file.get("name"), file.get("mime"), file.get("size")
        if not isinstance(name, str) or not name.strip() or len(name) > FILENAME_CHARS:
            raise JumpstartRefused("A file name is missing or too long.")
        if (
            not isinstance(mime, str)
            or len(mime) > MIME_CHARS
            or not MIME_RE.fullmatch(mime)
        ):
            raise JumpstartRefused("A file type is invalid.")
        if type(size) is not int or size < 0:
            raise JumpstartRefused("A file byte size is invalid.")
        manifest.append({"name": name.strip(), "mime": mime, "size": size})
    await arm(principal)
    identifier = uuid4()
    batch = JumpstartBatch(
        id=identifier,
        person_id=principal.person_id,
        label=f"Jumpstart {utc_now():%Y-%m-%d} {identifier.hex[:8]}",
        manifest=json.dumps(manifest),
        # The database clock, not the column default, which is this machine's
        # local time. The Connect status compares it with call log times,
        # which the database also sets.
        created_at=(await JumpstartBatch.raw("SELECT LOCALTIMESTAMP AS now"))[0]["now"],
    )
    await batch.save()
    return await describe(batch)


async def locked(principal: Principal, batch_id: UUID) -> JumpstartBatch:
    """Lock a person's active batch against removal and upload completion.

    NO KEY UPDATE serializes batch changes while allowing an in-flight
    embedding to reserve its slot through the batch foreign key before
    making a service call.

    :param principal: the authenticated person
    :param batch_id: the drop to lock
    :returns: its private row
    :raises AccessDenied: for missing, removed or other people's batches
    """
    require_enabled()
    await arm(principal)
    batch = (
        await JumpstartBatch.objects()
        .where(JumpstartBatch.id == batch_id)
        .lock_rows("NO KEY UPDATE")
        .first()
    )
    if batch is None or batch.removed_at is not None:
        raise AccessDenied
    return batch


async def prepare(principal: Principal, batch_id: UUID, item: int) -> dict:
    """Validate an immutable manifest slot before storing a pending file.

    :param principal: the authenticated person
    :param batch_id: the drop
    :param item: zero-based slot
    :returns: the slot's declared metadata
    :raises JumpstartRefused: for reused, oversized or unknown slots
    """
    batch = await locked(principal, batch_id)
    files = json.loads(batch.manifest)
    if not 0 <= item < len(files):
        raise JumpstartRefused("That file is not in this drop.")
    if files[item]["size"] > get_settings().files.max_bytes:
        raise JumpstartRefused(f"File refused: larger than {size_limit()}.")
    row = (
        await Attachment.objects()
        .where(
            Attachment.jumpstart_batch == batch_id, Attachment.jumpstart_item == item
        )
        .first()
    )
    if not await retryable(row):
        raise JumpstartRefused("That file has already been uploaded.")
    return files[item]


async def retire_upload(batch_id: UUID, item: int) -> list[str]:
    """Retire the failed or expired row while the caller holds its batch lock.

    :param batch_id: the already validated batch
    :param item: its already validated slot
    :returns: old object keys to erase after commit
    """
    rows = await Attachment.raw(
        "DELETE FROM attachments WHERE jumpstart_batch = {} AND jumpstart_item = {} RETURNING object_key",
        batch_id,
        item,
    )
    return [row["object_key"] for row in rows]


async def upload(
    principal: Principal, batch_id: UUID, item: int, data: bytes, store: ObjectStore
) -> Attachment:
    """Store a declared file through the normal product storage path.

    :param principal: the authenticated person
    :param batch_id: the drop
    :param item: zero-based manifest slot
    :param data: bounded raw bytes
    :param store: the normal object store, or a local test adapter
    :returns: a ready attachment
    :raises JumpstartRefused: for incorrect byte size or manifest slot
    """
    async with transaction_scope():
        file = await prepare(principal, batch_id, item)
    if len(data) != file["size"] or len(data) > get_settings().files.max_bytes:
        raise JumpstartRefused(
            f"File size differs from the drop manifest or exceeds {size_limit()}."
        )
    return await add_attachment(
        principal,
        "personal",
        data,
        file["mime"],
        filename=file["name"],
        description=f"Jumpstart source file: {file['name']}",
        store=store,
        jumpstart_batch=batch_id,
        jumpstart_item=item,
    )


async def claim(principal: Principal, attachment_id: UUID) -> None:
    """Claim the first successful drop once, without resetting on removal.

    :param principal: the authenticated person
    :param attachment_id: the authenticated person's ready file
    """
    await Person.raw(
        "SELECT reef_claim_jumpstart({})",
        attachment_id,
    )


async def describe(batch: JumpstartBatch) -> dict:
    """Combine declared files with their current product reading states.

    :param batch: a row already scoped to its owner
    :returns: JSON-safe progress without file contents
    """
    rows = await Attachment.objects().where(Attachment.jumpstart_batch == batch.id)
    by_item = {row.jumpstart_item: row for row in rows}
    spent = {
        row["item"]
        for row in await JumpstartBatch.raw(
            "SELECT item FROM jumpstart_embedding_slots WHERE batch_id = {}", batch.id
        )
    }
    files = []
    for item, file in enumerate(json.loads(batch.manifest)):
        row = by_item.get(item)
        can_retry = await retryable(row)
        state, reason = "waiting", "Waiting for upload"
        if file["size"] > get_settings().files.max_bytes:
            state, reason = "refused", f"Larger than {size_limit()}"
        elif row is None and item in batch.uploaded_items:
            state, reason = (
                "removed",
                "File removed; choose it again to upload a full copy",
            )
        elif row is not None:
            if row.status == "failed":
                state, reason = "failed", "Upload failed"
            elif row.status == "pending":
                state, reason = (
                    ("failed", "Upload expired; choose the file again")
                    if can_retry
                    else ("waiting", "Uploading")
                )
            else:
                state = row.text_status or "waiting"
                reason = {
                    "waiting": "Waiting for reading"
                    if get_settings().reading.enabled
                    else "File reading is disabled",
                    "read": "Read",
                    "partly_read": f"Read in part (over {get_settings().reading.pages_per_file} pages)",
                    "not_read": f"Not readable ({PurePath(file['name']).suffix.lstrip('.').upper() or file['mime']})",
                    "unreadable": f"Could not read ({row.text_error or 'reader failure'})",
                }.get(state, state)
        files.append(
            {
                **file,
                "item": item,
                "state": state,
                "reason": reason,
                "retryable": state != "refused" and can_retry,
                "initial_embedding_spent": item in spent,
                "ref": f"personal/file/{row.object_key}"
                if row and row.status == "ready"
                else None,
            }
        )
    return {"id": str(batch.id), "label": batch.label, "files": files}


async def listing(principal: Principal) -> dict:
    """List this person's active drops in the caller's transaction.

    :param principal: the authenticated person
    :returns: bounded admission settings and private file lists
    """
    if not get_settings().jumpstart.enabled:
        return {"enabled": False, "batches": []}
    await arm(principal)
    batches = (
        await JumpstartBatch.objects()
        .where(JumpstartBatch.removed_at.is_null())
        .order_by(JumpstartBatch.created_at)
    )
    return {
        "enabled": True,
        "max_files": get_settings().jumpstart.max_files,
        "max_bytes": get_settings().files.max_bytes,
        "reading_enabled": get_settings().reading.enabled,
        "pages_per_file": get_settings().reading.pages_per_file,
        "batches": [await describe(batch) for batch in batches],
    }


async def remove(principal: Principal, batch_id: UUID, store: ObjectStore) -> None:
    """Tombstone a drop, delete its files, then erase their objects.

    A concurrent upload checks the tombstone after its object write and
    removes that object itself. It cannot restore a ready row or queue work.

    :param principal: the authenticated person
    :param batch_id: the confirmed drop
    :param store: the object store
    """
    async with transaction_scope():
        batch = await locked(principal, batch_id)
        rows = await Attachment.objects().where(Attachment.jumpstart_batch == batch_id)
        keys = [row.object_key for row in rows]
        await Attachment.delete().where(Attachment.jumpstart_batch == batch_id)
        batch.removed_at = utc_now()
        batch.manifest = "[]"
        await batch.save()
    await erase_objects(keys, store)


async def bonus_left(
    principal: Principal, attachment_id: UUID, *, lock: bool = False
) -> int:
    """Return a first-drop file's unused page bonus without locking during parsing.

    :param principal: the reader's person
    :param attachment_id: the file being read
    :param lock: lock only while committing the read result and its charge
    :returns: pages available beyond the daily allowance
    """
    if not get_settings().jumpstart.enabled:
        return 0
    rows = await JumpstartBatch.raw(
        "SELECT b.bonus_pages FROM jumpstart_batches b JOIN attachments a ON a.jumpstart_batch = b.id "
        "JOIN persons p ON p.jumpstart_first_batch = b.id WHERE a.id = {} AND p.id = {} "
        "AND b.removed_at IS NULL" + (" FOR NO KEY UPDATE OF b" if lock else ""),
        attachment_id,
        principal.person_id,
    )
    return max(0, BONUS_PAGES - rows[0]["bonus_pages"]) if rows else 0


async def charge_pages(principal: Principal, attachment_id: UUID, pages: int) -> int:
    """Charge bonus pages first; whole-reader overshoot remains daily spend.

    :param principal: the reader's person
    :param attachment_id: the read file
    :param pages: actual pages read
    :returns: pages still to charge to the ordinary daily counter
    """
    bonus = min(pages, await bonus_left(principal, attachment_id, lock=True))
    if bonus:
        await JumpstartBatch.raw(
            "UPDATE jumpstart_batches SET bonus_pages = bonus_pages + {} WHERE id = "
            "(SELECT jumpstart_batch FROM attachments WHERE id = {})",
            bonus,
            attachment_id,
        )
    return pages - bonus


async def keep_read_result(principal: Principal, attachment_id: UUID) -> bool:
    """Lock a drop only after parsing; discard results if removal already won.

    Batch-before-file ordering matches removal, avoiding an inverted lock
    order between a page foreign key and its allowance counter.

    :param principal: the reader's person
    :param attachment_id: the file whose parsed pages are ready
    :returns: whether the result still has a destination
    """
    if not get_settings().jumpstart.enabled:
        return True
    rows = await Attachment.raw(
        "SELECT jumpstart_batch FROM attachments WHERE id = {}", attachment_id
    )
    if not rows:
        return False
    if rows[0]["jumpstart_batch"] is None:
        return True
    batch = await JumpstartBatch.raw(
        "SELECT id FROM jumpstart_batches WHERE id = {} AND removed_at IS NULL FOR NO KEY UPDATE",
        rows[0]["jumpstart_batch"],
    )
    if not batch:
        return False
    return bool(
        await Attachment.raw(
            "SELECT id FROM attachments WHERE id = {} FOR KEY SHARE", attachment_id
        )
    )


async def first_embedding(principal: Principal, attachment_id: UUID) -> bool:
    """Commit one free-pass reservation before any call to the embedding service.

    The ledger insert is atomic and uses its own short transaction. Its
    reservation survives cancellation or rollback of the worker transaction;
    no file or batch lock is held by this reservation during the service call.

    :param principal: the indexing person
    :param attachment_id: the file
    :returns: whether this attempt won the separate first-drop allowance
    """
    if not get_settings().jumpstart.enabled:
        return False
    ready = await Attachment.raw(
        "SELECT id FROM attachments WHERE id = {} AND status = 'ready' "
        "AND jumpstart_batch IS NOT NULL AND NOT jumpstart_embedding_spent "
        "AND text_status IN ('read', 'partly_read', 'not_read', 'unreadable')",
        attachment_id,
    )
    if not ready:
        return False
    # Piccolo otherwise nests inside the job transaction. Isolate only this
    # reservation; transaction_scope also gives it its own commit callbacks.
    token = DB.current_transaction.set(None)
    try:
        async with transaction_scope():
            await arm(principal)
            rows = await Attachment.raw(
                "INSERT INTO jumpstart_embedding_slots (id, batch_id, item) "
                "SELECT gen_random_uuid(), a.jumpstart_batch, a.jumpstart_item "
                "FROM attachments a JOIN persons p ON p.jumpstart_first_batch = a.jumpstart_batch "
                "JOIN jumpstart_batches b ON b.id = a.jumpstart_batch "
                "WHERE a.id = {} AND p.id = {} AND a.status = 'ready' AND b.removed_at IS NULL "
                "ON CONFLICT (batch_id, item) DO NOTHING RETURNING id",
                attachment_id,
                principal.person_id,
            )
        return bool(rows)
    finally:
        DB.current_transaction.reset(token)
