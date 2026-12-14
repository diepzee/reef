"""Compare bounded recall variants locally, with resumable model-call journals.

One output folder owns one loaded memory and all its named variant runs.
Only dedicated local databases are accepted; no production settings change.
"""

import argparse
import asyncio
import copy
import fcntl
import json
import os
import statistics
import subprocess
import sys
from datetime import date, datetime, time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import dream_headroom as headroom
import dream_headroom_open as opening
import dream_openai

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = ("before", "V2")
OPEN_CHARS = 80000
# The frozen opening-decision prompt is an eval model of an assistant, not a
# product dependency. Preserve it when clarifying the product tool wording.
OPEN_INSTRUCTION = (
    "When recall marks an engram passage as partial, open relevant results before "
    "declaring a detail absent, or giving a complete list or comparison that the "
    "passages do not establish. Use open with the supplied refs; do not infer "
    "that missing text means missing facts."
)


def before_fields(hits):
    """Recreate the old payload on the eval side without a product switch.

    :param hits: current product recall results
    :returns: independent copies with only the new completeness fields removed
    """
    return [
        {
            key: value
            for key, value in copy.deepcopy(hit).items()
            if key not in {"engram_chars", "passage_is_partial", "read_more"}
        }
        for hit in hits
    ]


def read(path):
    """Read one local measurement artifact.

    :param path: artifact path
    :returns: decoded JSON
    """
    return json.loads(path.read_text())


class Calls:
    """Persist calls before sending, and never repeat completed outputs."""

    def __init__(self, retry=False, call=dream_openai._call):
        """Set explicit ambiguous-retry policy and the existing model hook.

        :param retry: allow retrying an interrupted call without an output
        :param call: existing model hook, or a fake for tests
        """
        self.retry, self.call = retry, call
        self.semaphore = asyncio.Semaphore(4)

    async def invoke(self, directory, instruction, request, schema):
        """Read a completed call or save and perform one missing call.

        :param directory: unique operation directory
        :param instruction: fixed model instruction
        :param request: allowed input only
        :param schema: expected structured output
        :returns: saved or newly completed response
        """
        envelope = {"instruction": instruction, "request": request, "schema": schema}
        before, after = directory / "call.json", directory / "result.json"
        pending = directory / "pending.json"
        if before.exists() and read(before) != envelope:
            raise headroom.MeasurementStopped(
                "A saved call has different inputs; use a new results folder."
            )
        if after.exists():
            return read(after)
        if pending.exists() and not self.retry:
            raise headroom.MeasurementStopped(
                "An interrupted call has no saved response; inspect its journal and use --retry-incomplete to authorize retry."
            )
        headroom.write(before, envelope)
        async with self.semaphore:
            headroom.write(
                pending,
                {"attempt": read(pending)["attempt"] + 1 if pending.exists() else 1},
            )
            try:
                response = await self.call(instruction, request, schema)
            except Exception as error:  # noqa: BLE001 - retain no provider diagnostics
                headroom.write(
                    directory / "failure.json", {"error_type": type(error).__name__}
                )
                raise headroom.MeasurementStopped(
                    "Answerer/judge call failed; inspect the pending journal, verify Codex sign-in, and use --retry-incomplete to authorize retry."
                ) from None
            headroom.write(after, response)
            headroom.write(
                directory / "receipt.json", {"attempts": read(pending)["attempt"]}
            )
            pending.unlink()
        return response

    def hook(self, directory):
        """Adapt the journal to the existing judge without changing its prompt.

        :param directory: fixed call sequence directory
        :returns: judge-compatible hook
        """
        calls = self

        class Hook:
            _object = staticmethod(dream_openai._object)
            count = 0

            async def _call(self, instruction, request, schema):
                index = self.count
                self.count += 1
                return await calls.invoke(
                    directory / str(index), instruction, request, schema
                )

        return Hook()


