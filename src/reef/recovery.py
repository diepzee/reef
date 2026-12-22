"""Repair one missing attachment object while its live database row is locked."""

import asyncio
import re
from hashlib import sha256

from botocore.exceptions import ClientError


def replica(key: str) -> str:
    """Keep replicas outside the primary prefix and outside locked backups."""
    return "recovery/" + key


def repair(client, bucket, row, *, backfill=False):
    """Copy in exactly one direction. Never overwrite or trust a stale key."""
    key = row["object_key"]
    match = re.fullmatch(r"attachments/[0-9a-f]{32}-([0-9a-f]{16})", key)
    if not match:
        raise ValueError("unrecognized attachment key")
    source, target = (key, replica(key)) if backfill else (replica(key), key)
    try:
        client.head_object(Bucket=bucket, Key=target)
        return "present"
    except ClientError as error:
        if error.response["Error"]["Code"] not in ("404", "NoSuchKey"):
            raise
    data = client.get_object(Bucket=bucket, Key=source)["Body"].read()
    if len(data) != row["byte_size"] or sha256(data).hexdigest()[:16] != match[1]:
        raise ValueError("recovery data does not match metadata")
    client.put_object(
        Bucket=bucket, Key=target, Body=data, ContentType=row["mime"], IfNoneMatch="*"
    )
    if client.get_object(Bucket=bucket, Key=target)["Body"].read() != data:
        raise ValueError("recovery readback failed")
    return "copied"


async def repair_live(connection, client, bucket, identifier, *, backfill=False):
    """Serialize repair with permanent deletion. Never copy from a dump's rows."""
    async with connection.transaction():
        row = await connection.fetchrow(
            "SELECT object_key, byte_size, mime FROM attachments "
            "WHERE id=$1 AND status='ready' FOR UPDATE",
            identifier,
        )
        if row is None:
            return "absent"
        return await asyncio.to_thread(repair, client, bucket, row, backfill=backfill)
