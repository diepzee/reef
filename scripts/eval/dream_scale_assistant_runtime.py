"""Local-only product adapters and exports for the actual-assistant pilot."""

import argparse
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median, quantiles
from typing import Any
from uuid import UUID

import dream_scale as scale
from dream_scale_runtime import measure, owner, prepare, session_clock, snapshot

from reef import embedding, engrams, filetext, server, usage
from reef.access import Principal, alias_map, arm
from reef.attachments import add_attachment
from reef.db import DB, transaction_scope
from reef.methods import capture, find, logs
from reef.models import Attachment, Engram, EngramAccess, Revision


class DiskStore:
    """Store only this fictional profile's uploaded bytes in its output folder.

    :param root: local artifact directory
    """

    def __init__(self, root: Path):
        self.root = (root / "objects").resolve()

    def path(self, key: str) -> Path:
        """Reject keys outside the local object directory.

        :param key: product-generated object key
        :returns: contained filesystem path
        """
        result = (self.root / key).resolve()
        if not result.is_relative_to(self.root):
            raise scale.PilotError("Invalid object key")
        return result

    async def put(self, key: str, data: bytes, mime: str) -> None:
        """Write fictional uploaded bytes.

        :param key: object key
        :param data: bytes
        :param mime: product-validated media type
        """
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def get(self, key: str) -> bytes:
        """Read uploaded bytes.

        :param key: object key
        :returns: bytes
        """
        return self.path(key).read_bytes()

    async def delete(self, key: str) -> None:
        """Remove a local object through the product's deletion interface.

        :param key: object key
        """
        self.path(key).unlink(missing_ok=True)

    async def signed_url(
        self, key: str, expires_in: int, *, mime: str = "", filename: str = ""
    ) -> str:
        """Return a local artifact URI, never a production signed URL.

        :param key: object key
        :param expires_in: unused local lifetime
        :param mime: media type
        :param filename: supplied file name
        :returns: local URI
        """
        return self.path(key).as_uri()


async def ready(principal: Principal, output: Path) -> None:
    """Drain this person's file reading and embedding work synchronously.

    :param principal: fictional owner
    :param output: artifact directory
    :raises ValueError: when product vectors remain unavailable
    """
    async with transaction_scope():
        await arm(principal)
        files = await Attachment.objects()
    for file in files:
        if not file.text_status or file.text_status == "waiting":
            async with transaction_scope():
                await filetext.read_file(principal, file.id, store=DiskStore(output))
    embedder = embedding.get_embedder()
    async with transaction_scope():
        await arm(principal)
        ids = [r["id"] for r in await Engram.select(Engram.id)]
        fids = [r["id"] for r in await Attachment.select(Attachment.id)]
    for identifier in ids:
        async with transaction_scope():
            await embedding.embed_engram(principal, identifier, embedder)
    for identifier in fids:
        async with transaction_scope():
            await embedding.embed_file(principal, identifier, embedder)
    async with transaction_scope():
        if await embedding.engrams_lacking(principal) or await embedding.files_lacking(
            principal
        ):
            raise scale.PilotError("Incomplete product vectors")


async def upload(principal: Principal, output: Path, item: dict) -> list[dict]:
    """Upload the person's supplied files, without choosing assistant engram paths.

    :param principal: fictional owner
    :param output: local artifact directory
    :param item: frozen session
    :returns: real product file refs
    """
    results = []
    for file in item["files"]:
        attachment = await add_attachment(
            principal,
            "personal",
            file["body"].encode(),
            "text/markdown",
            filename=file["filename"],
            description=file["description"],
            store=DiskStore(output),
        )
        async with transaction_scope():
            await arm(principal)
            await Attachment.update(
                {
                    Attachment.created_at: datetime.fromisoformat(
                        item["date"] + "T11:00:00"
                    )
                }
            ).where(Attachment.id == attachment.id)
        results.append(
            {
                "ref": f"personal/file/{attachment.object_key}",
                "filename": file["filename"],
            }
        )
    await ready(principal, output)
    return results


