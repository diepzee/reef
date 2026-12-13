"""Measure a time dream on an already loaded, isolated local world copy.

No keys, prompts or memory are printed. Artifacts belong in the ignored
eval/dream/results directory. Independent answer and judge hooks are Python
modules, with an explicit provider identity; see eval/dream/README.md.
"""

import argparse
import asyncio
import copy
import importlib
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import dream_openai
import dream_world
import evalkit
import world
import world_load

from reef import dreams, embedding
from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_model import OUTPUT_SCHEMA, SYSTEM, GeminiDreamModel, Usage
from reef.dream_time_job import run_space
from reef.dreams import DreamRefused, undo_actions
from reef.methods import Caller
from reef.methods.find import recall
from reef.models import Attachment, Dream, DreamAction, Engram, FilePage, Link, Revision
from reef.protocol import PERSONA_PATH, PERSONA_STUB
from reef.spaces import outside_model_settings


def isolated_database(dsn: str) -> None:
    """Refuse production and every shared development or test database.

    :param dsn: configured application database
    :raises ValueError: unless it is a dedicated local measurement database
    """
    evalkit.refuse_unless_local(dsn)
    name = urlsplit(dsn).path.removeprefix("/")
    if not name.startswith("reef_dream_"):
        raise ValueError(
            "Use a dedicated local database named reef_dream_<run>; reef and reef_test are refused."
        )


class LoadedCopy:
    """Adapt a loaded world to the scorer without feeding its ledger to the job."""

    def __init__(self, principal: Principal, source: dict) -> None:
        """Bind the isolated principal and original export schema.

        :param principal: world copy owner
        :param source: only export.json, never an answer ledger
        """
        self.principal = principal
        self.source = source

    async def snapshot(self) -> tuple[dict, dict]:
        """Export live text and complete revision, link and flag state.

        Stored file text is verified against the loaded pages rather than
        silently copied from the original export. Full file rows are included
        in the audit so a changed flag cannot masquerade as an unchanged file.

        :returns: world export and the B9 audit map
        :raises ValueError: if the copy has changed shape or a file differs
        """
        exported = copy.deepcopy(self.source)
        audit = {}
        async with transaction_scope():
            await arm(self.principal)
            aliases = await alias_map(self.principal)
            notes = await Engram.objects()
            by_ref = {f"{aliases[n.space_id]}/{n.path}": n for n in notes}
            expected = {
                f"{s['alias']}/{n['path']}"
                for s in self.source["spaces"]
                for n in s["engrams"]
            }
            extra = set(by_ref) - expected
            # Normal account creation adds the standard protocol persona;
            # anything else would mean this is not the measured copy alone.
            persona_ref = "personal/" + PERSONA_PATH
            if persona_ref in extra and by_ref[persona_ref].body == PERSONA_STUB:
                extra.remove(persona_ref)
            if extra:
                raise ValueError("The loaded account contains notes outside this copy.")
            links = await Link.select().order_by(Link.id)
            paths = {n.id: f"{aliases[n.space_id]}/{n.path}" for n in notes}
            for space in exported["spaces"]:
                alias = space["alias"]
                for item in space["engrams"]:
                    ref = f"{alias}/{item['path']}"
                    note = by_ref.get(ref)
                    if note is None:
                        raise ValueError(
                            "A source note is missing from the loaded copy."
                        )
                    item.update(body=note.body, title=note.title, tags=list(note.tags))
                    replaces = [
                        paths[l["to_engram_id"]]
                        for l in links
                        if l["from_engram_id"] == note.id
                        and l["kind"] == "supersedes"
                        and l["status"] == "active"
                    ]
                    item["relations"] = (
                        {"replaces": [p.removeprefix(alias + "/") for p in replaces]}
                        if replaces
                        else {}
                    )
                    revisions = (
                        await Revision.select()
                        .where(Revision.engram_id == note.id)
                        .order_by(Revision.created_at, Revision.id)
                    )
                    flags = (await Engram.select().where(Engram.id == note.id))[0]
                    files = (
                        await Attachment.select()
                        .where(Attachment.engram_id == note.id)
                        .order_by(Attachment.id)
                    )
                    pages = (
                        await FilePage.select()
                        .where(FilePage.attachment_id.is_in([f["id"] for f in files]))
                        .order_by(FilePage.id)
                        if files
                        else []
                    )
                    audit[ref] = {
                        "revisions": revisions,
                        "flags": {"engram": flags, "files": files, "pages": pages},
                        "links": [
                            l
                            for l in links
                            if note.id in (l["from_engram_id"], l["to_engram_id"])
                        ],
                    }
                for item in space["files"]:
                    await world_load._check_file(
                        self.principal,
                        alias,
                        world.file_key(self.source["digest"], item["filename"]),
                        item,
                        world.page_texts(item["text"].encode(), item["filename"]),
                    )
        # Dates in world exports are source dates, not last-write timestamps.
        # Keep them stable; complete runtime timestamps are in the audit.
        return exported, json.loads(json.dumps(audit, default=str))

    async def passages(self, question: str) -> list[dict]:
        """Collect precisely the first five normal recall results, in order.

        :param question: the actual question, without answer-key material
        :returns: ref and passage, the answerer's only memory context
        """
        found = await recall(
            Caller(self.principal, "system", "dream-measurement"),
            "Dream measurement",
            question,
            limit=5,
        )
        result = []
        for hit in found[:5]:
            ref = hit["ref"]
            if hit["kind"] == "file":
                ref = f"{hit['space']}/file/{hit['title']}"
            result.append({"ref": ref, "passage": hit["passage"]})
        return result


