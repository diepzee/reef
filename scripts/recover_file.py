"""Operator-only. Run against the live database and live files bucket."""

import argparse
import asyncio
import os
from collections import Counter
from uuid import UUID

import asyncpg

from reef.attachments import S3ObjectStore
from reef.recovery import repair_live


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--restore",
        type=UUID,
        help="ID of one live attachment missing its primary object",
    )
    mode.add_argument(
        "--backfill",
        action="store_true",
        help="protect current files missing a replica",
    )
    args = parser.parse_args()
    con = await asyncpg.connect(os.environ["REEF_MIGRATION_DATABASE_URL"])
    counts = Counter()
    try:
        if not await con.fetchval(
            "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname=current_user"
        ):
            raise SystemExit("Recovery requires a backup-capable role")
        store = S3ObjectStore()
        ids = (
            [args.restore]
            if args.restore
            else [
                r["id"]
                for r in await con.fetch(
                    "SELECT id FROM attachments WHERE status='ready'"
                )
            ]
        )
        for identifier in ids:
            try:
                result = await repair_live(
                    con,
                    store._client,
                    store._bucket,
                    identifier,
                    backfill=args.backfill,
                )
                counts[result] += 1
            except Exception as exc:  # noqa: BLE001 - report only type, keep scanning
                counts["failed"] += 1
                print(f"repair failed ({type(exc).__name__})")
    finally:
        await con.close()
    print(dict(counts))
    if counts["failed"] or (args.restore and counts["absent"]):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
