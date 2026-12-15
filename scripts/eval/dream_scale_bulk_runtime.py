"""Bounded real-assistant generation in an account that contains fiction only."""

import argparse
import asyncio
import fcntl
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import asyncpg
import dream_scale as scale
import dream_scale_assistant_runtime as assistant
import dream_scale_bulk as bulk
import dream_scale_representative as representative
import dream_scale_representative_runtime as actor
import dream_scale_runtime as base

from reef import embedding, engrams, server
from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.models import Attachment, Engram, EngramAccess, Revision


def count(snapshot: dict) -> int:
    """Count authored engrams, excluding the automatic persona.

    :param snapshot: ref-keyed product state
    :returns: number counted towards the generation ceiling
    """
    return sum(not ref.endswith("/meta/persona.md") for ref in snapshot)


def creation_bound(name: str, arguments: dict, refs: set[str]) -> int:
    """Conservatively bound new engrams before a serialized tool call.

    :param name: product method name
    :param arguments: unchanged tool arguments
    :param refs: existing alias/path refs
    :returns: maximum possible new authored engrams
    """
    space = arguments.get("space", "personal")
    if name == "write":
        paths = {
            engrams.normalize_path(e["path"]) for e in arguments.get("engrams", [])
        }
        return sum(f"{space}/{p}" not in refs for p in paths)
    if name == "remember":
        return int(f"{space}/inbox.md" not in refs)
    if name in {"log", "share"}:
        return 1  # A log may rotate; a share may copy an engram.
    # Ordinary undo only revises an existing engram. This account has no dreams.
    return 0


async def versions(principal: Principal) -> dict:
    """Read small version metadata, never every body after every tool.

    :param principal: fictional owner
    :returns: ref-keyed ids and versions
    """
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        rows = await Engram.select(
            Engram.id, Engram.space_id, Engram.path, Engram.version
        )
    return {
        f"{aliases[r['space_id']]}/{r['path']}": (r["id"], r["version"]) for r in rows
    }


