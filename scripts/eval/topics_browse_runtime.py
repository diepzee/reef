"""Read-only product adapter; imported only after topics_browse binds its DSN."""

import asyncio
import fcntl
import json
import os
import random
import signal
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

import topics_browse as browse
from dream_scale_assistant import conversation_runner

from reef import context, embedding, server, usage
from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.models import Engram, Person

# Piccolo passes these to asyncpg for pooled and non-pooled connections.
DB.config["server_settings"] = {"default_transaction_read_only": "on"}


def principal() -> Principal:
    """Use the copied fixture's identity without creating or changing an account."""
    identity = browse.read(browse.OUTPUT.parent / "identity.json")
    return Principal(person_id=UUID(identity["id"]), email=identity["email"])


def settings() -> dict:
    """Check resolved settings before any database connection or product call."""
    s = get_settings()
    if s.dsn != browse.DSN or s.migration_dsn != browse.DSN:
        raise ValueError("Resolved database differs from the baseline DSN")
    if s.dream.enabled or s.reading.enabled or not s.search.parts:
        raise ValueError("Dream/file reading must be off and parts must be on")
    if (
        s.embedding.url != "http://127.0.0.1:11434"
        or s.rerank.url != "http://127.0.0.1:18787"
    ):
        raise ValueError("Only the declared local model services are permitted")
    if s.search.log or s.calls.log or s.search.activation:
        raise ValueError("The baseline requires default logging/activation settings")
    return {
        "database": browse.DATABASE,
        "model": "gpt-6-astra",
        "search": s.search.model_dump(),
        "rerank": s.rerank.model_dump(),
        "embedding": s.embedding.model_dump(),
        "index": s.index.model_dump(),
        "usage": s.usage.model_dump(),
    }


async def fingerprint() -> dict:
    """Read and hash all visible public-table rows under the fictional identity."""
    settings()
    who = principal()
    async with transaction_scope():
        await arm(who)
        state = (
            await Engram.raw(
                "SELECT current_database() AS database, current_user AS role, "
                "current_setting('transaction_read_only') AS readonly"
            )
        )[0]
        if state != {"database": browse.DATABASE, "role": "reef", "readonly": "on"}:
            raise ValueError("Wrong database, role or read-only connection state")
        account = await Person.objects().where(Person.id == who.person_id).first()
        if not account or account.search_priming or account.search_spreading:
            raise ValueError("Copied account missing or search overrides differ")
        aliases = await alias_map(who)
        rows = await Engram.objects()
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
        if live != browse.read(browse.OUTPUT.parent / "checkpoints/0300/snapshot.json"):
            raise ValueError("Baseline copy differs from the preserved checkpoint")
        if await embedding.engrams_lacking(who) or await embedding.files_lacking(who):
            raise ValueError("Copied vectors are incomplete; do not generate or repair")
        tables = await Engram.raw(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
        )
        hashes = {}
        for table in tables:
            name = table["tablename"].replace('"', '""')
            result = await Engram.raw(
                f"SELECT count(*) AS rows, md5(coalesce(string_agg(t::text, chr(10) ORDER BY t::text), '')) AS hash FROM \"{name}\" t"
            )
            hashes[table["tablename"]] = result[0]
    return {"connection": state, "live_engrams": len(live), "tables": hashes}


