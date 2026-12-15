"""Replay the scale pilot through product methods in a dedicated local database."""

import asyncio
import json
import sys
import time
from datetime import datetime, tzinfo
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import asyncpg
import dream_scale as scale

from reef import embedding, engrams, usage
from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.methods import Caller, capture, find
from reef.models import Engram, EngramAccess, Person
from reef.spaces import create_space, ensure_personal_space


def session_clock(stamp: datetime) -> type[datetime]:
    """Bind the inbox clock for one simulated session.

    :param stamp: naive fictional timestamp
    :returns: datetime-compatible class
    """

    class SimulatedDateTime(datetime):
        """Expose the session date to the product inbox timestamp."""

        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            """Return the fictional clock in the requested zone.

            :param tz: requested time zone
            :returns: session timestamp
            """
            return stamp.replace(tzinfo=tz)

    return SimulatedDateTime


async def snapshot(principal: Principal) -> dict:
    """Capture the caller's live content and versions under row security.

    :param principal: fictional owner
    :returns: ref-keyed content snapshot
    """
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        return {
            f"{aliases[e.space_id]}/{e.path}": {
                "title": e.title,
                "body": e.body,
                "version": e.version,
            }
            for e in await Engram.objects()
        }


async def prepare(output: Path) -> None:
    """Migrate the dedicated database as its non-superuser owner.

    :param output: local diagnostic directory
    :raises ValueError: for privileged roles or migration failure
    """
    connection = await asyncpg.connect(get_settings().dsn)
    try:
        if await connection.fetchval(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ):
            raise scale.PilotError("A superuser or BYPASSRLS role is not allowed")
    finally:
        await connection.close()
    with (output / "migration.log").open("w") as log:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "scripts/migrate.py", stdout=log, stderr=log
        )
        if await process.wait():
            raise scale.PilotError("Migration failed; see local migration.log")
    await DB.start_connection_pool()
    statements = """
        CREATE TABLE IF NOT EXISTS scale_pilot_receipts (
            person_id uuid NOT NULL, session_id text NOT NULL, payload jsonb NOT NULL,
            PRIMARY KEY(person_id, session_id));
        ALTER TABLE scale_pilot_receipts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE scale_pilot_receipts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS own_receipts ON scale_pilot_receipts;
        CREATE POLICY own_receipts ON scale_pilot_receipts
          USING (person_id = nullif(current_setting('app.person_id', true), '')::uuid)
          WITH CHECK (person_id = nullif(current_setting('app.person_id', true), '')::uuid)
    """
    for statement in statements.split(";"):
        if statement.strip():
            await DB._run_in_new_connection(statement)


async def owner(
    output: Path, *, display_name: str = "Nora (fictional pilot)"
) -> Principal:
    """Create or resume a single fictional owner without resetting any account.

    :param output: directory holding this run's identity marker
    :param display_name: invented person for this isolated fixture
    :returns: isolated principal
    """
    marker = output / "identity.json"
    if not marker.exists():
        identifier = str(uuid4())
        scale.write(
            marker, {"id": identifier, "email": f"scale-{identifier}@reef.example"}
        )
    identity = scale.read(marker)
    principal = Principal(person_id=UUID(identity["id"]), email=identity["email"])
    async with transaction_scope():
        await arm(principal)
        if not await Person.exists().where(Person.id == principal.person_id):
            await Person(
                id=principal.person_id,
                email=principal.email,
                display_name=display_name,
                invited_by_person_id=principal.person_id,
            ).save()
            await ensure_personal_space(principal.person_id, principal.email)
            await create_space(principal, "gezin")
    return principal


async def receipts(principal: Principal) -> list[dict]:
    """Read only this owner's atomic session receipts.

    :param principal: fictional owner
    :returns: completed session payloads in execution order
    """
    async with transaction_scope():
        await arm(principal)
        rows = await Engram.raw(
            "SELECT payload FROM scale_pilot_receipts WHERE person_id = {} ORDER BY session_id",
            principal.person_id,
        )
        return [
            json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"]
            for r in rows
        ]


