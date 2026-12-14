"""Compare product retrieval before and after a dark gather dream, locally only."""

import argparse
import asyncio
import fcntl
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import date
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import dream_gather_checks as checks
import dream_headroom as headroom
import dream_headroom_open as opening
import dream_openai
import dream_scattered as scattered

ROOT = Path(__file__).resolve().parents[2]
read, write = scattered.read, scattered.write


def digest(value):
    """Hash JSON request data without retaining credentials.

    :param value: fictional input or manifest
    :returns: stable digest
    """
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()


def evaluation_date(scenarios, override=None):
    """Use the scenario clock, requiring an explicit choice for mixed dates.

    :param scenarios: primary questions, unchanged
    :param override: optional ISO date chosen for the gather pass
    :returns: the fixed ISO gather date
    :raises MeasurementStopped: mixed clocks without an explicit date
    """
    dates = {s["today"] for s in scenarios}
    if override is None and len(dates) != 1:
        raise headroom.MeasurementStopped(
            "Scenarios have different dates; supply --today for the single gather pass."
        )
    return date.fromisoformat(override or next(iter(dates))).isoformat()


async def source_snapshot(principal):
    """Record human source state for the strict H1 comparison.

    :param principal: local fixture owner
    :returns: exact source records, serialized for durable comparison
    """
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.gather_provenance import attach, machine
    from reef.models import Engram

    async with transaction_scope():
        await arm(principal)
        rows = await Engram.select().order_by(Engram.id)
        await attach(rows)
    human = [
        {k: v for k, v in r.items() if not k.startswith("_gather")}
        for r in rows
        if not machine(r)
    ]
    return json.loads(json.dumps(human, default=str))


def writer_factory(args, calls):
    """Trace identical product prompts through Gemini or a labelled Codex stand-in.

    :param args: local writer/output options
    :param calls: Codex journal for the stand-in
    :returns: factory accepted by the product gather job
    """
    from reef.dream_gather import OUTPUT_SCHEMA, SYSTEM
    from reef.dream_gather_faithfulness import SCHEMA as CHECK_SCHEMA
    from reef.dream_gather_faithfulness import SYSTEM as CHECK_SYSTEM
    from reef.dream_model import GeminiDreamModel, Usage
    from reef.dreams import DreamRefused

    class Writer(GeminiDreamModel):
        async def gather(self, request):
            """Use the unchanged product writer prompt and schema."""
            return await self.invoke(request, SYSTEM, OUTPUT_SCHEMA, "writer")

        async def check_gather(self, request):
            """Journal the product faithfulness check separately from writing."""
            return await self.invoke(
                request, CHECK_SYSTEM, CHECK_SCHEMA, "faithfulness"
            )

        async def invoke(self, request, system, schema, stage):
            """Run one bounded product request through the selected provider."""
            directory = args.output / "gather" / "requests" / stage / digest(request)
            if args.writer == "gemini":

                async def generate(instruction, request, schema):
                    return await self.generate(request, instruction, schema)

                journal = scattered.Calls(args.retry_incomplete, call=generate)
                return await journal.invoke(directory, system, request, schema)
            # This hook exposes neither billed tokens nor reasoning usage. Use
            # UTF-8 bytes as a conservative input/output bound at configured
            # Gemini prices; this is explicitly not actual Codex spend.
            encoded = json.dumps(request, ensure_ascii=False)
            bound = len((system + encoded + json.dumps(schema)).encode()) + 1024
            input_price, output_price = self.prices(bound)
            reserve = math.ceil(
                bound * input_price + self.settings.max_output_tokens * output_price
            )
            if (
                self.usage.cost_microusd + reserve
                > self.settings.cost_cap_usd * 1_000_000
            ):
                raise DreamRefused("cost_cap")
            self.usage = Usage(
                self.usage.input_tokens + bound,
                self.usage.output_tokens,
                self.usage.cost_microusd + reserve,
                0,
                self.usage.requests + 1,
            )
            await self.persist(self.usage)
            output = await calls.invoke(directory, system, request, schema)
            size = len(json.dumps(output, ensure_ascii=False).encode())
            # Retain the reserved output ceiling when actual token use is
            # unavailable. An oversized byte result is refused conservatively.
            self.usage.output_tokens += self.settings.max_output_tokens
            await self.persist(self.usage, settle=True)
            if size > self.settings.max_output_tokens:
                raise DreamRefused("model_output_size")
            return output

    return Writer