async def freeze() -> None:
    """Pin inputs, environment and randomized schedule before any model session."""
    path = browse.OUTPUT / "manifest.json"
    if path.exists():
        raise ValueError("Method is already frozen")
    if await asyncio.to_thread(
        subprocess.check_output,
        ["git", "diff", "origin/main", "--", "src/reef", "scripts/conversations"],
        cwd=browse.ROOT,
    ):
        raise ValueError(
            "Product or existing conversation runner differs from origin/main"
        )
    approved = browse.read(browse.OUTPUT / "questions-approved.json")
    if len(approved["questions"]) != 36 or any(
        q["language"] != "nl" for q in approved["questions"]
    ):
        raise ValueError("Expected the approved 36 Dutch questions")
    schedule = [
        {"question_id": q["id"], "repeat": repeat}
        for repeat in (1, 2)
        for q in approved["questions"]
    ]
    random.Random(browse.SEED).shuffle(schedule)
    schedule = [{"id": f"session-{n:03}", **r} for n, r in enumerate(schedule, 1)]
    before = await fingerprint()
    manifest = {
        "inputs": browse.inputs(),
        "settings": settings(),
        "product_commit": (
            await asyncio.to_thread(
                subprocess.check_output,
                ["git", "rev-parse", "origin/main"],
                cwd=browse.ROOT,
                text=True,
            )
        ).strip(),
        "frozen_at": datetime.now().astimezone().isoformat(),
        "seed": browse.SEED,
        "limits": {"sessions": browse.MAX_SESSIONS, "seconds": browse.MAX_SECONDS},
        "schedule": schedule,
        "database_before": before,
    }
    browse.write(path, manifest)
    (browse.OUTPUT / "method.md").write_bytes(browse.METHOD.read_bytes())
    print(
        json.dumps(
            {
                "frozen": str(path),
                "sessions_planned": len(schedule),
                "live_engrams": before["live_engrams"],
            }
        )
    )


def serve(args) -> None:
    """Expose the unchanged product schema; refuse all non-reading methods."""
    manifest = browse.check_frozen()
    if (
        args.session not in {r["id"] for r in manifest["schedule"]}
        or time.time() >= args.deadline
    ):
        raise ValueError("Unscheduled or expired session")
    settings()
    who = principal()

    async def current():
        return who

    async def no_write(*_args, **_kwargs):
        return None

    server.current_principal = current
    server.current_session_id = usage.current_session_id = lambda: args.session
    # These side effects are not retrieval outputs. Suppress them so sessions
    # are independent and every DB statement remains read-only.
    usage.record = no_write
    context._queue_backfills = no_write
    original = server._run
    embed_question = embedding.embed_question
    count = 0

    async def checked_embedding(text):
        result = await embed_question(text)
        if result is None:
            browse.write(
                browse.OUTPUT / "service-failure.json",
                {"session": args.session, "code": "query_embedding_failed"},
            )
            raise ValueError("Query embedding failed")
        return result

    embedding.embed_question = checked_embedding

    async def call(method, reason, *pos, **kw):
        nonlocal count
        settings()
        started = time.perf_counter()
        if time.time() >= args.deadline:
            result = server._error("Baseline time limit reached. [baseline_deadline]")
        elif method.__name__ not in browse.READ_METHODS:
            result = server._error(
                "This evaluation memory is read-only. [baseline_read_only]"
            )
        else:
            result = await original(method, reason, *pos, **kw)
        count += 1
        browse.write(
            browse.OUTPUT / "tool-timing" / args.session / f"{count:03}.json",
            {
                "method": method.__name__,
                "seconds": time.perf_counter() - started,
                "write_refused": method.__name__ not in browse.READ_METHODS,
            },
        )
        return result

    server._run = call
    server.mcp.run(transport="stdio")


