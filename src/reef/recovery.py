"""Recovery copies of stored files, kept where the app cannot delete them.

The nightly backup job copies each ready file from the files bucket into the
backups bucket. The app holds no credential for that bucket, so a bug in its
delete code or a misused app token cannot remove a copy. A copy whose file is
gone stays for :data:`GRACE_DAYS` and is then deleted by the same job.
"""

import asyncio
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from botocore.exceptions import ClientError

#: Copies live here in the backups bucket. The prefix has a 30-day lock.
COPIES = "files/"

#: One empty marker per copy whose file is gone. Its age is the time since the
#: job first saw the file missing. The prefix has no lock.
MARKERS = "pending-delete/"

#: How long a copy outlives its file. Long enough to notice a wrong delete and
#: restore the row from a dump; with the nightly run, well inside the 45 days
#: the privacy page promises.
GRACE_DAYS = 30

_KEY = re.compile(r"attachments/[0-9a-f]{32}-([0-9a-f]{16})")


def copy_key(key: str) -> str:
    """Name the recovery copy of a stored file.

    :param key: the file's key in the files bucket
    :returns: the copy's key in the backups bucket
    """
    return COPIES + key


def _marker(key: str) -> str:
    """Name the marker of a copy whose file is gone.

    :param key: the file's key in the files bucket
    :returns: the marker's key in the backups bucket
    """
    return MARKERS + key


def _missing(error: ClientError) -> bool:
    """Say whether a storage error means the object does not exist.

    :param error: the error a storage call raised
    :returns: whether the object is absent
    """
    return error.response["Error"]["Code"] in ("404", "NoSuchKey")


def listed(client: Any, bucket: str, prefix: str) -> Iterator[dict]:
    """List every object under a prefix.

    :param client: S3 client
    :param bucket: bucket name
    :param prefix: key prefix
    :returns: the listing entries, each with ``Key`` and ``LastModified``
    """
    token: dict = {}
    while True:
        page = client.list_objects_v2(Bucket=bucket, Prefix=prefix, **token)
        yield from page.get("Contents", [])
        if not page.get("IsTruncated"):
            return
        token = {"ContinuationToken": page["NextContinuationToken"]}


def _checked(data: bytes, row: Mapping) -> bytes:
    """Hold bytes to the size and hash the database recorded for a file.

    :param data: the bytes read
    :param row: the file's ``object_key`` and ``byte_size``
    :raises ValueError: when the key is not a file key or the bytes differ
    :returns: the same bytes
    """
    match = _KEY.fullmatch(row["object_key"])
    if not match:
        raise ValueError("unrecognized attachment key")
    if len(data) != row["byte_size"] or sha256(data).hexdigest()[:16] != match[1]:
        raise ValueError("file data does not match metadata")
    return data


