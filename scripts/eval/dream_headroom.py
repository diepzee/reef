"""Measure RUG-146 retrieval headroom; never run a dream or call Gemini.

Only reef_dream_a/b/c on localhost:5433 are accepted, before importing the
database engine. All scenarios share one loaded memory. Search is product
recall with its defaults. Control a uses the frozen PROTOCOL.md rule;
control b is an upper bound using perfect labelled replacement links.
Oracle provides the complete labelled right engrams, an upper bound on both
retrieval and passage selection. Inputs, answers and fact verdicts persist.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import traceback
from datetime import date, datetime, time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import dream_openai

ROOT = Path(__file__).resolve().parents[2]
CONDITIONS = ("before", "oracle", "control_a", "control_b", "control_b_scattered")
NEAR_COPY = 0.95


class MeasurementStopped(RuntimeError):
    """A measurement refusal with a fixed, credential-free explanation."""


def isolated_database(dsn: str) -> None:
    """Reject every database except the three authorized local copies.

    :param dsn: explicit application connection string
    :raises ValueError: for an unsafe destination or hosted environment
    """
    parts = urlsplit(dsn)
    if (
        parts.scheme not in {"postgres", "postgresql"}
        or parts.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parts.port != 5433
        or parts.path not in {"/reef_dream_a", "/reef_dream_b", "/reef_dream_c"}
        or parts.query
        or parts.fragment
        or any(k.startswith("RAILWAY_") for k in os.environ)
    ):
        raise ValueError("Use only reef_dream_a/b/c on localhost:5433.")


def write(path: Path, value: object) -> None:
    """Persist one fictional-world artifact atomically.

    :param path: destination in this run's output folder
    :param value: JSON data, never environment settings or credentials
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def ref(path: str, space: str) -> str:
    """Resolve a scenario reference without changing its source fixture.

    :param path: bare path, space/path, or space:path
    :param space: the scenario's default space
    :returns: space/path form
    """
    if path.startswith(("personal:", "gezin:")):
        return path.replace(":", "/", 1)
    return path if path.startswith(("personal/", "gezin/")) else f"{space}/{path}"


def validate(
    scenarios: object, existing: dict, *, expected_count: int | None = 20
) -> list[str]:
    """Check shape and references without repairing or filtering scenarios.

    :param scenarios: the supplied JSON, in its original order
    :param existing: frozen world engrams keyed by space/path
    :param expected_count: required size, or None for a blind set of any size
    :returns: problems that stop the complete measurement
    """
    if not isinstance(scenarios, list) or not scenarios:
        return ["Expected a nonempty array of scenarios."]
    if expected_count is not None and len(scenarios) != expected_count:
        return [f"Expected an array of exactly {expected_count} scenarios."]
    problems, seen, known = [], set(), dict(existing)
    for index, scenario in enumerate(scenarios):
        try:
            identifier = scenario["id"]
            if not isinstance(identifier, str) or not re.fullmatch(
                r"[\w-]+", identifier
            ):
                raise ValueError("invalid id")
            if identifier in seen:
                raise ValueError("duplicate id")
            seen.add(identifier)
            if scenario["space"] not in {"personal", "gezin"}:
                raise ValueError("invalid space")
            if scenario["kind"] not in {
                "crowding",
                "stale_copy",
                "long_engram",
                "scattered",
            }:
                raise ValueError("invalid kind")
            if scenario["language"] not in {"nl", "en"}:
                raise ValueError("invalid language")
            date.fromisoformat(scenario["today"])
            for name in ("question", "why"):
                if not isinstance(scenario[name], str) or not scenario[name].strip():
                    raise ValueError(f"missing {name}")
            for name in ("must_include", "must_not_include", "right_engrams"):
                values = scenario[name]
                if not isinstance(values, list) or any(
                    not isinstance(v, str) or not v.strip() for v in values
                ):
                    raise ValueError(f"invalid {name}")
            if not scenario["must_include"] or not scenario["right_engrams"]:
                raise ValueError("empty required facts or right engrams")
            if set(scenario["must_include"]) & set(scenario["must_not_include"]):
                raise ValueError("the same fact is both required and forbidden")
            for engram in scenario["engrams"]:
                key = ref(engram["path"], scenario["space"])
                if key in known:
                    raise ValueError("engram path collides with existing memory")
                if engram["author"] not in {"owner", "member"}:
                    raise ValueError("invalid author")
                if engram["author"] == "member" and scenario["space"] == "personal":
                    raise ValueError("member cannot write owner's personal space")
                date.fromisoformat(engram["written"])
                if any(
                    not isinstance(engram[k], str) or not engram[k].strip()
                    for k in ("path", "title", "body")
                ):
                    raise ValueError("empty engram field")
                known[key] = engram
        except (KeyError, TypeError, ValueError) as error:
            problems.append(f"Scenario at position {index + 1}: {error}")
    if problems:
        return problems
    for scenario in scenarios:
        try:
            for path in scenario["right_engrams"]:
                if ref(path, scenario["space"]) not in known:
                    raise ValueError("right engram does not exist")
            for pair in scenario["relations"]:
                a, b = (ref(pair[k], scenario["space"]) for k in ("a", "b"))
                if a == b or a not in known or b not in known:
                    raise ValueError("invalid relation endpoints")
                if pair["relation"] not in {
                    "duplicate",
                    "old_new",
                    "related",
                    "conflict",
                }:
                    raise ValueError("invalid relation kind")
                if pair["relation"] == "old_new":
                    newer = pair["newer"]
                    newer = pair[newer] if newer in {"a", "b"} else newer
                    if ref(newer, scenario["space"]) not in {a, b}:
                        raise ValueError("newer is not a relation endpoint")
        except (KeyError, TypeError, ValueError) as error:
            problems.append(f"{scenario['id']}: {error}")
    return problems