def serve(args: argparse.Namespace) -> None:
    """Expose the unchanged product tools with a fictional identity and clock.

    :param args: explicit profile directory, database, date and session
    """
    identity = scale.read(args.output / "identity.json")
    principal = Principal(person_id=UUID(identity["id"]), email=identity["email"])
    stamp = datetime.fromisoformat(
        args.date if "T" in args.date else args.date + "T12:00:00"
    )

    async def current() -> Principal:
        """Return only the dedicated fictional principal.

        :returns: principal
        """
        return principal

    server.current_principal = current
    server.current_session_id = usage.current_session_id = lambda: args.session
    engrams._now = lambda: stamp
    capture.datetime = session_clock(stamp)
    usage._ACTIVATION_SQL = usage._ACTIVATION_SQL.replace(
        "LOCALTIMESTAMP", f"TIMESTAMP '{stamp.isoformat()}'"
    )
    capture.S3ObjectStore = find.S3ObjectStore = lambda: DiskStore(args.output)
    original_record = usage.record

    async def record(who: Principal, identifier: UUID, via: Any) -> None:
        """Keep the product use event, with the simulated session timestamp.

        :param who: caller
        :param identifier: engram
        :param via: product use kind
        """
        await original_record(who, identifier, via)
        await EngramAccess.update({EngramAccess.accessed_at: stamp}).where(
            EngramAccess.person_id == who.person_id,
            EngramAccess.session_id == args.session,
        )

    usage.record = record
    original_question = embedding.embed_question

    async def checked_question(text: str) -> tuple[str, list[float]]:
        """Refuse word-only fallback in the pilot.

        :param text: product query
        :returns: successful product embedding
        """
        result = await original_question(text)
        if result is None:
            scale.write(
                args.output / "service-failure.json",
                {"session": args.session, "code": "query_embedding_failed"},
            )
            raise scale.PilotError("Query embedding failed")
        return result

    embedding.embed_question = checked_question
    original_run = server._run
    call_number = 0

    async def call(method: Any, reason: str, *pos: Any, **kw: Any) -> Any:
        """Wait for the product background work before the next tool call.

        :param method: real product method
        :param reason: assistant reason
        :param pos: unchanged positional arguments
        :param kw: unchanged keyword arguments
        :returns: unchanged method result
        """
        nonlocal call_number
        result = await original_run(method, reason, *pos, **kw)
        try:
            await ready(principal, args.output)
        except Exception as error:
            scale.write(
                args.output / "service-failure.json",
                {
                    "session": args.session,
                    "code": "background_work_failed",
                    "class": type(error).__name__,
                },
            )
            raise
        if getattr(args, "trace_snapshots", False):
            call_number += 1
            scale.write(
                args.output
                / "tool-snapshots"
                / args.session
                / f"{call_number:03}.json",
                await snapshot(principal),
            )
        return result

    server._run = call
    server.mcp.run(transport="stdio")


def distribution(values: list[int]) -> dict:
    """Describe a population with inclusive quantiles.

    :param values: observed lengths or revision counts
    :returns: count, median, p75, p90 and maximum
    """
    cuts = (
        quantiles(values, n=100, method="inclusive")
        if len(values) > 1
        else [values[0] if values else 0] * 99
    )
    return {
        "n": len(values),
        "median": median(values) if values else 0,
        "p75": cuts[74],
        "p90": cuts[89],
        "max": max(values, default=0),
    }


