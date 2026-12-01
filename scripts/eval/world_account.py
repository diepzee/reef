"""Load the frozen eval world into the sole flagged, isolated test account.

Reads an export on stdin. The operator must approve production writes before
using ``load --replace --expect-engrams N --expect-files N``. Identity stays
inside the process. Output contains counts and settings, never account or
content fields. This script does not change deployment variables.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from typing import Any

import asyncpg
import world as world_tool
import world_load

from reef import embedding
from reef.access import Principal, arm
from reef.attachments import ObjectStore
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.models import Attachment, Engram, Job, SearchLog, TestAccount
from reef.testaccount.lifecycle import (
    _LOCK_CLASS,
    _erase,
    _start,
    _wipe,
    configured_store,
    readiness,
)

FROZEN_DIGEST = "f317efcf5eae69ee5c307489e0375371cee507a6c32fda5d554183f1ca8bf30e"


class Refused(Exception):
    """The requested operation does not meet the loader's preconditions."""


async def select_account(connection: asyncpg.Connection) -> Principal:
    """Select exactly one flagged account, without fetching its address.

    :param connection: an operator connection, used only for reads
    :returns: the sole test principal
    :raises Refused: when selecting the target would be ambiguous
    """
    rows = await connection.fetch("SELECT person_id FROM test_accounts LIMIT 2")
    if len(rows) != 1:
        raise Refused("expected exactly one test account")
    return Principal(person_id=rows[0]["person_id"], email="")


async def inspect_account(
    connection: asyncpg.Connection, principal: Principal, keys: list[str]
) -> dict[str, int]:
    """Count isolation, active work and file-key conflicts past row security.

    :param connection: an operator connection, used only for reads
    :param principal: the selected test account
    :param keys: object keys the frozen export would write
    :returns: numeric preconditions only
    """
    row = await connection.fetchrow(
        """
        SELECT
          (SELECT count(*) FROM memberships m JOIN spaces s ON s.id=m.space_id
           WHERE m.person_id=$1 AND s.owner_person_id<>$1) AS foreign_spaces,
          (SELECT count(*) FROM memberships m JOIN spaces s ON s.id=m.space_id
           WHERE m.person_id<>$1 AND (s.owner_person_id=$1 OR s.id IN
             (SELECT space_id FROM memberships WHERE person_id=$1))) AS other_members,
          (SELECT count(*) FROM attachments a WHERE a.object_key=ANY($2::text[])
           AND a.space_id NOT IN (SELECT id FROM spaces WHERE owner_person_id=$1))
             AS foreign_file_keys,
          (SELECT count(*) FROM jobs WHERE person_id=$1 AND status='running')
             AS running_jobs
        """,
        principal.person_id,
        keys,
    )
    return dict(row)