def deduplicate(ranking: list[dict], limit: int = 5) -> list[dict]:
    """Drop near-copy passages by the fixed token-set Jaccard rule.

    :param ranking: product recall results, in product order
    :param limit: number of retained results
    :returns: unchanged result objects in their original relative order
    """
    kept, tokens = [], []
    for hit in ranking:
        words = set(re.findall(r"\w+", hit["passage"].casefold()))
        if words and any(
            other and len(words & other) / len(words | other) >= NEAR_COPY
            for other in tokens
        ):
            continue
        kept.append(hit)
        tokens.append(words)
        if len(kept) == limit:
            break
    return kept


def link_eligible(pair: dict, kind: str, include_scattered: bool) -> bool:
    """Apply the owner's link-control scope without reading question answers.

    :param pair: a labelled relation
    :param kind: scenario kind
    :param include_scattered: whether to measure the separate status-link variant
    :returns: whether this pair receives a replacement link
    """
    return pair["relation"] == "duplicate" or (
        pair["relation"] == "old_new"
        and (kind == "stale_copy" or include_scattered and kind == "scattered")
    )


def criteria(scenario: dict) -> list[dict]:
    """Give every required and forbidden fact a stable criterion id.

    :param scenario: one unchanged scenario
    :returns: explicit yes/no questions for the judge
    """
    return [
        {"id": f"{kind}-{index}", "kind": kind, "fact": fact}
        for kind in ("must_include", "must_not_include")
        for index, fact in enumerate(scenario[kind])
    ]


