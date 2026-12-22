"""Run frozen topics conversations through the existing isolated product adapter."""

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import asyncpg
import dream_scale as scale
import dream_scale_assistant_runtime as assistant
import dream_scale_bulk_runtime as bulk_runtime
import dream_scale_representative_runtime as actor
import dream_scale_runtime as base
import topics_fixture as fixture
from topics_metrics import index_followups, summarize

from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.methods import Caller, find
from reef.models import Engram, Revision


def verify_settings() -> None:
    """Check resolved product settings before any connection or served request."""
    settings = get_settings()
    if settings.dsn != fixture.DSN or settings.migration_dsn != fixture.DSN:
        raise scale.PilotError(
            "Resolved database differs from the fixed application DSN"
        )
    if settings.dream.enabled:
        raise scale.PilotError("Dream must remain disabled")
    if any(
        urlsplit(url).hostname not in scale.LOCAL
        for url in (settings.embedding.url, settings.rerank.url)
    ):
        raise scale.PilotError("Local embedding and reranking services are required")


def serve(args: argparse.Namespace) -> None:
    """Refuse every other DB and bind causal labels without showing them to Codex."""
    verify_settings()
    if scale.read(args.output / "manifest.json") != fixture.manifest(args.output):
        raise scale.PilotError("Frozen inputs differ")
    script = scale.read(args.output / "script.json")
    event = next(e for e in script["sessions"] if e["id"] == args.session)
    if args.date != event["date"] + "T12:00:00":
        raise scale.PilotError("Session clock differs from script")
    args.session_subject = event["subject"]
    bulk_runtime.serve(args, database=fixture.DATABASE, limit=fixture.LIMIT)


async def prepare(output: Path) -> Principal:
    """Migrate the existing database as reef, with no administrative connection."""
    verify_settings()
    connection = await asyncpg.connect(fixture.DSN)
    try:
        row = await connection.fetchrow(
            "SELECT current_database() AS db, current_user AS role, "
            "rolsuper OR rolbypassrls AS privileged FROM pg_roles WHERE rolname=current_user"
        )
        if row["db"] != fixture.DATABASE or row["role"] != "reef" or row["privileged"]:
            raise scale.PilotError("Live database or application role differs")
        if not await connection.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector')"
        ):
            raise scale.PilotError("Provisioned vector extension is missing")
        await connection.execute("GRANT CREATE ON SCHEMA public TO reef_authz")
    finally:
        await connection.close()
    await base.prepare(output)
    principal = await base.owner(
        output, display_name="Senne Vermeer (fictional topics fixture)"
    )
    await assistant.ready(principal, output)
    settings = get_settings()
    scale.write(
        output / "environment.json",
        {
            "database": fixture.DATABASE,
            "role": "reef",
            "host": "localhost",
            "port": 5433,
            "python": sys.version,
            "model": "gpt-6-astra",
            "embedding_url": settings.embedding.url,
            "embedding_model": settings.embedding.model,
            "rerank_url": settings.rerank.url,
            "rerank_model": settings.rerank.model,
            "git_head": (
                await asyncio.to_thread(
                    subprocess.check_output, ["git", "rev-parse", "HEAD"], text=True
                )
            ).strip(),
        },
    )
    return principal