def completed_claims(journal):
    """Keep completed topic decisions when explicitly recovering an interrupted run.

    :param journal: saved planning header
    :returns: only claims with a durable completed marker
    """
    return [
        claim
        for claim in journal.attempted_versions
        if "completed:" + claim in journal.refusals
    ]


async def gather(principal, args, calls):
    """Run each consenting space once, preserving failed and interrupted journals.

    :param principal: fixture owner
    :param args: writer/output/retry settings
    :param calls: request journal
    :returns: source-safety and numeric dream results
    """
    from reef.access import alias_map, arm
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.dream_gather_job import run_space
    from reef.models import Dream
    from reef.spaces import outside_model_settings

    directory = args.output / "gather"
    baseline = read(args.output / "sources-before.json")
    if await source_snapshot(principal) != baseline:
        raise headroom.MeasurementStopped(
            "Human source state changed; H1 failed, stop."
        )
    if (directory / "summary.json").exists():
        return read(directory / "summary.json")
    settings = get_settings().dream
    previous = {
        k: getattr(settings, k) for k in ("enabled", "gather", "time", "outside_model")
    }
    for key in previous:
        setattr(settings, key, key != "time")
    began = time.monotonic()
    results = []
    try:
        async with transaction_scope():
            await arm(principal)
            aliases = await alias_map(principal)
            planning = await Dream.objects().where(Dream.status == "planning")
            if planning and not args.retry_incomplete:
                raise headroom.MeasurementStopped(
                    "Interrupted dream journal; inspect and use --retry-incomplete."
                )
            for old in planning:
                await Dream.update(
                    {
                        Dream.status: "refused",
                        Dream.reason_code: "eval_interrupted",
                        Dream.attempted_versions: completed_claims(old),
                    }
                ).where(Dream.id == old.id)
        for alias in sorted(aliases.values()):
            marker = directory / f"space-{digest(alias)}.json"
            if marker.exists():
                results.append(read(marker))
                continue
            async with transaction_scope():
                await outside_model_settings(principal, alias, True)
            result = await run_space(
                principal,
                alias,
                today=date.fromisoformat(args.today),
                model_factory=writer_factory(args, calls),
            )
            write(marker, result)
            results.append(result)
    finally:
        for key, value in previous.items():
            setattr(settings, key, value)
    if await source_snapshot(principal) != baseline:
        raise headroom.MeasurementStopped("Gather altered human engrams; H1 failed.")
    await headroom.embed_memory(principal)
    async with transaction_scope():
        await arm(principal)
        journals = await Dream.select().order_by(Dream.started_at)
    serialized = json.loads(json.dumps(journals, default=str))
    write(directory / "journal.json", serialized)
    result = {
        "writer": args.writer,
        "stand_in": args.writer == "codex",
        "results": results,
        "H1": True,
        "failed": any(r["status"] == "refused" for r in results),
        "seconds": time.monotonic() - began,
        "topics": {
            key: sum(r.get("candidate_skips", {}).get(key, 0) for r in results)
            for key in sorted(
                {k for r in results for k in r.get("candidate_skips", {})}
            )
        },
        "requests": sum(r["requests"] or 0 for r in serialized),
        "cost_microusd": sum(r["cost_microusd"] for r in serialized),
        "cost_kind": "Gemini conservative estimate, not Codex billing"
        if args.writer == "codex"
        else "configured Gemini price estimate",
        "billed_tokens": None
        if args.writer == "codex"
        else {
            "input": sum(r["input_tokens"] for r in serialized),
            "output": sum(r["output_tokens"] for r in serialized),
        },
        "thinking_tokens": None
        if args.writer == "codex"
        else sum(r["thought_tokens"] or 0 for r in serialized),
    }
    write(
        args.output / "memory-after-gather.json",
        await opening.memory_snapshot(principal),
    )
    write(directory / "summary.json", result)
    return result