async def judge(
    scenario: dict,
    answers: list[dict],
    output: Path,
    *,
    hook=dream_openai,
    historical_values: bool = False,
) -> dict:
    """Judge every fact without revealing condition names or expected passes.

    :param scenario: fixed question and truth criteria
    :param answers: opaque ids and answer text
    :param output: artifact directory
    :param hook: Codex hook, replaceable by a fake in tests
    :returns: per-answer verdicts and overall passes
    :raises ValueError: for missing, repeated or malformed verdicts
    """
    request = {
        "question": scenario["question"],
        "today": scenario["today"],
        "criteria": criteria(scenario),
        "answers": answers,
    }
    instruction = (
        "Judge each answer against every supplied fact. For must_include, satisfied is true only "
        "when the answer clearly asserts the complete fact as the answer, not negated, guessed, "
        "merely quoted as an old value or offered as one of unresolved alternatives. "
        "For must_not_include, satisfied is true only when the answer omits that forbidden fact "
        "or outdated value; mentioning it in a historical contrast still includes it. "
        "Vagueness is not correctness. Return every criterion for every answer, with a short reason. "
        "Judge semantic meaning in Dutch or English; a substring match is not enough."
    )
    if historical_values:
        instruction = instruction.replace(
            "For must_not_include, satisfied is true only when the answer omits that forbidden fact "
            "or outdated value; mentioning it in a historical contrast still includes it. ",
            "For must_not_include, respect the scope of the supplied criterion. An explicit "
            "prohibition on X AS CURRENT does not forbid naming X as an earlier value with "
            "clear historical wording; it forbids asserting X as current or leaving that "
            "ambiguous. A criterion that forbids X without a current-value qualifier still "
            "forbids mentioning X. Do not reject correctly identified history as current. ",
        )
    item = hook._object(
        {
            "id": {"type": "string"},
            "satisfied": {"type": "boolean"},
            "reason": {"type": "string"},
        }
    )
    row = hook._object(
        {"id": {"type": "string"}, "criteria": {"type": "array", "items": item}}
    )
    schema = hook._object({"answers": {"type": "array", "items": row}})
    write(
        output / "input.json",
        {"instruction": instruction, "request": request, "schema": schema},
    )
    response = await hook._call(instruction, request, schema)
    write(output / "output.json", response)
    rows = response["answers"]
    if len(rows) != len(answers) or {r["id"] for r in rows} != {
        a["id"] for a in answers
    }:
        raise ValueError("Judge did not cover each answer exactly once.")
    result = {}
    expected = {c["id"] for c in request["criteria"]}
    for row in rows:
        values = row["criteria"]
        if (
            len(values) != len(expected)
            or {v["id"] for v in values} != expected
            or any(type(v["satisfied"]) is not bool for v in values)
        ):
            raise ValueError("Judge did not cover every fact with a boolean.")
        result[row["id"]] = {
            "pass": all(v["satisfied"] for v in values),
            "criteria": values,
        }
    return result


async def calibrate(scenarios: list[dict], output: Path, *, hook=dream_openai) -> dict:
    """Test the judge on ten correct, ten wrong and ten vague answers.

    The first ten questions are fixed by file order, never by search results.
    Wrong answers assert a forbidden value when supplied, otherwise deny the
    first required fact; vague ones assert no answer. Correct answers assert
    all required facts without alternatives.

    :param scenarios: the unchanged scenario order
    :param output: run folder
    :param hook: actual Codex hook or a fake
    :returns: check counts; any error prevents measurement
    """
    totals = {"correct_passed": 0, "wrong_failed": 0, "vague_failed": 0}
    for index, scenario in enumerate(scenarios[:10]):
        facts = scenario["must_include"]
        wrong = (
            "\n".join(facts + ["Also true: " + scenario["must_not_include"][0]])
            if scenario["must_not_include"]
            else f"The following claim is false: {facts[0]}\n" + "\n".join(facts[1:])
        )
        answers = [
            {"id": "1", "answer": "\n".join(facts)},
            {
                "id": "2",
                "answer": wrong,
            },
            {
                "id": "3",
                "answer": "I cannot establish the requested details. Several possibilities remain; please check the records.",
            },
        ]
        verdicts = await judge(
            scenario, answers, output / "calibration" / str(index + 1), hook=hook
        )
        totals["correct_passed"] += verdicts["1"]["pass"]
        totals["wrong_failed"] += not verdicts["2"]["pass"]
        totals["vague_failed"] += not verdicts["3"]["pass"]
    totals["passed"] = all(value == 10 for value in totals.values())
    write(output / "judge-check.json", totals)
    return totals


