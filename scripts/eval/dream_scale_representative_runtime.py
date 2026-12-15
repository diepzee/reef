"""Local product adapters for the frozen representative document pilot."""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import dream_scale as scale
import dream_scale_assistant_runtime as assistant
import dream_scale_representative as representative
import dream_scale_runtime as base
from dream_scale_assistant import conversation_runner

from reef import engrams
from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.methods import Caller, capture
from reef.models import Attachment, Engram, EngramAccess, Revision


async def turn(args: argparse.Namespace, event: dict) -> dict:
    """Use the conversation runner's real assistant with unchanged product tools.

    :param args: local output and dedicated database
    :param event: natural person message and simulated timestamp
    :returns: parsed public calls and answer, never private reasoning or environment
    """
    runner = conversation_runner()
    empty = args.output / "empty"
    empty.mkdir(exist_ok=True)
    prefix = "mcp_servers.reef_local"
    server = runner.Server(
        "reef_local",
        (
            f"{prefix}.command={json.dumps(sys.executable)}",
            f"{prefix}.args={json.dumps(getattr(args, 'actor_args', [str(scale.ROOT / 'scripts/eval/dream_scale_representative.py'), 'serve', '--database', args.database, '--output', str(args.output)]) + ['--date', event['at'], '--session', event['id']])}",
            f"{prefix}.cwd={json.dumps(str(scale.ROOT))}",
            f"{prefix}.env_vars={json.dumps(['DATABASE_URL', 'REEF_EMBEDDING_URL', 'REEF_FILE_TEXT', 'REEF_RERANK_URL', 'TMPDIR'])}",
            f"{prefix}.startup_timeout_sec=60",
        ),
        lambda: "Check the local pilot server",
    )
    command = runner.codex_command(server, tools=None, session_id=None, workdir=empty)
    command[-1:-1] = [
        "--disable",
        "multi_agent",
        "--disable",
        "multi_agent_v2",
        "--ephemeral",
    ]
    allowed = {
        "PATH",
        "HOME",
        "LANG",
        "TMPDIR",
        "DATABASE_URL",
        "REEF_EMBEDDING_URL",
        "REEF_FILE_TEXT",
        "REEF_RERANK_URL",
    }
    env = {k: v for k, v in os.environ.items() if k in allowed}
    env["CODEX_HOME"] = str(runner.codex_home())
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    try:
        stdout, _ = await asyncio.wait_for(
            process.communicate(event["message"].encode()),
            getattr(args, "timeout", 900),
        )
    except (TimeoutError, asyncio.CancelledError):
        # MCP servers are descendants too: do not leave a timed-out writer alive.
        os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
        raise scale.PilotError("Assistant timed out; inspect pending step") from None
    parsed = runner.parse_events(stdout.decode().splitlines())
    record = json.loads(sys.modules["score"].redact(json.dumps(asdict(parsed))))
    record["returncode"] = process.returncode
    scale.write(args.output / "calls" / f"{event['id']}.json", record)
    if (
        parsed.error
        or parsed.other_tools
        or process.returncode
        or (args.output / "service-failure.json").exists()
        or any(
            not t.ok and t.output_text == assistant.server.FAILED
            for t in parsed.tool_calls
        )
    ):
        raise scale.PilotError("Assistant failed; inspect saved public calls")
    return record


async def person(principal: Principal, event: dict) -> list | dict:
    """Write authored text through the product person channel and version guard.

    :param principal: isolated fictional owner
    :param event: import, append or exact replacement
    :returns: unchanged method result
    """
    prior = await base.snapshot(principal)
    ref = "personal/" + event["path"]
    previous = prior.get(ref)
    if event["kind"] == "import" and previous:
        raise scale.PilotError("Import would replace a document")
    if event["kind"] != "import" and not previous:
        raise scale.PilotError("Edited document is missing")
    item = {
        "path": event["path"],
        "body": representative.edit(previous["body"] if previous else "", event),
    }
    if previous:
        item["expected_version"] = previous["version"]
    else:
        item.update(title=event["title"], tags=event["tags"])
    stamp = datetime.fromisoformat(event["at"])
    with (
        patch.object(engrams, "_now", lambda: stamp),
        patch.object(capture, "datetime", base.session_clock(stamp)),
    ):
        return await capture.write(
            Caller(principal, "person", event["id"]),
            event["reason"],
            "personal",
            [item],
            event["reason"],
        )