async def replay(principal: Principal, world: dict, output: Path) -> dict:
    """Replay sessions atomically, resuming only from an unchanged snapshot.

    :param principal: fictional owner
    :param world: frozen life and scripted assistant choices
    :param output: artifact directory
    :returns: live evidence, recorded snapshots and write latency
    """
    completed = await receipts(principal)
    if completed and completed[-1]["snapshot"] != await snapshot(principal):
        raise scale.PilotError("Live memory differs from the last session receipt")
    for session, receipt in zip(world["sessions"], completed):
        if scale.digest(session) != receipt["input_hash"]:
            raise scale.PilotError("Session prefix changed")
    for session in world["sessions"][len(completed) :]:
        started = time.perf_counter()
        stamp = datetime.fromisoformat(session["date"] + "T12:00:00")
        caller = Caller(principal, "assistant", session["id"])
        outputs, mappings = [], []

        async with transaction_scope():
            await arm(principal)
            before_access = {
                r["id"] for r in await EngramAccess.select(EngramAccess.id)
            }
            with (
                patch.object(engrams, "_now", return_value=stamp),
                patch.object(capture, "datetime", session_clock(stamp)),
            ):
                for call in session["calls"]:
                    space = call["space"]
                    if call["tool"] == "write":
                        previous = await engrams.get_engram(
                            principal, space, call["path"]
                        )
                        result = await capture.write(
                            caller,
                            session["message"],
                            space,
                            [
                                {
                                    "path": call["path"],
                                    "title": call["title"],
                                    "body": call["text"],
                                    "expected_version": previous.version
                                    if previous
                                    else 0,
                                }
                            ],
                            "Simulated session",
                        )
                        path = result[0]["engram"]
                    elif call["tool"] == "log":
                        result = await capture.log(
                            caller,
                            session["message"],
                            space,
                            call["path"],
                            session["date"],
                            call["text"],
                        )
                        path = result["engram"]
                    else:
                        result = await capture.remember(
                            caller, session["message"], call["text"], space
                        )
                        path = result["engram"]
                    e = await engrams.get_engram(principal, space, path)
                    outputs.append(result)
                    mappings.extend(
                        {"fact": fid, "ref": f"{space}/{path}", "version": e.version}
                        for fid in call["facts"]
                    )
            new_access = [
                r["id"]
                for r in await EngramAccess.select(EngramAccess.id)
                if r["id"] not in before_access
            ]
            if new_access:
                await EngramAccess.update({EngramAccess.accessed_at: stamp}).where(
                    EngramAccess.id.is_in(new_access)
                )
            receipt = {
                "id": session["id"],
                "input_hash": scale.digest(session),
                "outputs": outputs,
                "evidence": mappings,
                "snapshot": await snapshot(principal),
                "seconds": time.perf_counter() - started,
            }
            await Engram.raw(
                "INSERT INTO scale_pilot_receipts(person_id,session_id,payload) VALUES ({}, {}, {}::jsonb)",
                principal.person_id,
                session["id"],
                json.dumps(receipt),
            )
        completed.append(receipt)
        scale.write(output / "sessions" / f"{session['id']}.json", receipt)
    # Reconstruct filesystem receipts even after a crash between DB commit and file save.
    for receipt in completed:
        scale.write(output / "sessions" / f"{receipt['id']}.json", receipt)
    live = await snapshot(principal)
    evidence: dict[str, list[dict]] = {f["id"]: [] for f in world["facts"]}
    facts = {f["id"]: f for f in world["facts"]}
    for receipt in completed:
        for item in receipt["evidence"]:
            quote = facts[item["fact"]]["quote"]
            row = {
                "ref": item["ref"],
                "version": live[item["ref"]]["version"],
                "quote": quote,
            }
            if quote in live[item["ref"]]["body"] and row not in evidence[item["fact"]]:
                evidence[item["fact"]].append(row)
    scale.write(output / "evidence.json", evidence)
    scale.write(output / "snapshot.json", live)
    for ref, content in live.items():
        path = output / "engrams" / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {content['title']}\n\n" + content["body"] + "\n")
    return {
        "evidence": evidence,
        "live": live,
        "seconds": sum(r["seconds"] for r in completed),
    }