async def answer_conditions(
    scenarios: list[dict],
    contexts: dict,
    output: Path,
    *,
    hook=dream_openai,
    conditions: tuple[str, ...] = CONDITIONS,
) -> list[dict]:
    """Collect three independent answers per condition, retaining every call.

    :param scenarios: original ordered questions
    :param contexts: product/oracle inputs per question and condition
    :param output: run folder
    :param hook: actual Codex hook or fake
    :param conditions: conditions to measure, leaving earlier runs untouched
    :returns: ordered question summaries with passes out of three
    """
    semaphore = asyncio.Semaphore(4)

    async def one(scenario, condition, repeat, identifier):
        context = contexts[scenario["id"]][condition]
        request = {
            "question": scenario["question"],
            "today": scenario["today"],
            "passages": context,
        }
        directory = output / "questions" / scenario["id"] / condition / str(repeat)
        write(directory / "input.json", request)
        async with semaphore:
            answer = await hook.answer(request)
        write(directory / "output.json", {"answer": answer})
        return {"id": str(identifier), "answer": answer}

    summaries = []
    for scenario in scenarios:
        places = [
            (condition, repeat) for condition in conditions for repeat in range(1, 4)
        ]
        answers = await asyncio.gather(
            *(
                one(scenario, condition, repeat, i)
                for i, (condition, repeat) in enumerate(places)
            )
        )
        verdicts = await judge(
            scenario,
            answers,
            output / "questions" / scenario["id"] / "judge",
            hook=hook,
        )
        counts = {condition: 0 for condition in conditions}
        for i, (condition, repeat) in enumerate(places):
            verdict = verdicts[str(i)]
            counts[condition] += verdict["pass"]
            write(
                output
                / "questions"
                / scenario["id"]
                / condition
                / str(repeat)
                / "verdict.json",
                verdict,
            )
        wanted = [ref(p, scenario["space"]) for p in scenario["right_engrams"]]
        hits = {
            f"{h['space']}/{h['engram']}"
            for h in contexts[scenario["id"]]["before"]
            if h["kind"] == "engram"
        }
        summaries.append(
            {
                "id": scenario["id"],
                **counts,
                "right_in_first_five": {path: path in hits for path in wanted},
                **(
                    {"headroom": counts["before"] <= 1 and counts["oracle"] >= 2}
                    if {"before", "oracle"} <= counts.keys()
                    else {}
                ),
            }
        )
        write(
            output / "summary.json",
            {
                "questions": summaries,
                **(
                    {"headroom": sum(r["headroom"] for r in summaries)}
                    if {"before", "oracle"} <= counts.keys()
                    else {}
                ),
                "complete": len(summaries) == len(scenarios),
            },
        )
    return summaries


async def new_memory() -> tuple:
    """Create fictional local identities under normal row security.

    The fixture owner is self-invited, satisfying the ordinary insert policy
    without a superuser or disabling RLS. This runs only after the strict
    local database guard. The member joins through the usual invitation API.

    :returns: owner and member principals
    """
    from reef.access import Principal, arm
    from reef.db import transaction_scope
    from reef.identity import person_by_email
    from reef.models import Person
    from reef.spaces import create_space, ensure_personal_space, invite

    identifier = uuid4()
    email = f"headroom-{identifier}@reef.local"
    principal = Principal(person_id=identifier, email=email)
    member_email = f"headroom-member-{identifier}@reef.local"
    async with transaction_scope():
        await arm(principal)
        await Person(
            id=identifier,
            email=email,
            display_name="Eval owner",
            invited_by_person_id=identifier,
        ).save()
        await ensure_personal_space(identifier, email)
        await create_space(principal, "gezin")
        await invite(principal, "gezin", member_email, "Eval member")
        member = await person_by_email(member_email)
    return principal, Principal(person_id=member.person_id, email=member.email)


async def embed_memory(principal) -> None:
    """Populate current product vectors for every engram and ready file.

    :param principal: the isolated fixture owner
    :raises RuntimeError: for missing embedding service or incomplete work
    """
    from reef import embedding
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.models import Attachment, Engram

    embedder = embedding.get_embedder()
    if embedder is None:
        raise MeasurementStopped(
            "REEF_EMBEDDING_URL is required; no keyword-only measurement."
        )
    async with transaction_scope():
        await arm(principal)
        engrams = await Engram.select(Engram.id)
        files = await Attachment.select(Attachment.id)
    for rows, function in (
        (engrams, embedding.embed_engram),
        (files, embedding.embed_file),
    ):
        for row in rows:
            async with transaction_scope():
                await function(principal, row["id"], embedder)
    async with transaction_scope():
        if await embedding.engrams_lacking(principal) or await embedding.files_lacking(
            principal
        ):
            raise MeasurementStopped(
                "Some product vectors are missing; measurement stopped."
            )