def file_items(export: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Give each exported file its deterministic object key.

    :param export: a checked world export
    :returns: keys and file metadata
    """
    return [
        (world_tool.file_key(export["digest"], item["filename"]), item)
        for space in export["spaces"]
        for item in space["files"]
    ]


async def counts(principal: Principal) -> dict[str, int]:
    """Count readable data for the selected test account.

    :param principal: the selected account
    :returns: engram and file counts
    """
    async with transaction_scope():
        await arm(principal)
        return {
            "engrams": await Engram.count(),
            "files": await Attachment.count(),
        }


async def load(
    principal: Principal,
    export: dict[str, Any],
    store: ObjectStore,
    *,
    replace: bool,
    expected: dict[str, int],
) -> dict[str, int]:
    """Replace approved test contents atomically and retain old bytes on failure.

    The caller checks global isolation and object-key conflicts first. The
    database repeats its flag and isolation checks inside the reset lock.
    New bytes left by a rolled-back load are harmless orphans; old bytes are
    erased only after commit. Existing spaces and memberships are retained.

    :param principal: the selected account
    :param export: a validated export
    :param store: the configured object store
    :param replace: whether replacing nonempty test data was approved
    :param expected: the exact counts the operator reviewed
    :returns: counts written
    :raises Refused: for an invalid export, changed counts or active jobs
    """
    if world_load.export_problems(export):
        raise Refused("invalid world export")
    items = file_items(export)
    async with transaction_scope():
        await TestAccount.raw(
            "SELECT pg_advisory_xact_lock({}, hashtext({}))",
            _LOCK_CLASS,
            str(principal.person_id),
        )
        await arm(principal)
        # This database function checks both the flag and every membership.
        # Any later refusal rolls back its job and spend changes as well.
        await _start(principal)
        before = await counts(principal)
        if before != expected:
            raise Refused("test data counts changed")
        if any(before.values()) and not replace:
            raise Refused("replacement was not requested")
        if await Job.count().where(Job.status == "running"):
            raise Refused("test account has running jobs")
        old_keys = await _wipe(principal)
        for space in export["spaces"]:
            if space["alias"] != "personal":
                await world_load.ensure_shared_space(principal, space["alias"])
        loaded = await world_load.load_export(principal, export)
        for key, item in items:
            data = item["text"].encode("utf-8")
            kind = world_load.likely_kind(data, item["filename"])
            await store.put(key, data, world_load.MIMES[kind])
            if await store.get(key) != data:
                raise Refused("stored file verification failed")
            attachment = (
                await Attachment.objects().where(Attachment.object_key == key).first()
            )
            await embedding.request_file(principal, attachment.id)
        await TestAccount.raw("SELECT reef_test_account_hurry()")
        after = await counts(principal)
        if after != asdict(loaded):
            raise Refused("loaded counts differ")
    new_keys = {key for key, _ in items}
    await _erase([key for key in old_keys if key not in new_keys], store)
    return after


async def status(principal: Principal) -> dict[str, Any]:
    """Report readiness and numeric settings without content or identities.

    :param principal: the selected account
    :returns: counts, readiness and measurement settings
    """
    settings = get_settings()
    async with transaction_scope():
        await arm(principal)
        failed = await Job.count().where(Job.status == "failed")
        searches = await SearchLog.count()
    return {
        **await counts(principal),
        **asdict(await readiness(principal)),
        "failed_jobs": failed,
        "search_log_rows": searches,
        "embedding_enabled": bool(settings.embedding.url),
        "file_text_enabled": settings.reading.enabled,
        "priming": settings.search.priming,
        "spreading": settings.search.spreading,
        "embedding_daily_cap": settings.embedding.daily_cap,
        "rerank_min_engrams": settings.rerank.min_engrams,
    }


async def run(argv: list[str], export: dict[str, Any]) -> dict[str, Any]:
    """Check a frozen input, select the account and perform one operation.

    :param argv: status or load, with explicit replacement and expected counts
    :param export: the frozen public world export
    :returns: numeric results only
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("operation", choices=["status", "load"])
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--expect-engrams", type=int, default=0)
    parser.add_argument("--expect-files", type=int, default=0)
    args = parser.parse_args(argv)
    if world_load.export_problems(export) or export["digest"] != FROZEN_DIGEST:
        raise Refused("expected the frozen eval world")
    connection = await asyncpg.connect(get_settings().migration_dsn)
    try:
        async with connection.transaction(readonly=True):
            principal = await select_account(connection)
            inspection = await inspect_account(
                connection, principal, [key for key, _ in file_items(export)]
            )
    finally:
        await connection.close()
    if any(inspection[name] for name in inspection if name != "running_jobs"):
        raise Refused("test account is not isolated")
    await DB.start_connection_pool()
    try:
        if args.operation == "load":
            settings = get_settings()
            store = configured_store()
            if (
                not settings.embedding.url
                or not settings.reading.enabled
                or store is None
            ):
                raise Refused("embedding, reading and storage must be enabled")
            if inspection["running_jobs"]:
                raise Refused("test account has running jobs")
            await load(
                principal,
                export,
                store,
                replace=args.replace,
                expected={"engrams": args.expect_engrams, "files": args.expect_files},
            )
        return await status(principal)
    finally:
        await DB.close_connection_pool()


def main() -> None:
    """Print numeric results, or an exception type without sensitive details."""
    try:
        result = asyncio.run(run(sys.argv[1:], json.load(sys.stdin)))
        print(json.dumps(result))
    # The operator boundary must never echo exception messages with content.
    except Exception as error:  # noqa: BLE001
        print(json.dumps({"error_type": type(error).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