async def reembed(principal: Principal, results: list[dict]) -> dict:
    """Bring the vectors of every engram a dream round changed up to date.

    No worker runs during a measurement, so without this the recall after a
    dream searches by meaning on the old text. It uses Reef's own embedding
    code and the dream hook after it, as the worker does; without an
    embedding service it does nothing.

    :param principal: the copy's owner
    :param results: this round's run_space results
    :returns: how many engrams were re-embedded and how many failed
    """
    counts = {"engrams": 0, "failed": 0}
    embedder = embedding.get_embedder()
    ids = [UUID(r["dream"]) for r in results if "dream" in r]
    if embedder is None or not ids:
        return counts
    async with transaction_scope():
        await arm(principal)
        rows = await DreamAction.select(DreamAction.engram_id).where(
            DreamAction.dream_id.is_in(ids), DreamAction.kind == "rewrite"
        )
    for engram_id in dict.fromkeys(r["engram_id"] for r in rows):
        # As the worker does: catch inside the transaction, so the charge for
        # pieces sent to a failing service is committed, never lost.
        async with transaction_scope():
            try:
                await embedding.embed_engram(principal, engram_id, embedder)
            except (embedding.CapReached, embedding.ServiceFailed):
                counts["failed"] += 1
            else:
                await dreams.after_embedding(principal, engram_id, embedder.model_id)
                counts["engrams"] += 1
    return counts