async def export(principal: Principal, output: Path) -> None:
    """Export live text, history, file pages and shape without using retrieval.

    :param principal: isolated owner
    :param output: readable artifact directory
    """
    live = await snapshot(principal)
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        rows = await Engram.objects()
        revisions = await Revision.objects().order_by(Revision.created_at)
        attachments = await Attachment.objects()
        pages = await filetext.stored_pages([a.id for a in attachments])
        access = await EngramAccess.select(EngramAccess.via, EngramAccess.accessed_at)
    by_id = {e.id: e for e in rows}
    history = [
        {
            "ref": f"{aliases[by_id[r.engram_id].space_id]}/{r.path}",
            "body": r.body,
            "title": r.title,
            "date": r.created_at.isoformat(),
        }
        for r in revisions
        if r.engram_id in by_id
    ]
    files = {
        f"{aliases[a.space_id]}/file/{a.object_key}#page={p.number}": {
            "title": a.filename,
            "body": p.text,
            "version": 1,
            "kind": "file",
        }
        for a in attachments
        for p in pages[a.id]
    }
    scale.write(output / "snapshot.json", live)
    scale.write(output / "history.json", history)
    scale.write(output / "file-pages.json", files)
    for ref, content in live.items():
        path = output / "engrams" / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {content['title']}\n\n" + content["body"] + "\n")
    for i, (ref, content) in enumerate(files.items()):
        path = output / "files" / f"{i + 1:03}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {content['title']}\n\nRef: {ref}\n\n{content['body']}\n")
    lengths = [len(e.body) for e in rows]
    links = [len(re.findall(r"\[\[[^\]]+\]\]", e.body)) for e in rows]
    revisions_per = Counter(r.engram_id for r in revisions)
    folders = Counter(e.path.rsplit("/", 1)[0] for e in rows if "/" in e.path)
    sessions = [
        scale.read(p) for p in sorted((output / "sessions").glob("session-??.json"))
    ]
    tools = Counter(t["tool"] for s in sessions for t in s["tool_calls"])
    shape = {
        "engrams": len(rows),
        "files": len(attachments),
        "file_pages": len(files),
        "length": distribution(lengths),
        "above_6000": sum(n > 6000 for n in lengths),
        "above_24000": sum(n > 24000 for n in lengths),
        "revisions": distribution([revisions_per[e.id] for e in rows]),
        "linked": sum(n > 0 for n in links),
        "links": sum(links),
        "top_level": sum("/" not in e.path for e in rows),
        "folder_sizes": dict(folders),
        "path_depth": distribution([e.path.count("/") for e in rows]),
        "tagged": sum(bool(e.tags) for e in rows),
        "logs": sum(logs._is_log(e) for e in rows),
        "inboxes": sum(e.path == "inbox.md" for e in rows),
        "creation_weeks": len({e.created_at.isocalendar()[:2] for e in rows}),
        "content_creation_weeks": len(
            {
                e.created_at.isocalendar()[:2]
                for e in rows
                if e.path != "meta/persona.md"
            }
        ),
        "automatic_persona_stubs": sum(
            e.path == "meta/persona.md" and e.version == 1 for e in rows
        ),
        "sessions": len(sessions),
        "seconds": sum(s["seconds"] for s in sessions),
        "tools": dict(tools),
        "usage": dict(Counter(r["via"] for r in access)),
    }
    scale.write(output / "shape.json", shape)
    world = scale.read(scale.ROOT / "eval/dream/scale/pilot.json")
    scale.write(output / "ledger.json", world["facts"])
    questions = scale.read(scale.ROOT / "eval/dream/scale/questions-dev.json")
    for question in questions:
        question["space"] = None
    scale.write(output / "questions.json", questions)
    (output / "README.md").write_text(
        "# Fictional assistant-written pilot\n\nRead `engrams/` for the live engrams and `files/` for supplied file pages. "
        "`sessions/` records actual tool calls, results and answers; `inputs/` records the person's messages. "
        "`history.json` holds previous engram text; `shape.json` describes the observed shape. "
        "The ledger and source review are separate from what the assistant saw.\n"
    )


async def finish(args: argparse.Namespace) -> None:
    """Export or measure only after reviewed source bindings exist.

    :param args: local output and action
    """
    if not args.output.resolve().is_relative_to(scale.ROOT):
        raise scale.PilotError("Keep artifacts inside this worktree")
    if args.action == "measure" and (args.output / "measures.json").exists():
        raise scale.PilotError("Keep the completed measurement")
    if args.action == "measure" and any(
        (args.output / name).exists()
        for name in ("failure.json", "service-failure.json")
    ):
        raise scale.PilotError("A failed session must be resolved before measurement")
    args.output.mkdir(parents=True, exist_ok=True)
    await prepare(args.output)
    try:
        principal = await owner(args.output)
        await export(principal, args.output)
        if args.action == "measure":
            world = scale.read(scale.ROOT / "eval/dream/scale/pilot.json")
            questions = scale.read(scale.ROOT / "eval/dream/scale/questions-dev.json")
            evidence = scale.read(args.output / "evidence.json")
            all_sources = {
                **scale.read(args.output / "snapshot.json"),
                **scale.read(args.output / "file-pages.json"),
            }
            review = scale.read(args.output / "source-review.json")
            if review.get("sources_hash") != scale.digest(
                all_sources
            ) or not review.get("reviewed"):
                raise scale.PilotError(
                    "Review source bindings before measuring retrieval"
                )
            if set(evidence) != {f["id"] for f in world["facts"]}:
                raise scale.PilotError(
                    "Every ledger fact needs a recorded or missing status"
                )
            if (args.output / "measures.json").exists():
                raise scale.PilotError("Keep the completed measurement")
            for bindings in evidence.values():
                for b in bindings:
                    source = all_sources.get(b["ref"])
                    if (
                        not source
                        or b["version"] != source["version"]
                        or b["quote"] not in source["body"]
                    ):
                        raise scale.PilotError(
                            "Binding quote or version no longer exists"
                        )
            for q in questions:
                q["space"] = None
            report = await measure(
                principal,
                world,
                questions,
                {
                    "evidence": evidence,
                    "live": scale.read(args.output / "snapshot.json"),
                },
                args.output,
            )
            for row, q in zip(report["questions"], questions):
                row["unrecorded_required"] = [
                    f for f in q["fact_ids"] if not evidence[f]
                ]
                row["answerable_from_memory"] = not row["unrecorded_required"]
            scale.write(args.output / "measures.json", report)
    finally:
        await DB.close_connection_pool()