async def turn(event: dict, question: dict, deadline: float) -> dict:
    """Run one fresh conversation via the existing runner, saving public data only."""
    runner = conversation_runner()
    empty = browse.OUTPUT / "empty"
    empty.mkdir(exist_ok=True)
    prefix = "mcp_servers.reef_local"
    tool_server = runner.Server(
        "reef_local",
        (
            f"{prefix}.command={json.dumps(sys.executable)}",
            f"{prefix}.args={json.dumps([str(browse.ROOT / 'scripts/eval/topics_browse.py'), 'serve', '--session', event['id'], '--deadline', str(deadline)])}",
            f"{prefix}.cwd={json.dumps(str(browse.ROOT))}",
            f"{prefix}.env_vars={json.dumps(['DATABASE_URL', 'TMPDIR'])}",
            f"{prefix}.startup_timeout_sec=60",
        ),
        lambda: "Check the local read-only baseline server",
    )
    command = runner.codex_command(
        tool_server, tools=None, session_id=None, workdir=empty
    )
    command[-1:-1] = [
        "--disable",
        "multi_agent",
        "--disable",
        "multi_agent_v2",
        "--ephemeral",
    ]
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "TMPDIR", "DATABASE_URL"}
    }
    env["CODEX_HOME"] = str(runner.codex_home())
    started = time.perf_counter()
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    task = asyncio.create_task(process.communicate(question["question"].encode()))
    timed_out = False
    try:
        stdout, _ = await asyncio.wait_for(
            asyncio.shield(task), max(0.001, deadline - time.time())
        )
    except (TimeoutError, asyncio.CancelledError):
        timed_out = True
        os.killpg(process.pid, signal.SIGKILL)
        stdout, _ = await task
    elapsed = time.perf_counter() - started
    parsed = runner.parse_events(stdout.decode().splitlines())
    record = asdict(parsed)
    record.update(
        **event,
        kind=question["kind"],
        seconds=elapsed,
        returncode=process.returncode,
        timed_out=timed_out,
        calls=len(parsed.tool_calls),
        calls_by_kind=dict(Counter(t.tool for t in parsed.tool_calls)),
    )
    record.update(browse.character_counts(record["tool_calls"]))
    # parse_events discards reasoning. Preserve full public answers exactly.
    browse.write(browse.OUTPUT / "sessions" / f"{event['id']}.json", record)
    return record


async def run() -> None:
    """Run the frozen schedule once, under one continuous 90-minute deadline."""
    with (browse.OUTPUT / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = browse.check_frozen()
        for name in ("started.json", "finished.json", "pending.json"):
            if (browse.OUTPUT / name).exists():
                raise ValueError(
                    "Run has already started; never replay or resume automatically"
                )
        if await fingerprint() != manifest["database_before"]:
            raise ValueError("Baseline database changed since freeze")
        questions = {
            q["id"]: q
            for q in browse.read(browse.OUTPUT / "questions-approved.json")["questions"]
        }
        started = time.time()
        deadline = started + browse.MAX_SECONDS
        browse.write(
            browse.OUTPUT / "started.json", {"started": started, "deadline": deadline}
        )
        rows, stop = [], "sessions"
        try:
            for event in manifest["schedule"][: browse.MAX_SESSIONS]:
                if time.time() >= deadline:
                    stop = "time"
                    break
                browse.check_frozen()
                browse.write(browse.OUTPUT / "pending.json", event)
                record = await turn(event, questions[event["question_id"]], deadline)
                rows.append(record)
                (browse.OUTPUT / "pending.json").unlink()
                if await fingerprint() != manifest["database_before"]:
                    raise ValueError("Baseline database changed during a session")
                print(
                    json.dumps(
                        {
                            k: record[k]
                            for k in (
                                "id",
                                "question_id",
                                "calls",
                                "characters",
                                "seconds",
                                "error",
                            )
                        }
                    ),
                    flush=True,
                )
                if record["timed_out"]:
                    stop = "time"
                    break
                if (
                    record["error"]
                    or record["other_tools"]
                    or record["returncode"]
                    or (browse.OUTPUT / "service-failure.json").exists()
                    or any(
                        not t["ok"] and t["output_text"] == server.FAILED
                        for t in record["tool_calls"]
                    )
                ):
                    raise ValueError(
                        "Session failed; preserve artifacts and ask coordinator"
                    )
        except BaseException:
            stop = "failure"
            raise
        finally:
            after = await fingerprint()
            browse.write(
                browse.OUTPUT / "finished.json",
                {
                    "stop": stop,
                    "sessions": len(rows),
                    "seconds": time.time() - started,
                    "database_after": after,
                    "database_unchanged": after == manifest["database_before"],
                },
            )