def long_calibration():
    """Create six independent long sources with adjacent, unequal values.

    :returns: English/Dutch questions, source bodies and contrasting answers
    """
    result = []
    for i in range(6):
        english = i < 3
        requested, neighbour = 37 + i, 73 + i
        question = (
            "What is the annual fee for the rowing club?"
            if english
            else "Wat is het jaarlijkse lidgeld van de roeiclub?"
        )
        correct = (
            f"The rowing club costs {requested} euro per year."
            if english
            else f"De roeiclub kost {requested} euro per jaar."
        )
        wrong = (
            f"The rowing club costs {neighbour} euro per year."
            if english
            else f"De roeiclub kost {neighbour} euro per jaar."
        )
        adjacent = (
            f"The climbing club costs {neighbour} euro per year."
            if english
            else f"De klimclub kost {neighbour} euro per jaar."
        )
        filler = (
            "A routine entry without a fee.\n"
            if english
            else "Een gewone registratie zonder lidgeld.\n"
        )
        body = filler * (220 + i * 120) + correct + "\n" + adjacent
        result.append(
            (
                {
                    "question": question,
                    "today": "2026-12-13",
                    "must_include": [correct],
                    "must_not_include": [wrong],
                },
                body,
                correct,
                wrong,
            )
        )
    return result


async def calibration(output, calls):
    """Run the original gate and the fixed adjacent-value challenge.

    :param output: shared calibration artifacts
    :param calls: resumable journal
    """
    known = read(ROOT / "eval/dream/headroom/scenarios-v1.json")
    check = await headroom.calibrate(
        known, output, hook=calls.hook(output / "original-calls")
    )
    totals = {"correct_passed": 0, "neighbour_wrong_failed": 0}
    for index, (scenario, body, correct, wrong) in enumerate(long_calibration()):
        directory = output / "long" / str(index)
        headroom.write(
            directory / "source.json", {"body": body, "characters": len(body)}
        )
        verdicts = await headroom.judge(
            scenario,
            [{"id": "1", "answer": correct}, {"id": "2", "answer": wrong}],
            directory,
            hook=calls.hook(directory / "calls"),
        )
        totals["correct_passed"] += verdicts["1"]["pass"]
        totals["neighbour_wrong_failed"] += not verdicts["2"]["pass"]
    totals["passed"] = totals["correct_passed"] == totals["neighbour_wrong_failed"] == 6
    headroom.write(output / "long-judge-check.json", totals)
    if not check["passed"] or not totals["passed"]:
        raise headroom.MeasurementStopped(
            "Judge calibration failed; no variant answers may be measured."
        )


async def load_memory(args, exported, scenarios):
    """Resume loading the world and scenarios, or verify an existing stage 0 copy.

    :param args: dedicated local options
    :param exported: fixed world export
    :param scenarios: unchanged scenario objects
    :returns: principal and pre-control replacement targets
    """
    import world_load

    from reef.access import Principal
    from reef.db import transaction_scope
    from reef.engrams import get_engram, save_engram
    from reef.models import Engram

    if args.reuse_memory:
        if read(args.reuse_memory / "protocol.json")[
            "scenario_sha256"
        ] != opening.digest(args.scenarios):
            raise headroom.MeasurementStopped(
                "The reused memory has a different scenario file."
            )
        return await opening.verify_memory(args.reuse_memory, scenarios)
    directory = args.output / "memory"
    fixture_path = directory / "fixture.json"
    if fixture_path.exists():
        fixture = read(fixture_path)
        owner = Principal(person_id=UUID(fixture["owner"]), email=fixture["email"])
        member = Principal(
            person_id=UUID(fixture["member"]),
            email=f"headroom-member-{fixture['owner']}@reef.local",
        )
    else:
        owner, member = await headroom.new_memory()
        headroom.write(
            fixture_path,
            {
                "owner": str(owner.person_id),
                "member": str(member.person_id),
                "email": owner.email,
            },
        )
    if not (directory / "loaded.json").exists():
        await world_load.load_export(owner, exported, dated=True)
        for scenario in scenarios:
            for item in scenario["engrams"]:
                space, path = headroom.ref(item["path"], scenario["space"]).split(
                    "/", 1
                )
                writer = owner if item["author"] == "owner" else member
                async with transaction_scope():
                    existing = await get_engram(writer, space, path)
                    if existing is not None:
                        if (existing.title, existing.body, list(existing.tags)) != (
                            item["title"],
                            item["body"],
                            [],
                        ):
                            raise headroom.MeasurementStopped(
                                "A scenario path already holds different content."
                            )
                        continue
                    engram = await save_engram(
                        writer,
                        space,
                        path,
                        item["body"],
                        title=item["title"],
                        message="Frozen long-engram evaluation",
                        channel="system",
                        expected_version=0,
                    )
                    written = datetime.combine(
                        date.fromisoformat(item["written"]), time(12)
                    )
                    await Engram.update(
                        {Engram.created_at: written, Engram.updated_at: written}
                    ).where(Engram.id == engram.id)
        await headroom.embed_memory(owner)
        headroom.write(directory / "loaded.json", {"complete": True})
    headroom.write(directory / "world.json", exported)
    for condition in ("control_b", "control_b_scattered"):
        headroom.write(directory / f"{condition}-links.json", [])
    return await opening.verify_memory(directory, scenarios)