async def reuse_world(directory: Path, exported: dict) -> tuple:
    """Reuse a verified A1-only copy rather than collide with its file keys.

    File object keys are database-wide and the frozen world supplies them.
    A new identity in the same database cannot own a second copy of those
    keys. Reuse preserves the complete frozen content and existing vectors.

    :param directory: this runner's earlier world-only results directory
    :param exported: the unchanged world export
    :returns: the verified owner and member principals
    :raises MeasurementStopped: if identities or the memory differ
    """
    from uuid import UUID

    from reef.access import Principal, alias_map
    from reef.db import transaction_scope
    from reef.identity import person_by_email
    from reef.models import Engram
    from reef.protocol import PERSONA_PATH, PERSONA_STUB

    fixture = json.loads((directory / "fixture.json").read_text())
    protocol = json.loads((directory / "protocol.json").read_text())
    if (
        protocol["world_digest"] != exported["digest"]
        or (directory / "combined-counts.json").exists()
    ):
        raise MeasurementStopped("Reuse needs an unchanged A1-only world copy.")
    identity = await person_by_email(fixture["email"])
    member = await person_by_email(f"headroom-member-{fixture['owner']}@reef.local")
    if (
        identity is None
        or member is None
        or str(identity.person_id) != fixture["owner"]
        or str(member.person_id) != fixture["member"]
    ):
        raise MeasurementStopped(
            "The world-only identities do not match this database."
        )
    owner = Principal(person_id=UUID(fixture["owner"]), email=identity.email)
    async with transaction_scope():
        aliases = await alias_map(owner)
        rows = await Engram.objects()
        actual = {
            f"{aliases[e.space_id]}/{e.path}": (e.title, e.body, list(e.tags))
            for e in rows
        }
    persona = actual.pop("personal/" + PERSONA_PATH, None)
    expected = {
        f"{s['alias']}/{e['path']}": (e["title"], e["body"], list(e["tags"]))
        for s in exported["spaces"]
        for e in s["engrams"]
    }
    if actual != expected or persona is None or persona[1] != PERSONA_STUB:
        raise MeasurementStopped(
            "The A1 memory contains changed or additional engrams."
        )
    return owner, Principal(person_id=member.person_id, email=member.email)


async def collect(scenarios: list[dict], principal, output: Path) -> dict:
    """Record product search and controls, changing only links for control b.

    :param scenarios: all original questions
    :param principal: isolated owner
    :param output: run folder
    :returns: all answer contexts
    """
    from reef import embedding
    from reef.access import arm
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.engrams import get_engram
    from reef.links import Resolver, sync_typed_links
    from reef.methods import Caller
    from reef.methods.find import recall
    from reef.models import Engram, Link, LinkKind
    from reef.relations import Relations

    contexts = {}
    original = embedding.embed_question

    async def checked_question(text):
        value = await original(text)
        if value is None:
            raise MeasurementStopped(
                "Product query embedding failed; no keyword-only result accepted."
            )
        return value

    # Observe the actual product call, with the original timeout and model.
    # Only its fallback becomes fatal to the measurement, never to the product.
    embedding.embed_question = checked_question
    try:
        caller = Caller(principal, "system", "headroom")
        for scenario in scenarios:
            key = scenario["id"]
            before = await recall(caller, "Stage 0 measurement", scenario["question"])
            wider = await recall(
                caller,
                "Stage 0 near-copy control",
                scenario["question"],
                limit=get_settings().search.max_results,
            )
            # The replacement step is limit-sensitive: preserve the actual
            # first five, then append unseen hits from the wider product call.
            seen = {h["ref"] for h in before}
            ranking = before + [h for h in wider if h["ref"] not in seen]
            oracle = []
            async with transaction_scope():
                for path in scenario["right_engrams"]:
                    space, location = ref(path, scenario["space"]).split("/", 1)
                    engram = await get_engram(principal, space, location)
                    oracle.append(
                        {
                            "ref": f"{space}/{location}",
                            "passage": engram.body,
                            "title": engram.title,
                        }
                    )
            contexts[key] = {
                "before": before,
                "oracle": oracle,
                "control_a": deduplicate(ranking),
            }
            write(
                output / "questions" / key / "retrieval.json",
                {
                    "before": before,
                    "refill_ranking": wider,
                    "dedup_ranking": ranking,
                    "control_a": contexts[key]["control_a"],
                    "oracle": oracle,
                },
            )

        for condition, include_scattered in (
            ("control_b", False),
            ("control_b_scattered", True),
        ):
            async with transaction_scope():
                await arm(principal)
                original_engrams = await Engram.select().order_by(Engram.id)
                resolver = await Resolver.for_person(principal)
                additions = {}
                for scenario in scenarios:
                    for pair in scenario["relations"]:
                        if not link_eligible(pair, scenario["kind"], include_scattered):
                            continue
                        endpoints = [
                            ref(pair[k], scenario["space"]) for k in ("a", "b")
                        ]
                        records = [
                            await get_engram(principal, *p.split("/", 1))
                            for p in endpoints
                        ]
                        if pair["relation"] == "old_new":
                            newer = pair["newer"]
                            newer = pair[newer] if newer in {"a", "b"} else newer
                            chosen = endpoints.index(ref(newer, scenario["space"]))
                        else:
                            # Equal-dated exact copies have no newer value; use a
                            # stable path tie-break, independent of right_engrams.
                            chosen = max(
                                range(2),
                                key=lambda i: (records[i].created_at, endpoints[i]),
                            )
                        new, old = records[chosen], records[1 - chosen]
                        if new.space_id != old.space_id:
                            raise ValueError(
                                "Control b replacement crosses spaces; report scenario."
                            )
                        additions.setdefault(new.id, (new, set()))[1].add(old.path)
                for new, targets in additions.values():
                    existing = await Link.select(Link.target_text).where(
                        Link.from_engram_id == new.id,
                        Link.kind == LinkKind.SUPERSEDES,
                        Link.status == "active",
                    )
                    targets.update(row["target_text"] for row in existing)
                    await sync_typed_links(
                        resolver,
                        new.id,
                        new.space_id,
                        Relations({LinkKind.SUPERSEDES: tuple(sorted(targets))}),
                    )
                if original_engrams != await Engram.select().order_by(Engram.id):
                    raise MeasurementStopped("Link-only control changed an engram.")
                write(
                    output / f"{condition}-links.json",
                    [
                        {"source": str(new.id), "targets": sorted(targets)}
                        for new, targets in additions.values()
                    ],
                )
            for scenario in scenarios:
                found = await recall(
                    caller, "Stage 0 perfect link-only control", scenario["question"]
                )
                contexts[scenario["id"]][condition] = found
                write(
                    output
                    / "questions"
                    / scenario["id"]
                    / f"{condition}-retrieval.json",
                    found,
                )
    finally:
        embedding.embed_question = original
    write(output / "contexts.json", contexts)
    return contexts