def serve(
    args: argparse.Namespace, *, database: str = bulk.BULK_DB, limit: int = bulk.LIMIT
) -> None:
    """Expose real tools with serialized writes and a hard count ceiling.

    :param args: fiction output, date and actor session
    :param database: dedicated fiction database selected by the isolated launcher
    :param limit: frozen maximum live authored count
    """
    if urlsplit(get_settings().dsn).path != "/" + database:
        raise scale.PilotError("The writer only runs in the fiction database")
    identity = scale.read(args.output / "identity.json")
    principal = Principal(person_id=UUID(identity["id"]), email=identity["email"])
    original_run = server._run
    prior: dict = {}
    call_number = 0

    async def guarded(method: Any, reason: str, *pos: Any, **kw: Any) -> Any:
        """Serialize complete product calls, including their embedding work.

        :param method: unchanged product method
        :param reason: assistant reason
        :param pos: positional arguments
        :param kw: named product arguments
        :returns: unchanged result or explicit experiment-cap refusal
        """
        nonlocal prior
        with (args.output / "tools.lock").open("a") as lock:
            # Different server processes hold this lock, not tasks of this loop.
            await asyncio.to_thread(fcntl.flock, lock, fcntl.LOCK_EX)
            try:
                prior = await versions(principal)
                if getattr(args, "deadline", None) and time.time() >= args.deadline:
                    return server._error("The experiment time budget is exhausted.")
                if (
                    count(prior) + creation_bound(method.__name__, kw, set(prior))
                    > limit
                ):
                    return server._error(
                        "The experiment creation budget is exhausted; finish without creating more engrams."
                    )
                result = await original_run(method, reason, *pos, **kw)
                try:
                    await changed_ready(principal, args.output)
                except Exception as error:
                    scale.write(
                        args.output / "service-failure.json",
                        {
                            "session": args.session,
                            "class": type(error).__name__,
                            "code": "background_work_failed",
                        },
                    )
                    raise
                return result
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    async def changed_ready(who: Principal, output: Path) -> None:
        """Embed changed versions and retain one observation per actual revision.

        :param who: fictional owner
        :param output: fiction-only artifacts
        """
        nonlocal call_number
        current = await versions(who)
        if count(current) > limit:
            raise scale.PilotError("Count guard failed")
        if getattr(args, "session_subject", None) is not None:
            call_number += 1
            old_ids = {str(v[0]): {"ref": k, "version": v[1]} for k, v in prior.items()}
            new_ids = {
                str(v[0]): {"ref": k, "version": v[1]} for k, v in current.items()
            }
            # Save causal edges before background work can fail. Stable ids
            # retain provenance across moves, deletions and later restoration.
            scale.write(
                output / "mutations" / args.session / f"{call_number:04}.json",
                {
                    "session": args.session,
                    "subject": args.session_subject,
                    "changes": [
                        {
                            "id": key,
                            "before": old_ids.get(key),
                            "after": new_ids.get(key),
                        }
                        for key in sorted(old_ids.keys() | new_ids.keys())
                        if old_ids.get(key) != new_ids.get(key)
                    ],
                },
            )
        changed = [
            value[0] for ref, value in current.items() if prior.get(ref) != value
        ]
        if changed:
            async with transaction_scope():
                await arm(who)
                aliases = await alias_map(who)
                for e in await Engram.objects().where(Engram.id.is_in(changed)):
                    scale.write(
                        output / "observations" / str(e.id) / f"{e.version:06}.json",
                        {
                            "ref": f"{aliases[e.space_id]}/{e.path}",
                            "version": e.version,
                            "title": e.title,
                            "body": e.body,
                            "date": e.updated_at.isoformat(),
                            "channel": "assistant",
                            **(
                                {
                                    "session": args.session,
                                    "subject": args.session_subject,
                                }
                                if getattr(args, "session_subject", None) is not None
                                else {}
                            ),
                        },
                    )
        for identifier in changed:
            async with transaction_scope():
                await embedding.embed_engram(who, identifier, embedding.get_embedder())
        async with transaction_scope():
            await arm(who)
            has_files = await Attachment.exists()
        if has_files:
            await original_ready(who, output)
        # Failure rather than accepting a words-only memory.
        async with transaction_scope():
            if await embedding.engrams_lacking(who):
                raise scale.PilotError("Incomplete product vectors")

    original_ready = assistant.ready
    server._run = guarded

    # The existing adapter calls ready outside _run. Work is already completed
    # inside our lock, so that hook must not repeat it or see another call's prior.
    async def completed(who: Principal, output: Path) -> None:
        """Keep the shared adapter hook without repeating completed background work.

        :param who: fictional principal
        :param output: artifact directory
        """

    assistant.ready = completed
    assistant.serve(args)


async def create_databases() -> None:
    """Create only the three named databases with the existing application role."""
    parsed = urlsplit(get_settings().dsn)
    connection = await asyncpg.connect(
        urlunsplit(parsed._replace(path="/reef_dream_b"))
    )
    try:
        if await connection.fetchval(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ):
            raise scale.PilotError("Privileged role refused")
        for name in bulk.DATABASES:
            row = await connection.fetchrow(
                "SELECT pg_get_userbyid(datdba)=current_user AS owned FROM pg_database WHERE datname=$1",
                name,
            )
            if row and not row["owned"]:
                raise scale.PilotError("Dedicated database has another owner")
            if not row:
                await connection.execute(f'CREATE DATABASE "{name}"')
    finally:
        await connection.close()
    # The cluster's existing helper role owns SECURITY DEFINER functions.
    # A fresh database needs the same schema grant as the earlier eval DBs;
    # ownership transfers in the normal migration chain otherwise fail.
    for name in bulk.DATABASES:
        local = await asyncpg.connect(urlunsplit(parsed._replace(path="/" + name)))
        try:
            await local.execute("GRANT CREATE ON SCHEMA public TO reef_authz")
        finally:
            await local.close()