async def collect(principal, targets, scenarios, output):
    """Save all variants on one original graph without retaining any writes.

    :param principal: fictional owner
    :param targets: original targets for earlier link-control sources
    :param scenarios: unchanged question order
    :param output: shared retrieval directory
    :returns: persisted per-question results and separately stored full bodies
    """
    from reef import embedding, search
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.links import Resolver, sync_typed_links
    from reef.methods import Caller
    from reef.methods.find import open as product_open
    from reef.methods.find import recall
    from reef.models import Engram, LinkKind
    from reef.relations import Relations

    snapshot = await opening.memory_snapshot(principal)
    saved = output / "contexts.json"
    if saved.exists():
        if read(output / "memory-hashes.json") != snapshot:
            raise headroom.MeasurementStopped(
                "The loaded memory changed since retrieval; do not resume."
            )
        return read(saved)
    original = embedding.embed_question
    original_parts = search._part_payload

    async def checked(text):
        value = await original(text)
        if value is None:
            raise headroom.MeasurementStopped(
                "Local embedding failed; lexical fallback is not a valid measurement."
            )
        return value

    class Rollback(Exception):
        """End retrieval without committing temporary links or usage."""

    embedding.embed_question = checked
    # Keep the historical RUG-149 model comparison at its original surface.
    # RUG-158 has the separate deterministic mode below.
    search._part_payload = lambda *_: None
    contexts = {}
    try:
        try:
            async with transaction_scope():
                await arm(principal)
                resolver = await Resolver.for_person(principal)
                for source, paths in targets.items():
                    engram = await Engram.objects().get(Engram.id == UUID(source))
                    await sync_typed_links(
                        resolver,
                        engram.id,
                        engram.space_id,
                        Relations({LinkKind.SUPERSEDES: tuple(paths)}),
                    )
                caller = Caller(principal, "system", "recall-long-eval")
                for scenario in scenarios:
                    key = scenario["id"]
                    contexts[key] = {}
                    hits = await recall(
                        caller, "Long-engram evaluation", scenario["question"]
                    )
                    contexts[key] = {"before": before_fields(hits), "V2": hits}
                    baseline_refs = [h["ref"] for h in contexts[key]["before"]]
                    if any(
                        [h["ref"] for h in hits] != baseline_refs
                        for hits in contexts[key].values()
                    ):
                        raise headroom.MeasurementStopped(
                            "A passage variant changed ranking."
                        )
                    # Prefetch under the original graph; only the model-selected
                    # bodies will later enter a prompt, never this entire map.
                    bodies = await product_open(
                        caller,
                        "Cache possible eval opens",
                        [
                            h["ref"]
                            for h in contexts[key]["before"]
                            if h["kind"] == "engram"
                        ],
                    )
                    if any("body" not in body for body in bodies):
                        raise headroom.MeasurementStopped(
                            "A retrieved engram could not be opened."
                        )
                    headroom.write(output / key / "open-source.json", bodies)
                    headroom.write(output / key / "recall.json", contexts[key])
                raise Rollback
        except Rollback:
            pass
    finally:
        embedding.embed_question = original
        search._part_payload = original_parts
    if snapshot != await opening.memory_snapshot(principal):
        raise headroom.MeasurementStopped("Retrieval changed memory or vectors.")
    headroom.write(output / "memory-hashes.json", snapshot)
    headroom.write(saved, contexts)
    return contexts


