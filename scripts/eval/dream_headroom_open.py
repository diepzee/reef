"""Measure the frozen open/ten controls on an existing stage 0 memory.

No world is reloaded and no stored embedding is rebuilt. The earlier link
controls are rolled back temporarily, inside a transaction which itself rolls
back before any answerer call. Original results are read, never overwritten.
"""

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import dream_headroom as headroom
import dream_openai

CONDITIONS = ("control_c", "control_d", "control_e")
# Identical to the existing hook, checked against its actual call in tests.
ANSWER_INSTRUCTION = "Answer the question using only the supplied passages and today's date. Say when memory does not establish an outcome."


def digest(path: Path) -> str:
    """Hash an artifact without changing it.

    :param path: local artifact
    :returns: SHA-256 hex digest
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(directory: Path) -> dict:
    """Fingerprint every original artifact, including answer and judge inputs.

    :param directory: completed run directory
    :returns: relative paths and content digests
    """
    return {
        str(p.relative_to(directory)): digest(p)
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


def prompt_characters(request: dict) -> int:
    """Count the actual answer prompt, excluding fixed CLI/schema overhead.

    :param request: exactly the saved question/date/passages input
    :returns: Unicode character count, not a token estimate
    """
    return len(dream_openai._prompt(ANSWER_INSTRUCTION, request))


async def opened(caller, hits: list[dict], output: Path) -> list[dict]:
    """Replace only engram passages with complete bodies from product open.

    :param caller: the same fictional owner as recall
    :param hits: ordered, untouched product recall results
    :param output: raw product open artifact
    :returns: copied results with complete engram passages
    """
    from reef.methods.find import open as product_open

    refs = [hit["ref"] for hit in hits if hit["kind"] == "engram"]
    records = await product_open(caller, "Stage 0 open control", refs)
    headroom.write(output, records)
    if len(records) != len(refs) or any(
        row.get("ref") != reference or not isinstance(row.get("body"), str)
        for row, reference in zip(records, refs, strict=True)
    ):
        raise headroom.MeasurementStopped("A selected engram could not be opened.")
    bodies = {row["ref"]: row["body"] for row in records}
    return [
        dict(hit, passage=bodies[hit["ref"]]) if hit["kind"] == "engram" else dict(hit)
        for hit in hits
    ]


async def memory_snapshot(principal) -> dict:
    """Fingerprint complete content, link and stored-vector rows under RLS.

    :param principal: fictional owner
    :returns: hashes that must match after temporary retrieval changes
    """
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.models import Attachment, Engram, EngramEmbedding, FileEmbedding, Link

    async with transaction_scope():
        await arm(principal)
        result = {}
        for table in (Attachment, Engram, EngramEmbedding, FileEmbedding, Link):
            rows = await table.select().order_by(table.id)
            result[table.__name__] = hashlib.sha256(
                json.dumps(rows, sort_keys=True, default=str).encode()
            ).hexdigest()
        return result


async def collect_open(scenarios, principal, baseline, original_targets, output):
    """Retrieve controls on the original graph and roll back all changes.

    :param scenarios: unchanged scenario list
    :param principal: original fictional owner
    :param baseline: saved original contexts
    :param original_targets: source UUIDs and their pre-control replaces paths
    :param output: new artifact directory
    :returns: old before/oracle plus newly collected c/d/e contexts
    """
    from reef import embedding
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.links import Resolver, sync_typed_links
    from reef.methods import Caller
    from reef.methods.find import recall
    from reef.models import Engram, LinkKind
    from reef.relations import Relations

    class RollbackRetrieval(Exception):
        """Exit the temporary graph without committing even usage records."""

    original_embed = embedding.embed_question

    async def checked_question(text):
        value = await original_embed(text)
        if value is None:
            raise headroom.MeasurementStopped(
                "Product query embedding failed; no keyword-only result accepted."
            )
        return value

    snapshot = await memory_snapshot(principal)
    contexts = {}
    embedding.embed_question = checked_question
    try:
        try:
            async with transaction_scope():
                await arm(principal)
                resolver = await Resolver.for_person(principal)
                for source, targets in original_targets.items():
                    engram = await Engram.objects().get(Engram.id == UUID(source))
                    if engram is None:
                        raise headroom.MeasurementStopped(
                            "An earlier link-control source is unavailable."
                        )
                    await sync_typed_links(
                        resolver,
                        engram.id,
                        engram.space_id,
                        Relations({LinkKind.SUPERSEDES: tuple(targets)}),
                    )
                caller = Caller(principal, "system", "headroom")
                for scenario in scenarios:
                    key = scenario["id"]
                    before = baseline[key]["before"]
                    fresh = await recall(
                        caller, "Stage 0 baseline verification", scenario["question"]
                    )
                    headroom.write(
                        output / "questions" / key / "baseline-verification.json", fresh
                    )
                    if fresh != before:
                        raise headroom.MeasurementStopped(
                            "Fresh default recall differs from the original baseline; no new answers measured."
                        )
                    ten = await recall(
                        caller,
                        "Stage 0 ten-result control",
                        scenario["question"],
                        limit=10,
                    )
                    contexts[key] = {
                        "before": before,
                        "oracle": baseline[key]["oracle"],
                        "control_c": await opened(
                            caller,
                            before,
                            output / "questions" / key / "open-five.json",
                        ),
                        "control_d": ten,
                        "control_e": await opened(
                            caller, ten, output / "questions" / key / "open-ten.json"
                        ),
                    }
                    headroom.write(
                        output / "questions" / key / "retrieval.json", contexts[key]
                    )
                raise RollbackRetrieval
        except RollbackRetrieval:
            pass
    finally:
        embedding.embed_question = original_embed
    if snapshot != await memory_snapshot(principal):
        raise headroom.MeasurementStopped(
            "Retrieval changed content, links or stored vectors."
        )
    headroom.write(
        output / "memory-verification.json",
        {"unchanged": True, "hashes": snapshot, "baseline_matches": len(scenarios)},
    )
    headroom.write(output / "contexts.json", contexts)
    return contexts


async def verify_memory(directory, scenarios):
    """Check the existing owner and content before any temporary graph change.

    :param directory: completed baseline run
    :param scenarios: unchanged scenarios
    :returns: owner and original targets for sources touched by control b
    """
    from reef.access import Principal, alias_map
    from reef.db import transaction_scope
    from reef.identity import person_by_email
    from reef.models import Engram
    from reef.protocol import PERSONA_PATH, PERSONA_STUB

    fixture = json.loads((directory / "fixture.json").read_text())
    identity = await person_by_email(fixture["email"])
    if identity is None or str(identity.person_id) != fixture["owner"]:
        raise headroom.MeasurementStopped(
            "The completed run belongs to another database."
        )
    principal = Principal(person_id=UUID(fixture["owner"]), email=identity.email)
    world = json.loads((directory / "world.json").read_text())
    expected = {
        f"{s['alias']}/{e['path']}": (e["title"], e["body"], list(e["tags"]))
        for s in world["spaces"]
        for e in s["engrams"]
    }
    targets = {
        f"{s['alias']}/{e['path']}": e["relations"].get("replaces", [])
        for s in world["spaces"]
        for e in s["engrams"]
    }
    for scenario in scenarios:
        for engram in scenario["engrams"]:
            path = headroom.ref(engram["path"], scenario["space"])
            expected[path] = (engram["title"], engram["body"], [])
            # The original loader supplied no typed relations for scenarios.
            targets[path] = []
    async with transaction_scope():
        aliases = await alias_map(principal)
        rows = await Engram.objects()
        paths = {str(e.id): f"{aliases[e.space_id]}/{e.path}" for e in rows}
        actual = {paths[str(e.id)]: (e.title, e.body, list(e.tags)) for e in rows}
    persona = actual.pop("personal/" + PERSONA_PATH, None)
    if actual != expected or persona is None or persona[1] != PERSONA_STUB:
        raise headroom.MeasurementStopped(
            "The completed memory contains changed or additional engrams."
        )
    changed = {
        row["source"]
        for condition in ("control_b", "control_b_scattered")
        for row in json.loads((directory / f"{condition}-links.json").read_text())
    }
    if not changed <= paths.keys():
        raise headroom.MeasurementStopped(
            "An earlier link-control source is unavailable."
        )
    return principal, {source: targets[paths[source]] for source in sorted(changed)}


async def run_extension(args):
    """Measure only c/d/e against a verified, complete original run.

    :param args: guarded CLI paths and explicit local database environment
    """
    headroom.isolated_database(os.environ.get("DATABASE_URL", ""))
    from reef.config import get_settings
    from reef.db import DB, transaction_scope
    from reef.models import Engram

    if args.output.exists() or args.extend.resolve() in args.output.resolve().parents:
        raise headroom.MeasurementStopped(
            "Use a new output directory outside the original run."
        )
    saved = json.loads((args.extend / "protocol.json").read_text())
    check = json.loads((args.extend / "judge-check.json").read_text())
    summary = json.loads((args.extend / "summary.json").read_text())
    if not check["passed"] or not summary["complete"]:
        raise headroom.MeasurementStopped(
            "The original run must be complete with a passing judge check."
        )
    if (
        digest(args.scenarios) != saved["scenario_sha256"]
        or digest(Path(dream_openai.__file__)) != saved["hook_sha256"]
        or dream_openai.model != saved["model"]
    ):
        raise headroom.MeasurementStopped(
            "Scenarios, model or answerer/judge hook changed."
        )
    settings = get_settings()
    if urlsplit(settings.embedding.url).hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise headroom.MeasurementStopped("A local embedding service is required.")
    if (
        settings.search.model_dump() != saved["search"]
        or settings.embedding.model != saved["embedding_model"]
        or settings.embedding.seconds != saved["embedding_seconds"]
        or settings.rerank.min_engrams != saved["rerank_min_engrams"]
        or settings.reading.enabled != saved["file_text"]
    ):
        raise headroom.MeasurementStopped(
            "Product search settings differ from the original run."
        )
    original_manifest = manifest(args.extend)
    scenarios = json.loads(args.scenarios.read_text())
    args.output.mkdir(parents=True)
    headroom.write(args.output / "original-artifacts.json", original_manifest)
    headroom.write(
        args.output / "protocol.json",
        {
            **saved,
            "extension_conditions": CONDITIONS,
            "baseline_directory": str(args.extend),
            "extension_sha256": digest(Path(__file__)),
            "runner_sha256": digest(Path(headroom.__file__)),
            "protocol_sha256": digest(
                headroom.ROOT / "eval/dream/headroom/PROTOCOL.md"
            ),
            "judge_calibration": "reused unchanged successful baseline calibration",
        },
    )
    await DB.start_connection_pool()
    try:
        async with transaction_scope():
            roles = await Engram.raw(
                "SELECT rolsuper OR rolbypassrls AS privileged FROM pg_roles WHERE rolname=current_user"
            )
            if roles[0]["privileged"]:
                raise headroom.MeasurementStopped(
                    "The local runner requires the non-superuser app role."
                )
        principal, targets = await verify_memory(args.extend, scenarios)
        baseline = json.loads((args.extend / "contexts.json").read_text())
        contexts = await collect_open(
            scenarios, principal, baseline, targets, args.output
        )
        characters = {}
        for scenario in scenarios:
            key = scenario["id"]
            characters[key] = {}
            for condition, passages in contexts[key].items():
                request = {
                    "question": scenario["question"],
                    "today": scenario["today"],
                    "passages": passages,
                }
                if condition in {"before", "oracle"}:
                    original = json.loads(
                        (
                            args.extend / "questions" / key / condition / "1/input.json"
                        ).read_text()
                    )
                    if request != original:
                        raise headroom.MeasurementStopped(
                            "Saved context differs from its original answer input."
                        )
                characters[key][condition] = prompt_characters(request)
        headroom.write(args.output / "characters.json", characters)
        await headroom.answer_conditions(
            scenarios, contexts, args.output, conditions=CONDITIONS
        )
        if manifest(args.extend) != original_manifest:
            raise headroom.MeasurementStopped("Original measurement artifacts changed.")
        headroom.write(
            args.output / "original-preserved.json",
            {"unchanged": True, "files": len(original_manifest)},
        )
    finally:
        await DB.close_connection_pool()