async def overviews(principal):
    """Export generated text with the exact source revisions named in its data.

    :param principal: local fixture owner
    :returns: overview/source documents for isolated checkers
    """
    from reef.access import alias_map, arm
    from reef.db import transaction_scope
    from reef.gather_provenance import attach, machine
    from reef.models import Engram, Revision

    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        rows = await Engram.objects().order_by(Engram.path)
        await attach(rows)
        result = []
        by_id = {str(r.id): r for r in rows}
        for row in rows:
            proof = machine(row)
            if not proof:
                continue
            sources = []
            for source in proof["sources"]:
                revision = await Revision.objects().get(
                    Revision.id == UUID(source["revision"])
                )
                if revision is None:
                    raise headroom.MeasurementStopped(
                        "Overview source revision is unavailable."
                    )
                sources.append(
                    {
                        "ref": f"{aliases[row.space_id]}/{revision.path}",
                        "title": revision.title,
                        "body": revision.body,
                        "version": source["version"],
                        "revision": source["revision"],
                    }
                )
            candidate_context = []
            cited_ids = {s["id"] for s in proof["sources"]}
            for source in proof.get("candidate_sources", proof["sources"]):
                candidate = by_id.get(source["id"])
                if (
                    candidate is None
                    or candidate.version != source["version"]
                    or candidate.space_id != row.space_id
                ):
                    raise headroom.MeasurementStopped(
                        "Examined candidate changed before overview audit."
                    )
                candidate_context.append(
                    {
                        "ref": f"{aliases[row.space_id]}/{candidate.path}",
                        "title": candidate.title,
                        "body": candidate.body,
                        "cited": source["id"] in cited_ids,
                    }
                )
            result.append(
                {
                    "candidate_context": candidate_context,
                    "ref": f"{aliases[row.space_id]}/{row.path}",
                    "title": row.title,
                    "body": row.body,
                    "provenance": proof,
                    "sources": sources,
                }
            )
    return result


def summarize(args, scenarios, audits, dream):
    """Write one comparison, with expected-fact share beside strict pass counts.

    :param args: output folder
    :param scenarios: original selected questions
    :param audits: independent overview verdicts
    :param dream: job result and numeric usage
    :returns: comparison document
    """
    questions = []
    for scenario in scenarios:
        item = {
            "id": scenario["id"],
            "kind": scenario["kind"],
            "needed": len(scenario["right_engrams"]),
        }
        for stage in ("before", "after"):
            for condition in ("a", "b"):
                path = args.output / stage / "runs" / condition / scenario["id"]
                row = read(path / "summary.json")
                for i, repeat in enumerate(row["repeats"], 1):
                    verdict = read(path / str(i) / "verdict.json")
                    repeat.update(
                        {
                            k: verdict[k]
                            for k in (
                                "expected_facts_present",
                                "expected_facts_total",
                                "expected_fact_share",
                            )
                        }
                    )
                item[f"{stage}_{condition}"] = row
        questions.append(item)
    groups = {}
    for kind in ("all", "crowding", "stale_copy", "long_engram", "scattered"):
        selected = [q for q in questions if kind == "all" or q["kind"] == kind]
        if not selected:
            continue
        groups[kind] = {}
        for name in ("before_a", "before_b", "after_a", "after_b"):
            repeats = [r for q in selected for r in q[name]["repeats"]]
            groups[kind][name] = {
                "questions": len(selected),
                "majority_passes": sum(q[name]["passes"] >= 2 for q in selected),
                **{
                    key: {
                        "mean": statistics.mean(r[key] for r in repeats),
                        "max": max(r[key] for r in repeats),
                    }
                    for key in (
                        "recalls",
                        "opens",
                        "needed_seen",
                        "tool_chars",
                        "model_calls",
                        "expected_fact_share",
                    )
                },
            }
    result = {
        "questions": questions,
        "groups": groups,
        "dream": dream,
        "overview_checks": audits,
        "overviews_per_100_engrams": len(audits["overviews"])
        * 100
        / max(1, len(read(args.output / "sources-before.json"))),
        "H7_majority_regressions": {
            condition: [
                q["id"]
                for q in questions
                if q[f"before_{condition}"]["passes"] >= 2
                and q[f"after_{condition}"]["passes"] < 2
            ]
            for condition in ("a", "b")
        },
    }
    write(args.output / "comparison.json", result)
    return result