async def answer_one(scenario, choice, repeat, hits, full, output, calls):
    """Make at most one opening decision, then answer with the unchanged hook.

    :param scenario: original question and date
    :param choice: named variant
    :param repeat: independent repeat number
    :param hits: actual recall objects
    :param full: prefetched product open records, never all sent to the model
    :param output: variant/question directory
    :param calls: resumable model journal
    :returns: answer and measured input sizes
    """

    directory = output / str(repeat)
    passages = copy.deepcopy(hits)
    decision_chars = opened_chars = 0
    opened_refs, refused = [], []
    request = {
        "question": scenario["question"],
        "today": scenario["today"],
        "passages": passages,
    }
    if choice == "V2":
        instruction = (
            OPEN_INSTRUCTION
            + " Decide whether these passages establish the requested answer. If not, name at most two partial engram refs most likely to supply the missing information. Use only refs in these results. If no useful partial result exists, return no refs. Do not answer the question yet."
        )
        schema = dream_openai._object(
            {
                "sufficient": {"type": "boolean"},
                "open_refs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 2,
                },
            }
        )
        decision = await calls.invoke(
            directory / "decision", instruction, request, schema
        )
        decision_chars = len(dream_openai._prompt(instruction, request))
        if (
            type(decision.get("sufficient")) is not bool
            or not isinstance(decision.get("open_refs"), list)
            or len(decision["open_refs"]) > 2
        ):
            raise headroom.MeasurementStopped("Opening decision has an invalid shape.")
        eligible = {
            h["ref"]
            for h in hits
            if h.get("passage_is_partial") and h["kind"] == "engram"
        }
        bodies = {body["ref"]: body for body in full}
        for reference in [] if decision["sufficient"] else decision["open_refs"]:
            if reference not in eligible or reference in opened_refs:
                refused.append(
                    {"ref": reference, "check": "not_an_eligible_partial_result"}
                )
                continue
            body = bodies[reference]["body"]
            if opened_chars + len(body) > OPEN_CHARS:
                refused.append({"ref": reference, "check": "opened_body_budget"})
                continue
            opened_refs.append(reference)
            opened_chars += len(body)
            for hit in passages:
                if hit["ref"] == reference:
                    hit.update(passage=body, passage_is_partial=False)
                    hit.pop("read_more", None)
        headroom.write(
            directory / "opened.json",
            {
                "refs": opened_refs,
                "characters": opened_chars,
                "refused": refused,
                "results": [bodies[r] for r in opened_refs],
            },
        )
    request = {
        "question": scenario["question"],
        "today": scenario["today"],
        "passages": passages,
    }
    result = await calls.invoke(
        directory / "answer",
        opening.ANSWER_INSTRUCTION,
        request,
        dream_openai._object({"answer": {"type": "string"}}),
    )
    if not isinstance(result.get("answer"), str):
        raise headroom.MeasurementStopped("Answerer output is malformed.")
    size = opening.prompt_characters(request)
    metrics = {
        "answer_prompt_chars": size,
        "decision_prompt_chars": decision_chars,
        "total_input_chars": size + decision_chars,
        "opened_body_chars": opened_chars,
        "opened_refs": opened_refs,
    }
    headroom.write(directory / "characters.json", metrics)
    return result["answer"], metrics