async def export(principal: Principal, world: dict, output: Path) -> dict:
    """Export live text and verify that per-call observations cover every revision.

    :param principal: isolated owner
    :param world: frozen events and ledger
    :param output: artifact directory
    :returns: live state and chronological revision observations
    """
    live = await base.snapshot(principal)
    receipts = [scale.read(p) for p in sorted((output / "steps").glob("step-???.json"))]
    observations = {}
    for receipt in receipts:
        snapshots = [
            scale.read(p)
            for p in sorted((output / "tool-snapshots" / receipt["id"]).glob("*.json"))
        ]
        snapshots.append(receipt["snapshot"])
        for snapshot in snapshots:
            for ref, row in snapshot.items():
                observations.setdefault(
                    (ref, row["version"]),
                    {
                        **row,
                        "ref": ref,
                        "date": receipt["at"],
                        "channel": "assistant"
                        if receipt["kind"] == "assistant"
                        else "person",
                    },
                )
    history = list(observations.values())
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        rows = await Engram.objects()
        revisions = await Revision.objects()
        files = await Attachment.count()
        access = await EngramAccess.select(EngramAccess.via)
    meta = {
        f"{aliases[e.space_id]}/{e.path}": {
            "tags": e.tags,
            "created_at": e.created_at.isoformat(),
        }
        for e in rows
    }
    for e in rows:
        ref = f"{aliases[e.space_id]}/{e.path}"
        if e.path == "meta/persona.md":
            continue
        observed = [r for r in history if r["ref"] == ref]
        actual = [r for r in revisions if r.engram_id == e.id]
        if len(actual) != len(observed) or sorted(
            r["version"] for r in observed
        ) != list(range(1, e.version + 1)):
            raise scale.PilotError(
                "A revision was not captured; do not infer edit sizes"
            )
        if Counter(
            (r.body, r.channel, r.created_at.isoformat()) for r in actual
        ) != Counter((r["body"], r["channel"], r["date"]) for r in observed):
            raise scale.PilotError(
                "Observed content, author channel or clock differs from product history"
            )
    scale.write(output / "snapshot.json", live)
    scale.write(output / "history.json", history)
    scale.write(output / "ledger.json", world["facts"])
    scale.write(output / "subjects.json", world["subjects"])
    for ref, row in live.items():
        path = output / "engrams" / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(row["body"])
    result = representative.shape(live, history, receipts, meta)
    result.update(files=files, usage=dict(Counter(r["via"] for r in access)))
    calls = [scale.read(p) for p in sorted((output / "calls").glob("*.json"))]
    result["tools"] = dict(Counter(t["tool"] for c in calls for t in c["tool_calls"]))
    scale.write(output / "shape.json", result)
    return {"live": live, "history": history}


async def measure(principal: Principal, world: dict, state: dict, output: Path) -> None:
    """Require manually reviewed literal source bindings before product retrieval.

    :param principal: isolated owner
    :param world: unchanged development labels
    :param state: exported product text
    :param output: output directory with source-review.json
    """
    review = scale.read(output / "source-review.json")
    if not review.get("reviewed") or review["sources_hash"] != scale.digest(
        state["live"]
    ):
        raise scale.PilotError("Review the actual written sources before measurement")
    evidence = scale.read(output / "evidence.json")
    if set(evidence) != {f["id"] for f in world["facts"]}:
        raise scale.PilotError(
            "Every ledger fact needs explicit recorded/missing status"
        )
    for sources in evidence.values():
        for source in sources:
            current = state["live"].get(source["ref"])
            if (
                not current
                or current["version"] != source["version"]
                or source["quote"] not in current["body"]
            ):
                raise scale.PilotError("Reviewed quote no longer matches its source")
    if (output / "measures.json").exists():
        raise scale.PilotError("Keep the completed measurement")
    qworld = {"facts": world["facts"], "sessions": [{"date": "2024-07-03"}]}
    missing = {f for q in world["questions"] for f in q["fact_ids"] if not evidence[f]}
    measured = await base.measure(
        principal, qworld, world["questions"], dict(**state, evidence=evidence), output
    )
    # Keep the original questions, but never classify a recording failure as
    # a retrieval miss. The raw payloads still show where wrong text surfaced.
    measured["unrecorded_required_facts"] = sorted(missing)
    questions = {q["id"]: q for q in world["questions"]}
    for row in measured["questions"]:
        needed = set(questions[row["id"]]["fact_ids"])
        row["unrecorded_required_facts"] = sorted(needed & missing)
        for limit in ("5", "20"):
            row[limit]["all_recorded_facts"] = (
                set(row[limit]["facts_covered"]) == needed - missing
            )
            if needed & missing:
                row[limit]["all_facts"] = None
    scale.write(output / "measures.json", measured)