async def export(principal: Principal, output: Path, completed: int) -> dict:
    """Save all live text and verify revision observations before computing truth."""
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        rows = await Engram.objects()
        revisions = await Revision.objects()
    live = {
        str(e.id): {
            "ref": f"{aliases[e.space_id]}/{e.path}",
            "version": e.version,
            "body": e.body,
            "title": e.title,
            "tags": e.tags,
            "created_at": e.created_at.isoformat(),
            "updated_at": e.updated_at.isoformat(),
        }
        for e in rows
    }
    observations = [
        {**scale.read(path), "id": path.parent.name}
        for path in sorted((output / "observations").glob("*/*.json"))
    ]
    for identifier, row in live.items():
        if row["ref"].endswith("/meta/persona.md"):
            continue
        actual = [r for r in revisions if str(r.engram_id) == identifier]
        observed = [r for r in observations if r["id"] == identifier]
        if Counter((r.body, r.created_at.isoformat()) for r in actual) != Counter(
            (r["body"], r["date"]) for r in observed
        ):
            raise scale.PilotError("Revision observations differ from product history")
    script = scale.read(output / "script.json")
    mutations = [scale.read(p) for p in sorted((output / "mutations").glob("*/*.json"))]
    shape = summarize([s["id"] for s in script["subjects"]], live, mutations)
    # Include sessions with no calls or writes in the truth map as empty edges.
    for path in sorted((output / "sessions").glob("*.json")):
        shape["session_changes"].setdefault(scale.read(path)["id"], [])
    truth = {"engrams": shape.pop("truth"), "sessions": shape.pop("session_changes")}
    truth["session_subjects"] = {e["id"]: e["subject"] for e in script["sessions"]}
    folder = output / "checkpoints" / f"{completed:04}"
    scale.write(folder / "snapshot.json", live)
    scale.write(folder / "history.json", observations)
    scale.write(folder / "shape.json", shape)
    scale.write(folder / "truth-map.json", truth)
    scale.write(output / "truth-map.json", truth)
    for row in live.values():
        target = folder / "engrams" / row["ref"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(row["body"])
    return shape


async def index_measure(principal: Principal, output: Path) -> dict:
    """Enumerate product folders and count actual response JSON characters."""
    caller = Caller(principal, "assistant", None)
    responses, seen, visited, queue = [], set(), set(), [{}]
    while queue:
        request = queue.pop(0)
        request_key = json.dumps(request, sort_keys=True)
        if request_key in visited:
            continue
        visited.add(request_key)
        started = time.perf_counter()
        payload = await find.load_index(
            caller, "Measure fictional memory index", **request
        )
        responses.append(
            {
                "request": request,
                "payload": payload,
                "seconds": time.perf_counter() - started,
            }
        )
        for space in payload["spaces"]:
            seen.update(
                f"{space['alias']}/{line.split(' | ')[0]}" for line in space["engrams"]
            )
        queue.extend(index_followups(payload))
    live = await base.snapshot(principal)
    expected = {ref for ref in live if not ref.endswith("/meta/persona.md")}
    missing = expected - seen
    numbers = {
        "calls": len(responses),
        "expansions": len(responses) - 1,
        "continuation_calls": sum("cursor" in r["request"] for r in responses),
        "listed_refs": len(seen),
        "authored_reachable": len(expected & seen),
        "missing_authored": len(missing),
        "personas_listed": sum(ref.endswith("/meta/persona.md") for ref in seen),
        "characters": sum(
            len(json.dumps(r["payload"], ensure_ascii=False)) for r in responses
        ),
        "seconds": sum(r["seconds"] for r in responses),
    }
    first = responses[0]["payload"]
    numbers["characters_without_first_protocol"] = (
        numbers["characters"]
        - len(json.dumps(first, ensure_ascii=False))
        + len(
            json.dumps(
                {k: v for k, v in first.items() if k != "operating_protocol"},
                ensure_ascii=False,
            )
        )
    )
    scale.write(
        output / "index.json",
        {"numbers": numbers, "responses": responses, "missing": sorted(missing)},
    )
    if missing:
        raise scale.PilotError("Product index did not enumerate all authored engrams")
    return numbers


async def measure(principal: Principal, args: argparse.Namespace) -> dict:
    """Measure the preserved memory after stopping; never launch another session."""
    receipts = [
        scale.read(p) for p in sorted((args.output / "sessions").glob("*.json"))
    ]
    shape = await export(principal, args.output, len(receipts))
    shape["index"] = await index_measure(principal, args.output)
    shape["sessions"] = len(receipts)
    shape["interrupted_sessions"] = int((args.output / "pending.json").exists())
    shape["generation_seconds"] = scale.read(args.output / "generation-state.json")[
        "seconds"
    ]
    shape["observed_oneoff_sessions"] = sum(r["subject"] == "none" for r in receipts)
    shape["stop"] = (
        scale.read(args.output / "finished.json")
        if (args.output / "finished.json").exists()
        else None
    )
    scale.write(args.output / "measurements.json", shape)
    return shape


async def run(args: argparse.Namespace) -> None:
    """Run frozen sessions exactly once, with checkpoints and an active-time cap."""
    args.output.mkdir(parents=True, exist_ok=True)
    verify_settings()
    active_start = None
    previous_seconds = 0.0
    try:
        if args.action == "prepare":
            await prepare(args.output)
            print(
                "Topics database migrated and Senne account prepared; no memory sessions."
            )
            return
        if scale.read(args.output / "manifest.json") != fixture.manifest(args.output):
            raise scale.PilotError("Frozen script or protocol changed")
        await DB.start_connection_pool()
        identity = scale.read(args.output / "identity.json")
        principal = Principal(person_id=UUID(identity["id"]), email=identity["email"])
        if args.action == "measure":
            result = await measure(principal, args)
            print(
                json.dumps(
                    {
                        k: result[k]
                        for k in (
                            "sessions",
                            "generation_seconds",
                            "live_authored",
                            "index",
                        )
                    },
                    indent=2,
                )
            )
            return
        if (args.output / "finished.json").exists():
            raise scale.PilotError(
                "Run has stopped; ask the coordinator, never extend limits"
            )
        if (args.output / "pending.json").exists() or (
            args.output / "active.json"
        ).exists():
            raise scale.PilotError(
                "Ambiguous session or active interval; inspect, do not replay"
            )
        receipts = [
            scale.read(p) for p in sorted((args.output / "sessions").glob("*.json"))
        ]
        state_path = args.output / "generation-state.json"
        previous_seconds = (
            scale.read(state_path)["seconds"] if state_path.exists() else 0.0
        )
        live = await base.snapshot(principal)
        if receipts and scale.digest(live) != receipts[-1]["snapshot_hash"]:
            raise scale.PilotError("Memory changed after the last completed session")
        script = scale.read(args.output / "script.json")
        for event, receipt in zip(script["sessions"], receipts, strict=False):
            if receipt["id"] != event["id"] or receipt["input_hash"] != scale.digest(
                event
            ):
                raise scale.PilotError(
                    "Session receipts do not match the frozen prefix"
                )
        code = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [
                Path(__file__),
                fixture.PROTOCOL,
                scale.ROOT / "scripts/eval/topics_fixture.py",
                scale.ROOT / "scripts/eval/topics_metrics.py",
                scale.ROOT / "scripts/eval/dream_scale_runtime.py",
                scale.ROOT / "scripts/eval/dream_scale_assistant.py",
                scale.ROOT / "scripts/eval/dream_scale_assistant_runtime.py",
                scale.ROOT / "scripts/eval/dream_scale_bulk_runtime.py",
                scale.ROOT / "scripts/eval/dream_scale_representative_runtime.py",
                scale.ROOT / "scripts/conversations/run.py",
            ]
        }
        code_path = args.output / "generation-code.json"
        if code_path.exists() and scale.read(code_path) != code:
            raise scale.PilotError("Generation code changed since the first session")
        scale.write(code_path, code)
        args.database = fixture.DATABASE
        active_start = time.perf_counter()
        deadline = time.time() + fixture.SECONDS - previous_seconds
        scale.write(
            args.output / "active.json",
            {
                "started_at": time.time(),
                "prior_seconds": previous_seconds,
                "deadline": deadline,
            },
        )
        while True:
            elapsed = previous_seconds + time.perf_counter() - active_start
            count = bulk_runtime.count(live)
            reason = fixture.stop_reason(receipts, count, elapsed)
            if reason:
                scale.write(state_path, {"seconds": elapsed})
                scale.write(
                    args.output / "finished.json",
                    {
                        "reason": reason,
                        "count": count,
                        "sessions": len(receipts),
                        "generation_seconds": elapsed,
                    },
                )
                active_start = None
                (args.output / "active.json").unlink()
                await measure(principal, args)
                print(
                    f"Stopped: {reason}; {len(receipts)} sessions; {count} engrams; {elapsed / 3600:.3f} hours. Ask coordinator before further generation.",
                    flush=True,
                )
                return
            event = script["sessions"][len(receipts)]
            args.actor_args = [
                str(scale.ROOT / "scripts/eval/topics_fixture.py"),
                "serve",
                "--output",
                str(args.output),
                "--deadline",
                str(deadline),
            ]
            args.timeout = max(0.01, min(900, fixture.SECONDS - elapsed))
            scale.write(
                args.output / "pending.json",
                {"event": event, "snapshot_hash": scale.digest(live)},
            )
            started = time.perf_counter()
            await actor.turn(args, {**event, "at": event["date"] + "T12:00:00"})
            live = await base.snapshot(principal)
            receipt = {
                "id": event["id"],
                "subject": event["subject"],
                "date": event["date"],
                "seconds": time.perf_counter() - started,
                "count": bulk_runtime.count(live),
                "input_hash": scale.digest(event),
                "snapshot_hash": scale.digest(live),
            }
            scale.write(args.output / "sessions" / f"{event['id']}.json", receipt)
            receipts.append(receipt)
            scale.write(
                state_path,
                {"seconds": previous_seconds + time.perf_counter() - active_start},
            )
            (args.output / "pending.json").unlink()
            if len(receipts) % 50 == 0:
                await export(principal, args.output, len(receipts))
            print(
                f"Sessions {len(receipts)}; engrams {receipt['count']}; {receipt['seconds']:.1f}s",
                flush=True,
            )
    finally:
        if active_start is not None:
            scale.write(
                args.output / "generation-state.json",
                {"seconds": previous_seconds + time.perf_counter() - active_start},
            )
            (args.output / "active.json").unlink(missing_ok=True)
        await DB.close_connection_pool()