def sync(
    rows: Iterable[Mapping],
    files: Any,
    files_bucket: str,
    backups: Any,
    backups_bucket: str,
    now: datetime,
) -> Counter:
    """Bring the recovery copies in line with the ready files.

    Copies each ready file that has no copy yet. A copy without a ready file
    gets a marker on the first run that sees it, and is deleted once the
    marker is :data:`GRACE_DAYS` old. A marked copy whose file is back loses
    its marker. One failing file does not stop the others.

    :param rows: every ready file's ``id``, ``object_key``, ``byte_size`` and
        ``mime``
    :param files: S3 client that can read the files bucket
    :param files_bucket: the files bucket
    :param backups: S3 client that can write the backups bucket
    :param backups_bucket: the backups bucket
    :param now: the current time, timezone-aware
    :returns: counts of ``copied``, ``marked``, ``unmarked``, ``deleted`` and
        ``failed``
    """
    counts: Counter = Counter()
    ready = {row["object_key"]: row for row in rows}
    copies = {
        entry["Key"][len(COPIES) :] for entry in listed(backups, backups_bucket, COPIES)
    }
    marked = {
        entry["Key"][len(MARKERS) :]: entry["LastModified"]
        for entry in listed(backups, backups_bucket, MARKERS)
    }
    for key, row in ready.items():
        if key in copies:
            continue
        try:
            data = _checked(
                files.get_object(Bucket=files_bucket, Key=key)["Body"].read(), row
            )
            backups.put_object(
                Bucket=backups_bucket,
                Key=copy_key(key),
                Body=data,
                ContentType=row["mime"],
                IfNoneMatch="*",
            )
            stored = backups.head_object(Bucket=backups_bucket, Key=copy_key(key))
            if stored["ContentLength"] != len(data):
                raise ValueError("copy size differs")
            counts["copied"] += 1
        except Exception as error:  # noqa: BLE001 - keep copying the others
            counts["failed"] += 1
            print(f"copy failed for file {row['id']} ({type(error).__name__})")
    for key in marked:
        if key in ready or key not in copies:
            backups.delete_object(Bucket=backups_bucket, Key=_marker(key))
            counts["unmarked"] += 1
    for key in copies - ready.keys():
        if key not in marked:
            backups.put_object(Bucket=backups_bucket, Key=_marker(key), Body=b"")
            counts["marked"] += 1
        elif now - marked[key] >= timedelta(days=GRACE_DAYS):
            try:
                backups.delete_object(Bucket=backups_bucket, Key=copy_key(key))
                backups.delete_object(Bucket=backups_bucket, Key=_marker(key))
                counts["deleted"] += 1
            except Exception as error:  # noqa: BLE001 - a lock refuses; retry later
                counts["failed"] += 1
                print(f"delete of an expired copy failed ({type(error).__name__})")
    return counts


def repair(
    files: Any, files_bucket: str, backups: Any, backups_bucket: str, row: Mapping
) -> str:
    """Put a missing file back from its recovery copy. Never overwrite.

    :param files: S3 client that can write the files bucket
    :param files_bucket: the files bucket
    :param backups: S3 client that can read the backups bucket
    :param backups_bucket: the backups bucket
    :param row: the file's ``object_key``, ``byte_size`` and ``mime``
    :raises ValueError: when the copy does not match the row, or the readback
        differs
    :returns: ``present`` when the file is there, else ``copied``
    """
    key = row["object_key"]
    if not _KEY.fullmatch(key):
        raise ValueError("unrecognized attachment key")
    try:
        files.head_object(Bucket=files_bucket, Key=key)
        return "present"
    except ClientError as error:
        if not _missing(error):
            raise
    data = _checked(
        backups.get_object(Bucket=backups_bucket, Key=copy_key(key))["Body"].read(),
        row,
    )
    files.put_object(
        Bucket=files_bucket,
        Key=key,
        Body=data,
        ContentType=row["mime"],
        IfNoneMatch="*",
    )
    if files.get_object(Bucket=files_bucket, Key=key)["Body"].read() != data:
        raise ValueError("recovery readback failed")
    return "copied"


async def repair_live(
    connection: Any,
    files: Any,
    files_bucket: str,
    backups: Any,
    backups_bucket: str,
    identifier: Any,
) -> str:
    """Repair one file while its row is locked against permanent deletion.

    Reads the live row, never a dump's rows.

    :param connection: asyncpg connection with a role that sees every row
    :param files: S3 client that can write the files bucket
    :param files_bucket: the files bucket
    :param backups: S3 client that can read the backups bucket
    :param backups_bucket: the backups bucket
    :param identifier: the file's id
    :returns: ``absent`` when no ready row exists, else what :func:`repair`
        returns
    """
    async with connection.transaction():
        row = await connection.fetchrow(
            "SELECT object_key, byte_size, mime FROM attachments "
            "WHERE id=$1 AND status='ready' FOR UPDATE",
            identifier,
        )
        if row is None:
            return "absent"
        return await asyncio.to_thread(
            repair, files, files_bucket, backups, backups_bucket, row
        )