async def measure(
    principal: Principal, world: dict, questions: list[dict], state: dict, output: Path
) -> dict:
    """Collect actual product recall and index payloads with a fixed eval clock.

    :param principal: fictional owner
    :param world: ledger and sessions
    :param questions: frozen development questions
    :param state: replayed live content and evidence map
    :param output: artifact directory
    :returns: deterministic per-question and index metrics
    """
    caller = Caller(principal, "assistant", None)
    rows = []
    today = world["sessions"][-1]["date"]
    # Only the clock expression changes: activation weights, decay and SQL stay product defaults.
    clock = usage._ACTIVATION_SQL.replace(
        "LOCALTIMESTAMP", f"TIMESTAMP '{today} 18:00:00'"
    )
    original_embed = embedding.embed_question
    query_calls = 0

    async def checked_question(text: str) -> tuple[str, list[float]]:
        """Observe the product query embedding and refuse silent word-only fallback.

        :param text: original question
        :returns: the unchanged product embedding
        """
        nonlocal query_calls
        query_calls += 1
        result = await original_embed(text)
        if result is None:
            raise scale.PilotError(
                "Product query embedding failed; no word-only result accepted"
            )
        return result

    with (
        patch.object(usage, "_ACTIVATION_SQL", clock),
        patch.object(embedding, "embed_question", checked_question),
    ):
        started = time.perf_counter()
        index = await find.load_index(caller, "Read the fictional memory index")
        index_seconds = time.perf_counter() - started
        scale.write(output / "index.json", index)
        listed = {
            f"{s['alias']}/{line.split(' | ')[0]}"
            for s in index["spaces"]
            for line in s["engrams"]
        }
        expansions, visited = [], set()
        reachable = set(listed)
        queue = [
            (s["alias"], f.split(" | ")[0])
            for s in index["spaces"]
            for f in s.get("folders", [])
        ]
        while queue:
            alias, name = queue.pop(0)
            if (alias, name) in visited:
                continue
            visited.add((alias, name))
            started = time.perf_counter()
            expanded = await find.load_index(
                caller, "Expand a fictional folder", alias, name
            )
            expansions.append(
                {
                    "space": alias,
                    "folder": name,
                    "seconds": time.perf_counter() - started,
                    "payload": expanded,
                }
            )
            for s in expanded["spaces"]:
                reachable.update(
                    f"{s['alias']}/{line.split(' | ')[0]}" for line in s["engrams"]
                )
                queue.extend(
                    (s["alias"], f.split(" | ")[0]) for f in s.get("folders", [])
                )
        scale.write(output / "index-expansions.json", expansions)
        for q in questions:
            row = {"id": q["id"], "question": q["question"]}
            for limit in (5, 20):
                started = time.perf_counter()
                hits = await find.recall(
                    caller,
                    "Answer a fictional household question",
                    q["question"],
                    q["space"],
                    limit,
                )
                scale.write(output / "recall" / q["id"] / f"{limit}.json", hits)
                row[str(limit)] = {
                    **scale.measure_hits(q, world["facts"], state["evidence"], hits),
                    "seconds": time.perf_counter() - started,
                }
            rows.append(row)
    return {
        "questions": rows,
        "query_embedding_calls": query_calls,
        "index": {
            "listed": len(listed),
            "spaces": len(index["spaces"]),
            "chars_with_protocol": len(json.dumps(index, ensure_ascii=False)),
            "seconds": index_seconds,
            "index_chars": len(
                json.dumps(
                    {k: v for k, v in index.items() if k != "operating_protocol"},
                    ensure_ascii=False,
                )
            ),
            "notice": index.get("notice"),
            "expansions": len(expansions),
            "reachable": len(reachable),
            "missing_refs": sorted(state["live"].keys() - reachable),
            "max_expansion_chars": max(
                (len(json.dumps(e["payload"], ensure_ascii=False)) for e in expansions),
                default=0,
            ),
        },
    }