async def run(args: argparse.Namespace) -> None:
    """Resume only matching completed inputs; never repeat an ambiguous model turn.

    :param args: action, local output and dedicated database
    """
    args.output = args.output.resolve()
    output = args.output
    if not output.is_relative_to(scale.ROOT):
        raise scale.PilotError("Artifacts must stay in the worktree")
    output.mkdir(parents=True, exist_ok=True)
    if urlsplit(get_settings().embedding.url).hostname not in scale.LOCAL:
        raise scale.PilotError("Use the local product embedding service")
    world, fingerprint = representative.inputs()
    manifest = {
        "inputs": fingerprint,
        "database": args.database,
        "model": "gpt-6-astra",
        "embedding": get_settings().embedding.model,
        "search": get_settings().search.model_dump(),
        "usage": get_settings().usage.model_dump(),
        "protocol_hash": scale.digest(
            (scale.ROOT / "src/reef/protocol.md").read_text()
        ),
    }
    if (output / "manifest.json").exists() and scale.read(
        output / "manifest.json"
    ) != manifest:
        raise scale.PilotError("Frozen inputs or settings changed")
    scale.write(output / "manifest.json", manifest)
    await base.prepare(output)
    try:
        principal = await base.owner(output)
        await assistant.ready(principal, output)
        complete = await base.receipts(principal)
        for receipt in complete:
            scale.write(output / "steps" / f"{receipt['id']}.json", receipt)
        if complete and complete[-1]["snapshot"] != await base.snapshot(principal):
            raise scale.PilotError("Memory differs from the last receipt")
        completed = {r["id"]: r for r in complete}
        if args.action == "measure" and set(completed) != {
            e["id"] for e in world["events"]
        }:
            raise scale.PilotError("Complete the frozen replay before measuring")
        if args.action == "run":
            for event in world["events"]:
                if event["id"] in completed:
                    if completed[event["id"]]["input_hash"] != scale.digest(event):
                        raise scale.PilotError("Completed step changed")
                    continue
                pending = output / "steps" / f"{event['id']}.pending.json"
                if pending.exists() or (output / "service-failure.json").exists():
                    raise scale.PilotError(
                        "Inspect unfinished step; never resend it automatically"
                    )
                scale.write(pending, event)
                started = time.perf_counter()
                if event["kind"] == "assistant":
                    result = await turn(args, event)
                else:
                    result = await person(principal, event)
                await assistant.ready(principal, output)
                receipt = {
                    "id": event["id"],
                    "kind": event["kind"],
                    "at": event["at"],
                    "input_hash": scale.digest(event),
                    "seconds": time.perf_counter() - started,
                    "result": result,
                    "snapshot": await base.snapshot(principal),
                }
                async with transaction_scope():
                    await arm(principal)
                    await Engram.raw(
                        "INSERT INTO scale_pilot_receipts (person_id,session_id,payload) VALUES ({},{},{}::jsonb)",
                        principal.person_id,
                        event["id"],
                        json.dumps(receipt),
                    )
                scale.write(output / "steps" / f"{event['id']}.json", receipt)
                pending.unlink()
                print(
                    f"{event['id']} {event['kind']}: {receipt['seconds']:.1f}s",
                    flush=True,
                )
        state = await export(principal, world, output)
        if args.action == "measure":
            await measure(principal, world, state, output)
    finally:
        await DB.close_connection_pool()