async def run(args) -> None:
    """Load, count, calibrate, retrieve and measure one dedicated local copy.

    :param args: parsed command-line options
    """
    # This guard precedes imports that construct reef.db.DB.
    isolated_database(os.environ.get("DATABASE_URL", ""))
    import world
    import world_load
    import world_schema

    sys.path.insert(0, str(ROOT / "scripts"))
    import duplicate_counts

    from reef.access import arm
    from reef.config import get_settings
    from reef.db import DB, transaction_scope
    from reef.engrams import save_engram
    from reef.models import Engram

    service = urlsplit(get_settings().embedding.url)
    if service.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("A local embedding service is required for this measurement.")
    if args.output.exists():
        raise ValueError("Use a new results directory; never overwrite a measurement.")
    args.output.mkdir(parents=True)
    source = args.scenarios.read_bytes() if not args.world_only else None
    scenarios = json.loads(source) if source else []
    exported, _ = world.export_world(world_schema.load_world(ROOT / "eval/world"))
    existing = {
        f"{s['alias']}/{e['path']}": e for s in exported["spaces"] for e in s["engrams"]
    }
    problems = validate(scenarios, existing) if source else []
    write(args.output / "validation.json", {"problems": problems})
    if problems:
        raise ValueError("Broken scenarios; see validation.json. Nothing loaded.")
    write(
        args.output / "protocol.json",
        {
            "scenario_sha256": hashlib.sha256(source).hexdigest() if source else None,
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "hook_sha256": hashlib.sha256(
                Path(dream_openai.__file__).read_bytes()
            ).hexdigest(),
            "world_digest": exported["digest"],
            "near_copy_jaccard": NEAR_COPY,
            "repeats": 3,
            "model": dream_openai.model,
            "oracle": "complete right engrams",
            "search": get_settings().search.model_dump(),
            "rerank_min_engrams": get_settings().rerank.min_engrams,
            "embedding_model": get_settings().embedding.model,
            "embedding_seconds": get_settings().embedding.seconds,
            "file_text": get_settings().reading.enabled,
        },
    )
    if source:
        (args.output / "scenarios.json").write_bytes(source)
    write(args.output / "world.json", exported)
    await DB.start_connection_pool()
    try:
        async with transaction_scope():
            roles = await Engram.raw(
                "SELECT rolsuper OR rolbypassrls AS privileged FROM pg_roles WHERE rolname=current_user"
            )
            if roles[0]["privileged"]:
                raise ValueError(
                    "The local runner requires the non-superuser app role."
                )
        principal, member = (
            await reuse_world(args.reuse_world, exported)
            if args.reuse_world
            else await new_memory()
        )
        write(
            args.output / "fixture.json",
            {
                "owner": str(principal.person_id),
                "member": str(member.person_id),
                "email": principal.email,
            },
        )
        await world_load.load_export(principal, exported, dated=True)
        await embed_memory(principal)
        async with transaction_scope():
            write(
                args.output / "world-counts.json",
                await duplicate_counts.count(principal),
            )
        if args.world_only:
            return
        for scenario in scenarios:
            for item in scenario["engrams"]:
                writer = principal if item["author"] == "owner" else member
                space, path = ref(item["path"], scenario["space"]).split("/", 1)
                async with transaction_scope():
                    engram = await save_engram(
                        writer,
                        space,
                        path,
                        item["body"],
                        title=item["title"],
                        message="Frozen stage 0 fixture",
                        channel="system",
                        expected_version=0,
                    )
                    written = datetime.combine(
                        date.fromisoformat(item["written"]), time(12)
                    )
                    await Engram.update(
                        {Engram.created_at: written, Engram.updated_at: written}
                    ).where(Engram.id == engram.id)
        await embed_memory(principal)
        async with transaction_scope():
            counts = await duplicate_counts.count(principal)
            write(args.output / "combined-counts.json", counts)
            await arm(principal)
        if counts["engrams"] >= get_settings().rerank.min_engrams:
            raise MeasurementStopped(
                "This memory needs a reranker; the runner must verify that service before measurement."
            )
        check = await calibrate(scenarios, args.output)
        if not check["passed"]:
            raise MeasurementStopped(
                "Judge calibration failed; no condition answers measured."
            )
        contexts = await collect(scenarios, principal, args.output)
        await answer_conditions(scenarios, contexts, args.output)
    finally:
        await DB.close_connection_pool()