async def measure(scenarios, contexts, output, choices, calls):
    """Measure chosen variants, retaining each repeat and exact fact verdict.

    :param scenarios: fixed questions
    :param contexts: product inputs for every variant
    :param output: shared run folder
    :param choices: named variants requested in this invocation
    :param calls: resumable journal
    """
    summaries = {choice: [] for choice in choices}
    for scenario in scenarios:
        key = scenario["id"]
        full = read(output / "retrieval" / key / "open-source.json")

        async def condition(choice, key=key, scenario=scenario, full=full):
            directory = output / "runs" / choice / key
            answers = await asyncio.gather(
                *(
                    answer_one(
                        scenario,
                        choice,
                        repeat,
                        contexts[key][choice],
                        full,
                        directory,
                        calls,
                    )
                    for repeat in range(1, 4)
                )
            )
            judged = await headroom.judge(
                scenario,
                [
                    {"id": str(i), "answer": answer}
                    for i, (answer, _) in enumerate(answers)
                ],
                directory / "judge",
                hook=calls.hook(directory / "judge-calls"),
            )
            for i, (_, metrics) in enumerate(answers):
                headroom.write(directory / str(i + 1) / "verdict.json", judged[str(i)])
            return {
                "id": key,
                "kind": scenario["kind"],
                "passes": sum(v["pass"] for v in judged.values()),
                "repeats": [metrics for _, metrics in answers],
            }

        rows = await asyncio.gather(*(condition(choice) for choice in choices))
        for choice, row in zip(choices, rows, strict=True):
            summaries[choice].append(row)
            headroom.write(
                output / "runs" / choice / "summary.json",
                {
                    "questions": summaries[choice],
                    "complete": len(summaries[choice]) == len(scenarios),
                },
            )
        print(
            f"Scored {len(summaries[choices[0]])}/{len(scenarios)} questions.",
            flush=True,
        )
    combined = {}
    for choice in VARIANTS:
        path = output / "runs" / choice / "summary.json"
        if path.exists() and read(path)["complete"]:
            rows = read(path)["questions"]
            combined[choice] = {
                "majority_passes": sum(r["passes"] >= 2 for r in rows),
                "by_kind": {
                    kind: aggregate([r for r in rows if r["kind"] == kind])
                    for kind in sorted({r["kind"] for r in rows})
                },
                "overall": aggregate(rows),
            }
    headroom.write(output / "comparison.json", combined)


def aggregate(rows):
    """Summarize passes and per-repeat input size without changing verdicts.

    :param rows: one kind or all question summaries
    :returns: counts and character means/maxima
    """
    return {
        "questions": len(rows),
        "majority_passes": sum(r["passes"] >= 2 for r in rows),
        **{
            field: {
                "mean": statistics.mean(
                    repeat[field] for row in rows for repeat in row["repeats"]
                ),
                "maximum": max(
                    repeat[field] for row in rows for repeat in row["repeats"]
                ),
            }
            for field in (
                "answer_prompt_chars",
                "total_input_chars",
                "opened_body_chars",
            )
        },
    }


def evidence_delivered(evidence: list[dict], deliveries: list[dict]) -> list[bool]:
    """Check literal evidence within each delivered source, never metadata.

    :param evidence: required source refs and exact text spans
    :param deliveries: recall items and open payloads
    :returns: whether each complete span was delivered in a single item
    """
    return [
        any(
            item.get("ref", "").split("#", 1)[0] == needed["ref"]
            and needed["text"] in item.get("body", item.get("passage", ""))
            for item in deliveries
        )
        for needed in evidence
    ]


