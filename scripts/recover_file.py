"""Operator-only. Run against the live database and the live buckets.

``--restore`` puts one missing file back from its recovery copy. It needs the
app's file settings (``REEF_S3_*``), a migration DSN, and read access to the
backups bucket through ``REEF_BACKUP_S3_BUCKET``, ``REEF_BACKUP_S3_ACCESS_KEY``
and ``REEF_BACKUP_S3_SECRET_KEY``.

``--purge-old-copies`` deletes the second copies that uploads left in the
files bucket before RUG-203. Run it once, after a nightly backup has reported
every file copied.
"""

import argparse
import asyncio
import os
from uuid import UUID

import asyncpg
import boto3

from reef.attachments import OLD_COPIES, S3ObjectStore
from reef.recovery import listed, repair_live


def backups() -> tuple:
    """Open the backups bucket with the operator's read credential.

    :returns: the S3 client and the bucket name
    """
    client = boto3.client(
        "s3",
        endpoint_url=os.environ["REEF_S3_ENDPOINT"],
        aws_access_key_id=os.environ["REEF_BACKUP_S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["REEF_BACKUP_S3_SECRET_KEY"],
        region_name="auto",
    )
    return client, os.environ["REEF_BACKUP_S3_BUCKET"]


async def restore(identifier: UUID) -> str:
    """Put one live file back from its recovery copy.

    :param identifier: the file's id
    :raises SystemExit: when the database role cannot see every row
    :returns: ``present``, ``copied`` or ``absent``
    """
    connection = await asyncpg.connect(os.environ["REEF_MIGRATION_DATABASE_URL"])
    try:
        if not await connection.fetchval(
            "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname=current_user"
        ):
            raise SystemExit("Recovery requires a backup-capable role")
        store = S3ObjectStore()
        return await repair_live(
            connection, store._client, store._bucket, *backups(), identifier
        )
    finally:
        await connection.close()


def purge_old_copies(client, bucket: str) -> int:
    """Delete every old same-bucket copy from the files bucket.

    :param client: S3 client that can delete in the files bucket
    :param bucket: the files bucket
    :returns: how many objects were deleted
    """
    deleted = 0
    for entry in list(listed(client, bucket, OLD_COPIES)):
        client.delete_object(Bucket=bucket, Key=entry["Key"])
        deleted += 1
    return deleted


def main() -> None:
    """Run the one mode asked for and exit non-zero when it did not succeed."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--restore",
        type=UUID,
        help="ID of one live file missing its object",
    )
    mode.add_argument(
        "--purge-old-copies",
        action="store_true",
        help="delete the old second copies from the files bucket",
    )
    args = parser.parse_args()
    if args.purge_old_copies:
        store = S3ObjectStore()
        print(f"deleted {purge_old_copies(store._client, store._bucket)} old copies")
        return
    try:
        result = asyncio.run(restore(args.restore))
    except Exception as error:  # noqa: BLE001 - name the file, never the DSN
        raise SystemExit(
            f"restore failed for file {args.restore} ({type(error).__name__})"
        ) from None
    print(f"file {args.restore}: {result}")
    if result == "absent":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