async def export(
    principal: Principal, args: argparse.Namespace, receipts: list[dict]
) -> dict:
    """Export fiction, its observed history and numeric shape at a checkpoint.

    :param principal: fictional owner
    :param args: local output
    :param receipts: successful batch receipts
    :returns: exported snapshot
    """
    live = await base.snapshot(principal)
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        rows = await Engram.objects()
        revisions = await Revision.objects()
        files = await Attachment.count()
        access = await EngramAccess.select(EngramAccess.via)
    live_refs = {str(e.id): f"{aliases[e.space_id]}/{e.path}" for e in rows}
    # Match history by stable id when a person moves an engram between paths.
    history = [
        {**scale.read(p), "ref": live_refs[p.parent.name]}
        for p in (args.output / "observations").glob("*/*.json")
        if p.parent.name in live_refs
    ]
    for e in rows:
        if e.path == "meta/persona.md":
            continue
        observed = [r for r in history if r["ref"] == f"{aliases[e.space_id]}/{e.path}"]
        actual = [r for r in revisions if r.engram_id == e.id]
        if Counter((r["body"], r["date"]) for r in observed) != Counter(
            (r.body, r.created_at.isoformat()) for r in actual
        ):
            raise scale.PilotError("Revision observations differ from product history")
    metadata = {
        f"{aliases[e.space_id]}/{e.path}": {
            "tags": e.tags,
            "created_at": e.created_at.isoformat(),
            "updated_at": e.updated_at.isoformat(),
        }
        for e in rows
    }
    events = [
        {"kind": "assistant", "seconds": r["seconds"] / r["sessions"]}
        for r in receipts
        for _ in range(r["sessions"])
    ]
    shape = representative.shape(live, history, events, metadata)
    shape.update(
        files=files,
        usage=dict(Counter(r["via"] for r in access)),
        wall_seconds=sum(r["seconds"] for r in receipts),
    )
    folder = args.output / "checkpoints" / str(count(live))
    for ref, row in live.items():
        dest = folder / "engrams" / ref
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(row["body"])
    scale.write(folder / "snapshot.json", live)
    scale.write(folder / "metadata.json", metadata)
    scale.write(folder / "shape.json", shape)
    scale.write(folder / "history.json", history)
    (folder / "README.md").write_text(
        "Fiction only. Read engrams/ for assistant-written Markdown; snapshot.json and metadata.json preserve product versions and dates. shape.json contains counts.\n"
    )
    return live


async def private_measure(args: argparse.Namespace, checkpoint: int) -> None:
    """Run private imports in a different process and never inherit the writer DB.

    :param args: validated artifact paths
    :param checkpoint: existing fiction snapshot count, zero for baseline
    """
    env = dict(os.environ)
    env.pop("DATABASE_URL", None)
    args.private_output.mkdir(parents=True, exist_ok=True)
    with (args.private_output / f"launcher-{checkpoint}.log").open("a") as log:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(scale.ROOT / "scripts/eval/dream_scale_bulk.py"),
            "measure",
            "--output",
            str(args.output),
            "--private-output",
            str(args.private_output),
            "--checkpoint",
            str(checkpoint),
            env=env,
            stdout=log,
            stderr=log,
        )
        if await process.wait():
            raise scale.PilotError("Private measurement failed; inspect private log")