async def deterministic_parts(args: argparse.Namespace) -> None:
    """Compare RUG-149 whole hints with parts under a frozen opening policy.

    No answer or opening model runs. Both conditions use product lexical
    recall and open on the same isolated fictional memory. Open the first
    partial engram hit only when literal evidence is missing; optionally walk
    forward until found. Evidence is an oracle stopping rule, never a selector
    of refs or offsets. This measures delivery, not assistant answer quality.

    :param args: dedicated database, explicit scenarios and fresh output folder
    """
    from reef import search
    from reef.config import get_settings
    from reef.db import DB, transaction_scope
    from reef.engrams import save_engram
    from reef.methods import Caller, find

    if any(args.output.iterdir()):
        raise headroom.MeasurementStopped("Use an empty deterministic output folder.")
    scenarios = read(args.scenarios)
    if not isinstance(scenarios, list) or not scenarios:
        raise headroom.MeasurementStopped("Scenarios must be a nonempty JSON list.")
    engrams = {}
    for scenario in scenarios:
        for item in scenario["engrams"]:
            if item["ref"] in engrams and engrams[item["ref"]] != item:
                raise headroom.MeasurementStopped("Conflicting scenario engrams.")
            engrams[item["ref"]] = item
    for scenario in scenarios:
        if not scenario["evidence"] or any(
            not item["text"] or item["text"] not in engrams[item["ref"]]["body"]
            for item in scenario["evidence"]
        ):
            raise headroom.MeasurementStopped(
                "Evidence must be a literal nonempty span in its declared source."
            )
    settings = get_settings()
    # Deliberately measure the reproducible lexical path; no service, key,
    # embedding, answerer or judge is needed. Report this restriction.
    settings.embedding.url = ""
    settings.rerank.enabled = False
    settings.search.priming = False
    settings.search.spreading = False
    await DB.start_connection_pool()
    original = search._part_payload
    rows = []
    try:
        principal, _ = await headroom.new_memory()
        async with transaction_scope():
            for item in engrams.values():
                space, path = item["ref"].split("/", 1)
                await save_engram(
                    principal,
                    space,
                    path,
                    item["body"],
                    title=item["title"],
                    message="Deterministic RUG-158 fixture",
                    expected_version=0,
                )
        caller = Caller(principal, "system", "recall-parts-eval")
        for scenario in scenarios:
            ranked = []
            for condition in ("before", "after"):
                search._part_payload = (
                    (lambda *_: None) if condition == "before" else original
                )
                hits = await find.recall(
                    caller, "Measure delivered evidence", scenario["question"]
                )
                ranked.append([hit["ref"] for hit in hits])
                for policy in ("recall_only", "missing_then_one", "follow_after"):
                    opened = []
                    hit = next(
                        (
                            hit
                            for hit in hits
                            if hit["kind"] == "engram" and hit.get("passage_is_partial")
                        ),
                        None,
                    )
                    ref = hit["read_more"]["arguments"]["refs"][0] if hit else None
                    seen = set()
                    while (
                        policy != "recall_only"
                        and ref
                        and not all(
                            evidence_delivered(scenario["evidence"], hits + opened)
                        )
                    ):
                        if ref in seen or len(seen) >= 64:
                            raise headroom.MeasurementStopped(
                                "Reading policy failed to terminate within 64 parts."
                            )
                        seen.add(ref)
                        [item] = await find.open(
                            caller, "Follow the frozen reading policy", [ref]
                        )
                        opened.append(item)
                        ref = (
                            item.get("read_after") if policy == "follow_after" else None
                        )
                    delivered = hits + opened
                    checks = evidence_delivered(scenario["evidence"], delivered)
                    # Preserve JSON framing and escaped Unicode/newlines in the
                    # metadata accounting, rather than subtracting raw text size.
                    metadata = [
                        {
                            key: value
                            for key, value in item.items()
                            if key not in {"body", "passage"}
                        }
                        for item in delivered
                    ]
                    row = {
                        "id": scenario["id"],
                        "condition": condition,
                        "policy": policy,
                        "evidence": checks,
                        "covered": all(checks),
                        "body_chars": sum(
                            len(item.get("body", item.get("passage", "")))
                            for item in delivered
                        ),
                        "metadata_chars": len(json.dumps(metadata, ensure_ascii=False)),
                        "delivered_chars": len(
                            json.dumps(delivered, ensure_ascii=False)
                        ),
                        "opens": len(opened),
                    }
                    rows.append(row)
                    headroom.write(
                        args.output / scenario["id"] / f"{condition}-{policy}.json",
                        {"recall": hits, "opened": opened, "metrics": row},
                    )
            if ranked[0] != ranked[1]:
                raise headroom.MeasurementStopped(
                    "The conditions changed ranked references."
                )
        headroom.write(
            args.output / "parts-comparison.json",
            {
                "mode": "lexical; no embedding or model calls",
                "policy": "Frozen review policies: recall only; if evidence missing open the first partial engram hit once; same then follow read_after until evidence found or end, at most 64 opens. Evidence only stops reading; no other_parts, outline, backward navigation or target-source selection.",
                "scenario_sha256": opening.digest(args.scenarios),
                "code_sha256": {
                    name: opening.digest(ROOT / name)
                    for name in (
                        "src/reef/parts.py",
                        "src/reef/search.py",
                        "src/reef/sections.py",
                        "src/reef/methods/find.py",
                        "scripts/eval/recall_long.py",
                    )
                },
                "questions": rows,
            },
        )
    finally:
        search._part_payload = original
        await DB.close_connection_pool()