async def run(args: SimpleNamespace) -> None:
    """Execute this pilot only; never invoke an answerer, judge or dream.

    :param args: validated command-line options
    :raises ValueError: for changed inputs, nonlocal embedding or large memory
    """
    world, questions = scale.read(args.world), scale.read(args.questions)
    scale.validate(world, questions)
    if not args.output.resolve().is_relative_to(scale.ROOT):
        raise scale.PilotError("Keep pilot artifacts inside this worktree")
    if len(world["sessions"]) > 180:
        raise scale.PilotError("This task stops at the pilot")
    settings = get_settings()
    if urlsplit(settings.embedding.url).hostname not in scale.LOCAL:
        raise scale.PilotError(
            "Start a local embedding service; words-only measurement is refused"
        )
    if settings.rerank.url:
        raise scale.PilotError(
            "Pilot is below the reranker threshold; remove the reranker URL"
        )
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = {
        "world": scale.digest(world),
        "questions": scale.digest(questions),
        "database": args.database,
        "embedding_model": settings.embedding.model,
        "search": settings.search.model_dump(),
        "index_budget": settings.index.budget_chars,
        "usage": settings.usage.model_dump(),
        "rerank": {
            "enabled": settings.rerank.enabled,
            "min_engrams": settings.rerank.min_engrams,
        },
        "clock": "session write dates; activation reference is final date 18:00",
        "code": {
            p: scale.digest((scale.ROOT / p).read_text())
            for p in (
                "scripts/eval/dream_scale.py",
                "scripts/eval/dream_scale_runtime.py",
                "src/reef/search.py",
                "src/reef/lifting.py",
                "src/reef/methods/find.py",
                "src/reef/methods/capture.py",
            )
        },
    }
    marker = args.output / "manifest.json"
    if marker.exists() and scale.read(marker) != manifest:
        raise scale.PilotError(
            "Inputs/settings/code changed; choose another output directory"
        )
    scale.write(marker, manifest)
    await prepare(args.output)
    try:
        principal = await owner(args.output)
        state = await replay(principal, world, args.output)
        if any(not state["evidence"][fid] for q in questions for fid in q["fact_ids"]):
            raise scale.PilotError("A question lacks live source evidence")
        if len(state["live"]) >= settings.rerank.min_engrams:
            raise scale.PilotError("Scale reranking has not been verified; stop")
        if (args.output / "report.json").exists():
            print("Verified completed pilot; existing measurements preserved.")
            return
        started = time.perf_counter()
        embedder = embedding.get_embedder()
        async with transaction_scope():
            await arm(principal)
            ids = [r["id"] for r in await Engram.select(Engram.id)]
        for identifier in ids:
            async with transaction_scope():
                await embedding.embed_engram(principal, identifier, embedder)
        async with transaction_scope():
            if await embedding.engrams_lacking(principal):
                raise scale.PilotError("Incomplete embeddings; no measurement")
        embedding_seconds = time.perf_counter() - started
        report = await measure(principal, world, questions, state, args.output)
        report.update(
            engrams=len(state["live"]),
            sessions=len(world["sessions"]),
            facts=len(world["facts"]),
            write_seconds=state["seconds"],
            embedding_seconds=embedding_seconds,
            body_chars=sum(len(e["body"]) for e in state["live"].values()),
            max_body_chars=max(len(e["body"]) for e in state["live"].values()),
            language_model_calls=0,
            reranker="Not eligible below 1000; no equivalence claim",
        )
        scale.write(args.output / "ledger.json", world["facts"])
        scale.write(args.output / "questions.json", questions)
        scale.write(args.output / "report.json", report)
        print(
            f"Pilot complete: {report['engrams']} engrams, {len(questions)} questions; no model judge."
        )
    finally:
        await DB.close_connection_pool()