async def run(args: argparse.Namespace) -> None:
    """Generate bounded conversations, pausing for the required checkpoint reading.

    :param args: prepare or generate options
    """
    args.output.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    if any(
        urlsplit(url).hostname not in scale.LOCAL
        for url in (settings.embedding.url, settings.rerank.url)
    ):
        raise scale.PilotError("Both local services are required")
    await create_databases()
    await base.prepare(args.output)
    try:
        principal = await base.owner(args.output)
        events = bulk.life()
        manifest = {
            "events": scale.digest(events),
            "protocol": scale.digest(bulk.PROTOCOL.read_text()),
            "limit": bulk.LIMIT,
            "sessions": bulk.SESSIONS,
            "hours": bulk.HOURS,
        }
        marker = args.output / "manifest.json"
        if marker.exists() and scale.read(marker) != manifest:
            raise scale.PilotError("Frozen life or protocol changed")
        scale.write(marker, manifest)
        scale.write(args.output / "life.json", events)
        if args.action == "prepare":
            print("Dedicated databases and fictional account prepared; no actor calls.")
            return
        if (args.output / "pending.json").exists():
            raise scale.PilotError(
                "An ambiguous batch needs inspection; no automatic replay"
            )
        receipts = [
            scale.read(p) for p in sorted((args.output / "batches").glob("*.json"))
        ]
        live = await base.snapshot(principal)
        if receipts and scale.digest(live) != receipts[-1]["snapshot_hash"]:
            raise scale.PilotError("State changed since last successful batch")
        await private_measure(args, 0)
        # The account bootstrap creates its persona before any actor tool runs.
        # Drain that initial job too; per-call processing only sees changed ids.
        await assistant.ready(principal, args.output)
        args.database = bulk.BULK_DB
        args.actor_args = [
            str(scale.ROOT / "scripts/eval/dream_scale_bulk.py"),
            "serve",
            "--output",
            str(args.output),
        ]
        stop = None
        while True:
            completed = sum(r["sessions"] for r in receipts)
            elapsed = sum(r["seconds"] for r in receipts)
            n = count(live)
            if n >= 300 and not (args.output / "checkpoint-300.json").exists():
                await export(principal, args, receipts)
                await private_measure(args, n)
                scale.write(
                    args.output / "checkpoint-300.json",
                    {"count": n, "sessions": completed},
                )
            if (args.output / "checkpoint-300.json").exists() and not (
                args.output / "review-300.json"
            ).exists():
                print(
                    f"Checkpoint ready: {n} fictional engrams, {completed} sessions; read twenty before continuing."
                )
                return
            if (
                n >= bulk.LIMIT
                or completed >= bulk.SESSIONS
                or elapsed >= bulk.HOURS * 3600
            ):
                stop = (
                    "count"
                    if n >= bulk.LIMIT
                    else "sessions"
                    if completed >= bulk.SESSIONS
                    else "time"
                )
            if completed >= 1000 and completed % 100 == 0:
                older = receipts[-101]["count"] if len(receipts) >= 101 else 0
                rate = (n - older) / 200
                seconds_per_session = sum(r["seconds"] for r in receipts[-100:]) / 200
                capacity = min(
                    bulk.SESSIONS - completed,
                    (bulk.HOURS * 3600 - elapsed) / seconds_per_session,
                )
                if rate <= 0 or rate * capacity < bulk.LIMIT - n:
                    stop = "creation_rate"
            if stop:
                await export(principal, args, receipts)
                if n:
                    await private_measure(args, n)
                scale.write(
                    args.output / "finished.json",
                    {
                        "reason": stop,
                        "count": n,
                        "sessions": completed,
                        "generation_seconds": elapsed,
                    },
                )
                print(f"Generation stopped: {stop}; {n} engrams, {completed} sessions.")
                return
            batch = events[completed : completed + 2]
            scale.write(
                args.output / "pending.json",
                {"events": batch, "snapshot_hash": scale.digest(live)},
            )
            args.timeout = min(900, max(1, bulk.HOURS * 3600 - elapsed))
            started = time.perf_counter()
            results = await asyncio.gather(
                *(
                    actor.turn(args, {**e, "at": e["date"] + "T12:00:00"})
                    for e in batch
                ),
                return_exceptions=True,
            )
            if any(isinstance(r, BaseException) for r in results):
                raise scale.PilotError(
                    "Batch failed; inspect public calls and pending marker"
                )
            live = await base.snapshot(principal)
            receipt = {
                "sessions": len(batch),
                "completed": completed + len(batch),
                "seconds": time.perf_counter() - started,
                "count": count(live),
                "input_hash": scale.digest(batch),
                "snapshot_hash": scale.digest(live),
            }
            scale.write(
                args.output / "batches" / f"{completed + len(batch):04}.json", receipt
            )
            scale.write(args.output / "latest-snapshot.json", live)
            (args.output / "pending.json").unlink()
            receipts.append(receipt)
            print(
                f"Sessions {receipt['completed']}; engrams {receipt['count']}; batch {receipt['seconds']:.1f}s",
                flush=True,
            )
    finally:
        await DB.close_connection_pool()