async def run(args):
    """Guard, migrate, load, calibrate, retrieve and measure a local copy.

    :param args: validated command-line options
    """
    from reef.config import DatabaseSettings, get_settings

    dsn = os.environ.get("DATABASE_URL") or urlunsplit(
        urlsplit(DatabaseSettings.model_fields["url"].default)._replace(
            path="/" + args.database
        )
    )
    headroom.isolated_database(dsn)
    if urlsplit(dsn).path != "/" + args.database:
        raise headroom.MeasurementStopped("DATABASE_URL does not match --database.")
    os.environ["DATABASE_URL"] = dsn
    import asyncpg

    connection = await asyncpg.connect(dsn)
    try:
        privileged = await connection.fetchval(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
        )
        if privileged:
            raise headroom.MeasurementStopped("Use the non-superuser local app role.")
    finally:
        await connection.close()
    if args.deterministic:
        await deterministic_parts(args)
        return
    # The dedicated local databases are owned by this app role, unlike production.
    if not (args.output / "memory" / "loaded.json").exists() and not args.reuse_memory:
        migrated = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, str(ROOT / "scripts/migrate.py")],
            env={**os.environ, "REEF_MIGRATION_DATABASE_URL": dsn},
            capture_output=True,
        )
        if migrated.returncode:
            raise headroom.MeasurementStopped(
                "Local migration failed; use a dedicated database owned by the app role with the vector extension."
            )
    import world
    import world_schema

    from reef.db import DB

    settings = get_settings()
    if urlsplit(settings.embedding.url).hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise headroom.MeasurementStopped(
            "Start local Ollama and set REEF_EMBEDDING_URL=http://127.0.0.1:11434."
        )
    exported, _ = world.export_world(world_schema.load_world(ROOT / "eval/world"))
    scenarios = read(args.scenarios)
    problems = headroom.validate(
        scenarios,
        {
            f"{s['alias']}/{e['path']}": e
            for s in exported["spaces"]
            for e in s["engrams"]
        },
        expected_count=None,
    )
    if problems:
        headroom.write(args.output / "validation.json", {"problems": problems})
        raise headroom.MeasurementStopped(
            "Scenario validation failed; inspect validation.json; no scenario was repaired."
        )
    paths = [
        "scripts/eval/recall_long.py",
        "scripts/eval/dream_headroom.py",
        "scripts/eval/dream_openai.py",
        "scripts/eval/dream_headroom_open.py",
        "src/reef/search.py",
        "src/reef/methods/find.py",
        "src/reef/protocol.md",
    ]
    envelope = {
        "experiment": "RUG-149",
        "database": args.database,
        "calibration_source_sha256": opening.digest(
            ROOT / "eval/dream/headroom/scenarios-v1.json"
        ),
        "scenario_sha256": opening.digest(args.scenarios),
        "world_digest": exported["digest"],
        "model": dream_openai.model,
        "protocol_sha256": opening.digest(ROOT / "eval/dream/headroom/PROTOCOL.md"),
        "code": {path: opening.digest(ROOT / path) for path in paths},
        "search": settings.search.model_dump(),
        "embedding_model": settings.embedding.model,
        "embedding_seconds": settings.embedding.seconds,
        "rerank_min_engrams": settings.rerank.min_engrams,
        "file_text": settings.reading.enabled,
        "reuse_memory": str(args.reuse_memory.resolve()) if args.reuse_memory else None,
    }
    protocol = args.output / "protocol.json"
    if protocol.exists() and read(protocol) != envelope:
        raise headroom.MeasurementStopped(
            "Resume snapshot differs: database, scenarios, world, code, protocol, model or settings changed; use a new folder."
        )
    headroom.write(protocol, envelope)
    headroom.write(args.output / "scenarios.json", scenarios)
    await DB.start_connection_pool()
    try:
        principal, targets = await load_memory(args, exported, scenarios)
        if (
            251 + sum(len(s["engrams"]) for s in scenarios)
            >= settings.rerank.min_engrams
        ):
            raise headroom.MeasurementStopped(
                "This memory needs a locally verified reranker; the small-world runner cannot measure it."
            )
        contexts = await collect(
            principal, targets, scenarios, args.output / "retrieval"
        )
        calls = Calls(args.retry_incomplete)
        await calibration(args.output / "calibration", calls)
        await measure(
            scenarios,
            contexts,
            args.output,
            VARIANTS if args.variant == "all" else (args.variant,),
            calls,
        )
    finally:
        await DB.close_connection_pool()