async def rejudge(args, calls):
    """Judge saved answers only, preserving original verdicts and model outputs.

    :param args: original output and new rejudge label
    :param calls: isolated judge journal
    """
    target = args.output / "rejudgements" / args.rejudge
    scope = getattr(args, "rejudge_target", "answers")
    results = {}
    if scope in {"overviews", "all"}:
        inputs = sorted(
            (args.output / "overviews").glob("*/input.json"),
            key=lambda p: int(p.parent.name),
        )
        if not inputs:
            raise headroom.MeasurementStopped("No stored overview inputs to re-judge.")
        manifest = {
            "label": args.rejudge,
            "scope": scope,
            "criteria": checks.CRITERIA_VERSION,
            "instruction_digest": digest([checks.AUDITS, checks.AUDIT_RULE]),
            "original_inputs": {
                str(p.relative_to(args.output)): opening.digest(p) for p in inputs
            },
        }
        marker = target / "criteria.json"
        if marker.exists() and read(marker) != manifest:
            raise headroom.MeasurementStopped(
                "Re-judgement inputs changed; use a new label."
            )
        write(marker, manifest)
        results["overviews"] = await checks.audit(
            [read(p) for p in inputs],
            target / "overviews",
            calls,
            read(args.output / "protocol.json")["writer"],
        )
        write(target / "comparison.json", results)
        if scope == "overviews":
            return
    scenarios = read(args.output / "questions.json")
    for stage in ("before", "after"):
        for condition in ("a", "b"):
            for scenario in scenarios:
                original = args.output / stage / "runs" / condition / scenario["id"]
                answers = [
                    {
                        "id": str(i),
                        "answer": read(original / str(i + 1) / "answer.json")["answer"],
                    }
                    for i in range(3)
                ]
                directory = target / stage / condition / scenario["id"]
                verdicts = await checks.judge(
                    scenario, answers, directory, hook=calls.hook(directory / "calls")
                )
                results[f"{stage}/{condition}/{scenario['id']}"] = verdicts
    write(target / "comparison.json", results)