async def measure(
    copy_adapter,
    data: dict,
    output: Path,
    *,
    model_factory=GeminiDreamModel,
    answerer=None,
    judge=None,
) -> dict:
    """Run before/after, stability, drift and undo measurements with separate hooks.

    :param copy_adapter: loaded copy with principal, snapshot and passages methods
    :param data: fixture and judge ledger, never passed to the dreamer
    :param output: new artifact directory
    :param model_factory: real or fake dream client
    :param answerer: independent module with provider, model and async answer
    :param judge: independent module with provider, model and async judge
    :returns: scorer report, with unmeasured lines left explicit
    """
    provider = model_factory.provider
    for hook in (answerer, judge):
        if hook and (
            not hook.provider or hook.provider.casefold() == provider.casefold()
        ):
            raise ValueError(
                "Answerer and judge must name a different provider from the dreamer."
            )
    output.mkdir(parents=True, exist_ok=False)
    trace_dir = output / "requests"
    trace_dir.mkdir()
    traces = []

    def traced_factory(settings, *, persist):
        """Wrap only this evaluation's model; never add tracing to the job.

        :param settings: public dream settings, without provider credentials
        :param persist: the production reservation and settlement recorder
        :returns: a model with durable request, decision and usage artifacts
        """

        class TracedModel:
            """Record logical requests; usage includes provider retries."""

            def __init__(self):
                self.usage = Usage()

                async def recording(usage, *, settle=False):
                    """Keep numeric counters while preserving budget enforcement."""
                    self.usage = copy.copy(usage)
                    await persist(usage, settle=settle)

                self.model = model_factory(settings, persist=recording)

            async def rewrite(self, request):
                """Save before sending, then retain decisions or closed failures.

                :param request: exactly the data supplied to the model
                :returns: the unchanged provider decision
                """
                async with transaction_scope():
                    await arm(copy_adapter.principal)
                    aliases = await alias_map(copy_adapter.principal)
                    space_id = next(
                        k for k, v in aliases.items() if v == space["alias"]
                    )
                    engram = await Engram.objects().get(
                        (Engram.space_id == space_id) & (Engram.path == request["path"])
                    )
                row = {
                    "round": number,
                    "space": space["alias"],
                    "engram": str(engram.id),
                    "version": engram.version,
                    "model": settings.model,
                    "thinking": settings.thinking,
                    "max_output_tokens": settings.max_output_tokens,
                    "system": SYSTEM,
                    "schema": OUTPUT_SCHEMA,
                    "request": copy.deepcopy(request),
                    "decision": None,
                    "refusals": [],
                    "status": "started",
                }
                path = trace_dir / f"{len(traces) + 1:04}.json"
                traces.append((path, row))
                dream_world.write_json(path, row)
                before_usage = asdict(self.usage)
                try:
                    decision = await self.model.rewrite(request)
                    row["decision"] = decision
                    row["status"] = "returned"
                    return decision
                except DreamRefused as error:
                    row["refusals"].append(
                        {
                            "code": error.code,
                            "clause": error.clause,
                            "check": error.check,
                        }
                    )
                    row["status"] = "refused"
                    raise
                except (Exception, asyncio.CancelledError):
                    row["status"] = "failed"
                    row["refusals"].append(
                        {"code": "planner_failed", "clause": None, "check": None}
                    )
                    raise
                finally:
                    self.usage = getattr(self.model, "usage", self.usage)
                    row["usage"] = {
                        key: value - before_usage[key]
                        for key, value in asdict(self.usage).items()
                    }
                    dream_world.write_json(path, row)

        return TracedModel()

    before, initial_audit = await copy_adapter.snapshot()
    if dream_world.items(before) != dream_world.items(data["export"]):
        raise ValueError("Loaded copy differs from the frozen source export.")
    today = date.fromisoformat(
        get_settings().dream.eval_today or data["metadata"]["today"]
    )
    questions = data["questions"]
    answers = []

    async def answer_phase(phase: str) -> None:
        """Save actual recall inputs, optionally answering with the independent hook.

        :param phase: before or after
        """
        records = []
        for index, question in enumerate(questions):
            passages = await copy_adapter.passages(question["text"])
            request = {
                "question": question["text"],
                "today": today.isoformat(),
                "passages": passages,
            }
            entry = {"recall": passages}
            if answerer:
                entry["answer"] = await answerer.answer(request)
            records.append({"id": question["id"], **request, **entry})
            if phase == "before":
                answers.append({"id": question["id"], phase: entry})
            else:
                answers[index][phase] = entry
        dream_world.write_json(output / f"answer-inputs-{phase}.json", records)

    await answer_phase("before")
    runs = []
    reembedded = []
    after = second = tenth = None
    for number in range(1, 11):
        results = []
        for space in before["spaces"]:
            first_trace = len(traces)
            result = await run_space(
                copy_adapter.principal,
                space["alias"],
                today=today,
                model_factory=traced_factory,
            )
            results.append(result)
            for path, row in traces[first_trace:]:
                for refusal in result.get("refusals", []):
                    if (
                        refusal["engram"] == row["engram"]
                        and refusal["version"] == row["version"]
                    ):
                        reason = {
                            key: refusal[key] for key in ("code", "clause", "check")
                        }
                        if reason not in row["refusals"]:
                            row["refusals"].append(reason)
                row["job_status"] = result["status"]
                row["job_reason"] = result.get("reason_code")
                dream_world.write_json(path, row)
        runs.append(results)
        reembedded.append(await reembed(copy_adapter.principal, results))
        exported, _ = await copy_adapter.snapshot()
        if number == 1:
            after = exported
            await answer_phase("after")
        if number == 2:
            second = exported
        if number == 10:
            tenth = exported
        dream_world.write_json(output / f"after-{number}.json", exported)
    _, final_audit = await copy_adapter.snapshot()
    for results in reversed(runs):
        for result in reversed(results):
            if "dream" in result:
                async with transaction_scope():
                    await arm(copy_adapter.principal)
                    changed = await DreamAction.count().where(
                        DreamAction.dream_id == UUID(result["dream"])
                    )
                if changed:
                    await undo_actions(
                        copy_adapter.principal, UUID(result["dream"]), channel="system"
                    )
    undone, undo_audit = await copy_adapter.snapshot()
    report = dream_world.score(
        data, before, after, second=second, undo=undone, dream_provider=provider
    )
    binding = report["binding"]
    journal = {
        "binding": binding,
        "before": initial_audit,
        "after": final_audit,
        "undo": undo_audit,
    }
    for name, value in (
        ("before", before),
        ("after", after),
        ("second", second),
        ("tenth", tenth),
        ("undo", undone),
        ("journal", journal),
    ):
        dream_world.write_json(output / f"{name}.json", value)
    # Save the run before any judge call, so a judge failure loses nothing.
    async with transaction_scope():
        await arm(copy_adapter.principal)
        ids = [UUID(r["dream"]) for rows in runs for r in rows if "dream" in r]
        usage = (
            await Dream.select(
                Dream.id,
                Dream.input_tokens,
                Dream.output_tokens,
                Dream.thought_tokens,
                Dream.requests,
                Dream.cost_microusd,
                Dream.duration_ms,
            ).where(Dream.id.is_in(ids))
            if ids
            else []
        )
    dream_world.write_json(
        output / "runs.json",
        {
            "runs": runs,
            "usage": json.loads(json.dumps(usage, default=str)),
            "settings": get_settings().dream.model_dump(mode="json"),
            "reembedded": reembedded,
            "copy_digest": data["metadata"]["copy_digest"],
        },
    )
    request = report["judge_request"]
    dream_world.write_json(output / "judge-request.json", request)
    verdicts = await judge.judge(request) if judge else None
    if verdicts:
        if (
            verdicts.get("provider") != judge.provider
            or verdicts.get("model") != judge.model
        ):
            raise ValueError(
                "Judge verdict identity differs from its configured provider/model."
            )
        dream_world.write_json(output / "verdicts.json", verdicts)
    # Answer judging is separate: the answerer never receives the answer key.
    answer_record = None
    if answerer and judge:
        answer_record = await judge.judge_answers(
            {
                "binding": binding,
                "protocol": dream_world.B6_PROTOCOL,
                "settings": {
                    "answerer": f"{answerer.provider}/{answerer.model}",
                    "judge": f"{judge.provider}/{judge.model}",
                },
                "answers": answers,
                "questions": questions,
                "facts": data["facts"],
            }
        )
        judged = {row["id"]: row for row in answer_record["answers"]}
        for original in answers:
            for phase in ("before", "after"):
                for field in ("answer", "recall"):
                    if judged[original["id"]][phase][field] != original[phase][field]:
                        raise ValueError(
                            "The answer judge changed an answer or its recall context."
                        )
        dream_world.write_json(output / "answers.json", answer_record)
    report = dream_world.score(
        data,
        before,
        after,
        second=second,
        undo=undone,
        journal=journal,
        verdicts=verdicts,
        answers=answer_record,
        dream_provider=provider,
    )
    report.pop("judge_request")
    drift = dream_world.score(data, before, tenth, dream_provider=provider)
    drift.pop("judge_request")
    dream_world.write_json(output / "tenth-report.json", drift)
    dream_world.write_json(output / "report.json", report)
    return report