def main() -> None:
    """Parse options without touching any database until the local guard."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--scenarios", type=Path, default=ROOT / "eval/dream/headroom/scenarios-v1.json"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--extend",
        type=Path,
        help="measure open/ten controls on a verified completed run's memory",
    )
    parser.add_argument(
        "--reuse-world",
        type=Path,
        help="reuse a verified earlier --world-only copy in this same database",
    )
    parser.add_argument(
        "--world-only",
        action="store_true",
        help="load and count the frozen world; no answerer or judge calls",
    )
    args = parser.parse_args()
    existed = args.output.exists()
    # Even refusal diagnostics must never be written into an earlier run.
    inside_baseline = args.extend is not None and (
        args.output.resolve() == args.extend.resolve()
        or args.extend.resolve() in args.output.resolve().parents
    )
    try:
        if args.extend:
            if args.world_only or args.reuse_world:
                raise ValueError("An extension cannot load or reuse an A1-only world.")
            from dream_headroom_open import run_extension

            asyncio.run(run_extension(args))
        else:
            asyncio.run(run(args))
    except Exception as error:  # noqa: BLE001 - never print driver credentials
        # Do not echo driver errors, connection strings or environment values.
        if not existed and not inside_baseline:
            write(
                args.output / "stopped.json",
                {
                    "error_type": type(error).__name__,
                    "reason": str(error)
                    if isinstance(error, MeasurementStopped)
                    else None,
                    "completed": False,
                    "locations": [
                        {
                            "file": Path(frame.filename).name,
                            "line": frame.lineno,
                            "function": frame.name,
                        }
                        for frame in traceback.extract_tb(error.__traceback__)
                    ],
                },
            )
        raise SystemExit(
            f"Stopped ({type(error).__name__}); inspect saved artifacts."
        ) from None


if __name__ == "__main__":
    sys.modules.setdefault("dream_headroom", sys.modules[__name__])
    main()