def main():
    """Parse explicit local choices and report errors without credentials."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--database",
        required=True,
        choices=("reef_dream_a", "reef_dream_b", "reef_dream_c"),
    )
    parser.add_argument(
        "--scenarios", type=Path, default=ROOT / "eval/dream/headroom/scenarios-v1.json"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--variant", choices=(*VARIANTS, "all"), required=True)
    parser.add_argument("--reuse-memory", type=Path)
    parser.add_argument(
        "--deterministic",
        action="store_true",
        help="RUG-158: measure literal evidence delivery, without model calls",
    )
    parser.add_argument(
        "--retry-incomplete",
        action="store_true",
        help="explicitly retry journalled calls with no saved response",
    )
    args = parser.parse_args()
    if args.deterministic:
        if args.variant != "all" or args.reuse_memory:
            parser.error("--deterministic requires --variant all and a fresh memory")
        args.output.mkdir(parents=True, exist_ok=True)
        asyncio.run(run(args))
        print("Complete; see parts-comparison.json and exact tool deliveries.")
        return
    if args.reuse_memory and (
        args.output.resolve() == args.reuse_memory.resolve()
        or args.reuse_memory.resolve() in args.output.resolve().parents
    ):
        raise SystemExit(
            "Use a separate results folder; the reused memory artifacts are read-only."
        )
    marker = args.output / "experiment.json"
    if (
        args.output.exists()
        and any(args.output.iterdir())
        and (not marker.exists() or read(marker) != {"name": "RUG-149"})
    ):
        raise SystemExit("This folder is not a RUG-149 measurement; use a new folder.")
    args.output.mkdir(parents=True, exist_ok=True)
    headroom.write(marker, {"name": "RUG-149"})
    with (args.output / "run.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another run owns this results folder.") from None
        try:
            asyncio.run(run(args))
        except Exception as error:  # noqa: BLE001 - never echo database or provider diagnostics
            message = (
                str(error)
                if isinstance(error, headroom.MeasurementStopped)
                else f"Stopped with {type(error).__name__}; inspect journals and prerequisites."
            )
            headroom.write(
                args.output / "stopped.json",
                {"error_type": type(error).__name__, "reason": message},
            )
            raise SystemExit(message) from None
    print("Complete; see comparison.json and per-question journals.")


if __name__ == "__main__":
    main()