def undated(source: dict, audit: dict) -> list[str]:
    """List loaded notes whose creation date is not their source date.

    A note without a source date has nothing to compare and is not listed.

    :param source: the copy's export
    :param audit: the loaded copy's audit, with each engram's stored row
    :returns: refs of notes loaded without their source date
    """
    result = []
    for space in source["spaces"]:
        for note in space["engrams"]:
            ref = f"{space['alias']}/{note['path']}"
            stored = str(audit[ref]["flags"]["engram"]["created_at"])[:10]
            if note.get("date") and stored != note["date"][:10]:
                result.append(ref)
    return result


async def run(args) -> None:
    """Resolve an isolated loaded owner and run the measurement.

    :param args: parsed command-line options
    """
    isolated_database(get_settings().dsn)
    source = json.loads(args.copy.read_text())
    principal = Principal(
        person_id=UUID(args.person_id), email=world_load.world_email(source["digest"])
    )
    data = dream_world.fixture("time", args.world, args.dream)
    if source != data["export"]:
        raise ValueError("Use the frozen time copy export.")
    adapter = LoadedCopy(principal, source)
    existing, audit = await adapter.snapshot()
    if dream_world.items(existing) != dream_world.items(source):
        raise ValueError("Loaded copy differs from the frozen source export.")
    if undated(source, audit):
        raise ValueError(
            "Load the copy with world_load.load_export(..., dated=True): "
            "the time dream reads when each note was written."
        )
    if args.allow_outside_model:
        async with transaction_scope():
            for space in source["spaces"]:
                await outside_model_settings(principal, space["alias"], True)
    await measure(
        adapter,
        data,
        args.out,
        answerer=importlib.import_module(args.answerer)
        if args.answerer != "none"
        else None,
        judge=importlib.import_module(args.judge) if args.judge != "none" else None,
    )


def main() -> None:
    """Read the isolated measurement arguments; print no data or provider errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--copy", type=Path, required=True)
    parser.add_argument("--person-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--world", type=Path, default=Path("eval/world"))
    parser.add_argument("--dream", type=Path, default=Path("eval/dream"))
    parser.add_argument("--allow-outside-model", action="store_true")
    parser.add_argument(
        "--answerer",
        default=dream_openai.DEFAULT_HOOK,
        help="Independent answer module; defaults to OpenAI Codex gpt-6.2-sol; none skips",
    )
    parser.add_argument(
        "--judge",
        default=dream_openai.DEFAULT_HOOK,
        help="Independent judge module; defaults to OpenAI Codex gpt-6.2-sol; none skips",
    )
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as error:  # noqa: BLE001 - command-line failures must not expose memory
        raise SystemExit(
            f"Measurement failed ({type(error).__name__}); no provider error text was logged."
        ) from None


if __name__ == "__main__":
    main()