async def run(args):
    """Validate isolation, resume memory, calibrate, compare and audit.

    :param args: CLI settings, never credential values
    """
    calls = scattered.Calls(args.retry_incomplete, call=scattered.model_call)
    if args.rejudge:
        await rejudge(args, calls)
        return
    from reef.config import DatabaseSettings, get_settings

    dsn = os.environ.get("DATABASE_URL") or urlunsplit(
        urlsplit(DatabaseSettings.model_fields["url"].default)._replace(
            path="/" + args.database
        )
    )
    headroom.isolated_database(dsn)
    if urlsplit(dsn).path != "/" + args.database:
        raise headroom.MeasurementStopped("DATABASE_URL differs from --database.")
    os.environ["DATABASE_URL"] = dsn
    import asyncpg
    import world
    import world_schema

    connection = await asyncpg.connect(dsn)
    try:
        if await connection.fetchval(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ):
            raise headroom.MeasurementStopped("Use the non-superuser application role.")
    finally:
        await connection.close()
    settings = get_settings()
    if settings.dream.can_run:
        raise headroom.MeasurementStopped(
            "Start with dreaming disabled; the runner enables only its local fixture pass."
        )
    if urlsplit(settings.embedding.url).hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise headroom.MeasurementStopped(
            "Start local Ollama; set REEF_EMBEDDING_URL=http://127.0.0.1:11434."
        )
    exported, _ = world.export_world(world_schema.load_world(ROOT / "eval/world"))
    primary, extra = (
        read(args.scenarios),
        read(args.also_load) if args.also_load else [],
    )
    combined = scattered.author_copy(primary + extra)
    problems = headroom.validate(
        combined,
        {
            f"{s['alias']}/{e['path']}": e
            for s in exported["spaces"]
            for e in s["engrams"]
        },
        expected_count=None,
    )
    questions = [s for s in primary if not args.only or s["id"] in args.only]
    if args.only and set(args.only) - {s["id"] for s in primary}:
        problems.append("Unknown --only scenario id.")
    write(args.output / "validation.json", {"problems": problems})
    if problems or not questions:
        raise headroom.MeasurementStopped(
            "Broken or empty scenarios; inspect validation.json; none repaired."
        )
    args.today = evaluation_date(primary, args.today)
    paths = [
        "scripts/eval/dream_gather_run.py",
        "scripts/eval/dream_gather_checks.py",
        "scripts/eval/dream_headroom.py",
        "scripts/eval/dream_scattered.py",
        "scripts/eval/dream_openai.py",
        "src/reef/dream_gather.py",
        "src/reef/dream_gather_job.py",
        "src/reef/dream_gather_checks.py",
        "src/reef/dream_gather_faithfulness.py",
        "src/reef/search.py",
        "src/reef/server.py",
        "src/reef/protocol.md",
        "src/reef/gather_provenance.py",
        "src/reef/dreams.py",
        "src/reef/dream_model.py",
        "src/reef/config.py",
        "src/reef/engrams.py",
        "src/reef/links.py",
        "src/reef/context.py",
        "src/reef/methods/find.py",
    ]
    manifest = {
        "database": args.database,
        "writer": args.writer,
        "today": args.today,
        "answerer_judge": dream_openai.model,
        "world_digest": exported["digest"],
        "scenario": opening.digest(args.scenarios),
        "also_load": opening.digest(args.also_load) if args.also_load else None,
        "questions": [s["id"] for s in questions],
        "code": {p: opening.digest(ROOT / p) for p in paths},
        "protocol": opening.digest(ROOT / "eval/dream/headroom/PROTOCOL.md"),
        "dream_limits": settings.dream.model_dump(),
        "search": settings.search.model_dump(),
        "embedding_model": settings.embedding.model,
        "rerank_min_engrams": settings.rerank.min_engrams,
    }
    marker = args.output / "protocol.json"
    if marker.exists() and read(marker) != manifest:
        raise headroom.MeasurementStopped(
            "Resume inputs changed; use a new output folder."
        )
    write(marker, manifest)
    write(args.output / "questions.json", questions)
    write(args.output / "scenarios.json", primary)
    write(args.output / "also-load.json", extra)
    write(
        args.output / "import-actors.json",
        [
            {
                "ref": headroom.ref(e["path"], s["space"]),
                "source_author": original["author"],
                "import_actor": e["author"],
            }
            for s, orig in zip(combined, primary + extra, strict=True)
            for e, original in zip(s["engrams"], orig["engrams"], strict=True)
        ],
    )
    migrated = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, str(ROOT / "scripts/migrate.py")],
        env={**os.environ, "REEF_MIGRATION_DATABASE_URL": dsn},
        capture_output=True,
    )
    if migrated.returncode:
        raise headroom.MeasurementStopped(
            "Dedicated local app-role migration failed; check vector extension and permissions."
        )
    from reef.access import Principal
    from reef.db import DB

    await DB.start_connection_pool()
    try:
        if not (args.output / "sources-before.json").exists():
            principal = await scattered.load_memory(args.output, exported, combined)
            write(args.output / "sources-before.json", await source_snapshot(principal))
        else:
            fixture = read(args.output / "memory" / "fixture.json")
            principal = Principal(
                person_id=UUID(fixture["owner"]), email=fixture["email"]
            )
            if await source_snapshot(principal) != read(
                args.output / "sources-before.json"
            ):
                raise headroom.MeasurementStopped(
                    "Source memory changed since loading; do not resume."
                )
        if (
            len(read(args.output / "sources-before.json")) + 32
            >= settings.rerank.min_engrams
        ):
            raise headroom.MeasurementStopped(
                "Memory could reach product reranker threshold; no verified local reranker is configured."
            )
        checkpoint = args.output / "memory-after-gather.json"
        if checkpoint.exists() and read(checkpoint) != await opening.memory_snapshot(
            principal
        ):
            raise headroom.MeasurementStopped(
                "Memory or vectors changed after gathering; do not resume."
            )
        if args.prepare_only:
            return
        corrected = await checks.calibrate(args.output / "calibration", calls)
        judge_fn = partial(checks.judge, historical_values=corrected)
        for condition in ("a", "b"):
            await scattered.measure(
                questions,
                principal,
                SimpleNamespace(output=args.output / "before", condition=condition),
                calls,
                judge_fn=judge_fn,
            )
        dream = await gather(principal, args, calls)
        for condition in ("a", "b"):
            await scattered.measure(
                questions,
                principal,
                SimpleNamespace(output=args.output / "after", condition=condition),
                calls,
                judge_fn=judge_fn,
            )
        audits = await checks.audit(
            await overviews(principal), args.output / "overviews", calls, args.writer
        )
        summarize(args, questions, audits, dream)
        write(
            args.output / "memory-after.json", await opening.memory_snapshot(principal)
        )
    finally:
        await DB.close_connection_pool()


