"""Block or unblock every share of one artifact with an operator connection."""

import argparse
import asyncio
import os
from uuid import UUID

import asyncpg


async def set_block(
    connection: asyncpg.Connection, artifact: UUID, blocked: bool
) -> bool:
    """Set the artifact's block, including shares made in the future.

    :param connection: an operator connection with row-security bypass
    :param artifact: the artifact id
    :param blocked: whether to block sharing
    :raises PermissionError: when the connection has app rights
    :returns: whether the artifact exists
    """
    if not await connection.fetchval(
        "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname=current_user"
    ):
        raise PermissionError("Blocking shares requires an operator role")
    return bool(
        await connection.fetchval(
            "UPDATE artifacts SET shares_blocked_at = CASE WHEN $2 THEN COALESCE(shares_blocked_at, clock_timestamp() AT TIME ZONE 'UTC') ELSE NULL END WHERE id=$1 RETURNING id",
            artifact,
            blocked,
        )
    )


async def run(artifact: UUID, blocked: bool) -> bool:
    """Connect with the migration credential and change one artifact's block.

    :param artifact: the artifact id
    :param blocked: whether to block sharing
    :returns: whether the artifact exists
    """
    connection = await asyncpg.connect(os.environ["REEF_MIGRATION_DATABASE_URL"])
    try:
        return await set_block(connection, artifact, blocked)
    finally:
        await connection.close()


def main() -> None:
    """Run the requested action without printing connection or credential data."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=UUID)
    parser.add_argument("action", choices=("block", "unblock"))
    args = parser.parse_args()
    try:
        found = asyncio.run(run(args.artifact, args.action == "block"))
    except Exception as error:  # noqa: BLE001 - never print a DSN or database detail
        raise SystemExit(f"Sharing block failed ({type(error).__name__})") from None
    if not found:
        raise SystemExit("Artifact not found")
    print(f"Artifact {args.artifact}: sharing {args.action}ed")


if __name__ == "__main__":
    main()