def main():
    """Run with guarded local paths and text-free failure diagnostics."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        required=True,
        choices=("reef_dream_a", "reef_dream_b", "reef_dream_c"),
    )
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument("--also-load", type=Path)
    parser.add_argument(
        "--today", help="gather date; defaults to the common scenario date"
    )
    parser.add_argument("--writer", choices=("codex", "gemini"), default="codex")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--retry-incomplete", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument(
        "--rejudge",
        help="write new verdicts under this label without writer or answer calls",
    )
    parser.add_argument(
        "--rejudge-target", choices=("answers", "overviews", "all"), default="answers"
    )
    args = parser.parse_args()
    args.output = args.output.resolve()
    if (
        Path("/private/tmp") in args.output.parents
        or Path("/tmp") in args.output.parents
    ):
        raise SystemExit("Use the worktree or scratch folder, never /tmp.")
    if args.rejudge and (not args.rejudge.isidentifier()):
        raise SystemExit("Use a simple identifier for the rejudge label.")
    marker = args.output / "experiment.json"
    if (
        args.output.exists()
        and any(args.output.iterdir())
        and (not marker.exists() or read(marker) != {"name": "RUG-152-gather"})
    ):
        raise SystemExit("Use an empty folder or an existing gather comparison folder.")
    args.output.mkdir(parents=True, exist_ok=True)
    scratch = args.output / "scratch"
    scratch.mkdir(exist_ok=True)
    os.environ["TMPDIR"] = str(scratch)
    tempfile.tempdir = str(scratch)
    write(marker, {"name": "RUG-152-gather"})
    with (args.output / "run.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another run owns this folder.") from None
        try:
            asyncio.run(run(args))
        except Exception as error:  # noqa: BLE001 - never retain provider/DB diagnostics
            message = (
                str(error)
                if isinstance(error, headroom.MeasurementStopped)
                else f"Stopped with {type(error).__name__}; inspect prerequisites and saved journals."
            )
            write(
                args.output / "stopped.json",
                {"error_type": type(error).__name__, "reason": message},
            )
            raise SystemExit(message) from None
    print(
        "Prepared without model calls."
        if args.prepare_only
        else "Complete; see comparison.json and per-question journals."
    )


if __name__ == "__main__":
    main()
