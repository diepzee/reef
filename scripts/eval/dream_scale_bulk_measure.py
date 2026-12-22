"""Private imports and product probes; only explicitly numeric summaries escape."""

import argparse
import json
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median, quantiles
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import dream_scale as scale
import dream_scale_assistant_runtime as assistant
import dream_scale_bulk as bulk
import dream_scale_runtime as base

from reef import embedding, engrams, rerank, usage
from reef.access import Principal, alias_map, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.indexfields import reference_targets
from reef.links import parse_target
from reef.methods import Caller, find
from reef.methods.share import write_persona
from reef.models import Engram, EngramAccess, Person, Revision
from reef.spaces import create_space, ensure_personal_space


def remap(body: str, alias: str, destinations: dict[str, str]) -> str:
    """Remap fictional wiki targets, leaving code and display labels untouched.

    :param body: wholly fictional Markdown
    :param alias: original fictional space alias
    :param destinations: kind-preserving aliases in the measured account
    :returns: body whose links point into the combined fictional namespace
    """
    targets = set(reference_targets(body))
    fence = None
    result = []
    for line in body.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            fence = None if fence == marker else marker if fence is None else fence
            result.append(line)
            continue
        if fence:
            result.append(line)
            continue
        pieces = re.split(r"(`+[^`]*`+)", line)
        for i in range(0, len(pieces), 2):

            def replace(match: re.Match) -> str:
                """Transform only a target recognized by the product parser.

                :param match: one fictional wiki link
                :returns: mapped link with its optional display text
                """
                target, separator, label = match[1].partition("|")
                target = target.strip()
                if target not in targets:
                    return match[0]
                target_alias, path = parse_target(target)
                if path == "meta/persona.md":
                    raise scale.PilotError("Fiction link to excluded persona")
                fragment = "#" + target.split("#", 1)[1] if "#" in target else ""
                source_alias = target_alias or alias
                if source_alias not in destinations:
                    raise scale.PilotError("Unknown fictional link space")
                destination = destinations[source_alias]
                prefix = destination + ":" if destination != destinations[alias] else ""
                return f"[[{prefix}bulk/{source_alias}/{path}{fragment}{separator}{label}]]"

            pieces[i] = re.sub(r"\[\[([^\]]+)\]\]", replace, pieces[i])
        result.append("".join(pieces))
    return "".join(result)


def numeric(value: object) -> bool:
    """Reject strings in public aggregate values, including deeply nested ones.

    :param value: proposed aggregate
    :returns: whether all leaves are numbers, booleans or null
    """
    if isinstance(value, dict):
        return all(isinstance(k, str) and numeric(v) for k, v in value.items())
    if isinstance(value, list):
        return all(numeric(v) for v in value)
    return value is None or isinstance(value, (bool, int, float))


def times(values: list[float]) -> dict:
    """Keep the first request separately and describe all saved latencies.

    :param values: original elapsed seconds without timing retries
    :returns: numeric summary
    """
    return {
        "n": len(values),
        "first": values[0] if values else None,
        "median": median(values) if values else None,
        "p95": quantiles(values, n=100, method="inclusive")[94]
        if len(values) > 1
        else values[0]
        if values
        else None,
        "max": max(values, default=None),
        "subsequent_median": median(values[1:]) if len(values) > 1 else None,
    }


async def owner(folder: Path, spaces: list[dict]) -> Principal:
    """Create one made-up measured account with exactly the supplied aliases.

    :param folder: private identity directory
    :param spaces: private alias map, never returned publicly
    :returns: new local principal
    """
    marker = folder / "identity.json"
    if not marker.exists():
        identifier = str(uuid4())
        scale.write(
            marker, {"id": identifier, "email": f"measured-{identifier}@reef.example"}
        )
    identity = scale.read(marker)
    principal = Principal(person_id=UUID(identity["id"]), email=identity["email"])
    async with transaction_scope():
        await arm(principal)
        if not await Person.exists().where(Person.id == principal.person_id):
            await Person(
                id=principal.person_id,
                email=principal.email,
                display_name="Fictional measured account",
                invited_by_person_id=principal.person_id,
            ).save()
            await ensure_personal_space(principal.person_id, principal.email)
            for space in spaces:
                if space["kind"] == "personal":
                    if space["alias"] != "personal":
                        raise scale.PilotError("Unsupported personal alias")
                else:
                    await create_space(principal, space["alias"])
        aliases = await alias_map(principal)
        if set(aliases.values()) != {s["alias"] for s in spaces}:
            raise scale.PilotError("Measured aliases differ from source aliases")
    return principal


async def import_one(principal: Principal, alias: str, row: dict) -> Engram:
    """Build product links, sections and jobs without importing real identities.

    :param principal: made-up local owner
    :param alias: preserved source alias or personal fiction namespace
    :param row: source current body and metadata, kept private
    :returns: local engram
    """
    stamp = datetime.fromisoformat(row["updated_at"]).replace(tzinfo=None)
    async with transaction_scope():
        await arm(principal)
        old = await engrams.get_engram(principal, alias, row["path"])
        if (
            old
            and old.updated_at == stamp
            and old.created_at
            == datetime.fromisoformat(row["created_at"]).replace(tzinfo=None)
            and (old.body, old.title, old.tags)
            == (row["body"], row["title"], row["tags"])
        ):
            return old
        with patch.object(engrams, "_now", lambda: stamp):
            if row["path"] == "meta/persona.md":
                if alias != "personal":
                    raise scale.PilotError("Persona outside personal space")
                saved = await write_persona(
                    principal,
                    row["body"],
                    "Local benchmark import",
                    channel="person",
                    expected_version=old.version if old else 0,
                )
                # The dedicated instruction primitive owns the protected body.
                # Restore exported display metadata afterwards; no original author.
                await Engram.update(
                    {Engram.title: row["title"], Engram.tags: row["tags"]}
                ).where(Engram.id == saved.id)
                await Revision.update(
                    {Revision.title: row["title"], Revision.tags: row["tags"]}
                ).where(Revision.engram_id == saved.id)
            else:
                saved = await engrams.save_engram(
                    principal,
                    alias,
                    row["path"],
                    row["body"],
                    title=row["title"],
                    tags=row["tags"],
                    expected_version=old.version if old else 0,
                    message="Local benchmark import",
                    channel="person",
                    via=None,
                    allow_private_copy=True,
                )
        await Engram.update(
            {
                Engram.created_at: datetime.fromisoformat(row["created_at"]).replace(
                    tzinfo=None
                )
            }
        ).where(Engram.id == saved.id)
        if saved.body != row["body"]:
            raise scale.PilotError("Product import altered a source body")
        return saved


async def load(
    principal: Principal,
    source: dict,
    spaces: list[dict],
    args: argparse.Namespace,
    folder: Path,
) -> tuple[dict, set[str]]:
    """Load current real and optional fictional bodies, preserving the real refs.

    :param principal: dedicated local owner
    :param source: private export
    :param spaces: original alias mapping
    :param args: checkpoint options
    :param folder: private checkpoint
    :returns: private source map and fictional result refs
    """
    aliases = {s["space_id"]: s["alias"] for s in spaces}
    mapped = {}
    for row in source["engrams"]:
        alias = aliases[row["space_id"]]
        e = await import_one(principal, alias, row)
        mapped[row["id"]] = {
            "ref": f"{alias}/{row['path']}",
            "local_id": str(e.id),
            "original_version": row["version"],
        }
    fictional: set[str] = set()
    if args.checkpoint:
        shared = [s["alias"] for s in spaces if s["kind"] == "shared"]
        if len(shared) != 1:
            raise scale.PilotError(
                "This fixture needs one personal and one shared space"
            )
        # The writer's owner() creates personal and gezin. Keep their access
        # boundaries when importing, including shared-to-personal link refusals.
        destinations = {"personal": "personal", "gezin": shared[0]}
        checkpoint = args.output / "checkpoints" / str(args.checkpoint)
        snapshot, metadata = (
            scale.read(checkpoint / "snapshot.json"),
            scale.read(checkpoint / "metadata.json"),
        )
        for ref, row in snapshot.items():
            alias, path = ref.split("/", 1)
            if path == "meta/persona.md":
                continue
            if alias not in destinations:
                raise scale.PilotError("Unknown fictional source space")
            destination = destinations[alias]
            new_path = f"bulk/{alias}/{path}"
            target = f"{destination}/{new_path}"
            if target in {m["ref"] for m in mapped.values()}:
                raise scale.PilotError("Fiction namespace collides with real ref")
            await import_one(
                principal,
                destination,
                {
                    **row,
                    **metadata[ref],
                    "path": new_path,
                    "body": remap(row["body"], alias, destinations),
                },
            )
            fictional.add(target)
        if len(fictional) != args.checkpoint:
            raise scale.PilotError("Checkpoint count differs from snapshot")
    # Refuse stale imports, including fictional deletions between checkpoints;
    # they need an explicit product deletion rather than silently polluting ranks.
    live = await base.snapshot(principal)
    expected = {m["ref"] for m in mapped.values()} | fictional
    if set(live) != expected:
        raise scale.PilotError("Measured memory has unexpected or missing engrams")
    for row in source["engrams"]:
        if live[mapped[row["id"]]["ref"]]["body"] != row["body"]:
            raise scale.PilotError("Real body changed during combined import")
    async with transaction_scope():
        await arm(principal)
        await EngramAccess.delete().where(EngramAccess.person_id == principal.person_id)
    await assistant.ready(principal, folder)
    scale.write(folder / "source-map.json", mapped)
    return mapped, fictional


async def probe(
    principal: Principal,
    probes: list[dict],
    fictional: set[str],
    folder: Path,
    clock: str,
) -> list[dict]:
    """Save product responses and observable service decisions once per probe.

    :param principal: measured account
    :param probes: frozen private known-item queries
    :param fictional: exact imported fictional refs
    :param folder: private checkpoint
    :param clock: fixed activation timestamp
    :returns: private per-query records
    """
    caller = Caller(principal, "assistant", None)
    rows = []
    original_embed, original_rank = embedding.embed_question, rerank.rerank
    counters: Counter = Counter()

    async def checked(text: str) -> tuple[str, list[float]]:
        """Require the product query vector, without changing its timeout.

        :param text: private query
        :returns: product embedding
        """
        counters["embedding_calls"] += 1
        value = await original_embed(text)
        if value is None:
            raise scale.PilotError(
                "Query embedding failed; no word-only fallback accepted"
            )
        return value

    async def ranked(query: str, documents: list[str]) -> list[float] | None:
        """Observe unchanged product fallback behavior.

        :param query: private query
        :param documents: product passages
        :returns: unchanged scores or fallback
        """
        counters["rerank_calls"] += 1
        value = await original_rank(query, documents)
        counters["rerank_fallbacks" if value is None else "rerank_successes"] += 1
        return value

    with (
        patch.object(embedding, "embed_question", checked),
        patch.object(rerank, "rerank", ranked),
        patch.object(
            usage,
            "_ACTIVATION_SQL",
            usage._ACTIVATION_SQL.replace("LOCALTIMESTAMP", f"TIMESTAMP '{clock}'"),
        ),
        patch.object(usage, "current_session_id", lambda: None),
    ):
        for i, item in enumerate(probes):
            for limit in (5, 20):
                target = folder / "probes" / f"{i:03}-{limit}.json"
                if target.exists():
                    row = scale.read(target)
                    if row["probe"] != item:
                        raise scale.PilotError("Saved probe input changed")
                    rows.append(row)
                    continue
                counters.clear()
                resting = not rerank.wanted()
                start = time.perf_counter()
                hits = await find.recall(
                    caller, "Known-item benchmark", item["query"], None, limit
                )
                row = {
                    "probe": item,
                    "limit": limit,
                    "hits": hits,
                    "rank": next(
                        (n + 1 for n, h in enumerate(hits) if h["ref"] == item["ref"]),
                        None,
                    ),
                    "seconds": time.perf_counter() - start,
                    "fictional_hits": sum(h["ref"] in fictional for h in hits),
                    "near_pairs": len(scale.near_pairs(hits)),
                    "services": dict(counters),
                    "reranker_resting": resting,
                }
                scale.write(target, row)
                rows.append(row)
    return rows


async def index_measure(principal: Principal, folder: Path) -> dict:
    """Measure actual index expansion without exposing any line publicly.

    :param principal: measured owner
    :param folder: private results
    :returns: numeric index diagnostics
    """
    marker = folder / "index.json"
    if marker.exists():
        return scale.read(marker)["numbers"]
    caller = Caller(principal, "assistant", None)
    start = time.perf_counter()
    index = await find.load_index(caller, "Known-item benchmark index")
    seconds = time.perf_counter() - start
    listed = {
        f"{s['alias']}/{line.split(' | ')[0]}"
        for s in index["spaces"]
        for line in s["engrams"]
    }
    seen, visited, expansions = set(listed), set(), []
    queue = [
        (s["alias"], line.split(" | ")[0])
        for s in index["spaces"]
        for line in s.get("folders", [])
    ]
    while queue:
        alias, name = queue.pop(0)
        if (alias, name) in visited:
            continue
        visited.add((alias, name))
        start = time.perf_counter()
        payload = await find.load_index(caller, "Expand benchmark index", alias, name)
        expansions.append({"payload": payload, "seconds": time.perf_counter() - start})
        for s in payload["spaces"]:
            seen.update(f"{s['alias']}/{line.split(' | ')[0]}" for line in s["engrams"])
            queue.extend(
                (s["alias"], line.split(" | ")[0]) for line in s.get("folders", [])
            )
    numbers = {
        "listed": len(listed),
        "reachable": len(seen),
        "spaces": len(index["spaces"]),
        "expansions": len(expansions),
        "chars_with_protocol": len(json.dumps(index, ensure_ascii=False)),
        "index_chars": len(
            json.dumps(
                {k: v for k, v in index.items() if k != "operating_protocol"},
                ensure_ascii=False,
            )
        ),
        "seconds": seconds,
        "expansion_seconds": sum(x["seconds"] for x in expansions),
        "expanded_chars": sum(
            len(json.dumps(x["payload"], ensure_ascii=False)) for x in expansions
        ),
        "notice": bool(index.get("notice")),
    }
    scale.write(
        marker, {"payload": index, "expansions": expansions, "numbers": numbers}
    )
    return numbers


def aggregate(rows: list[dict], baseline: list[dict]) -> dict:
    """Construct only fixed-key numeric counters from private results.

    :param rows: private current results
    :param baseline: private baseline results
    :returns: public-safe aggregate
    """
    result = {}
    for kind in ("title", "heading"):
        result[kind] = {}
        for limit in (5, 20):
            selected = [
                r for r in rows if r["probe"]["kind"] == kind and r["limit"] == limit
            ]
            old = {
                r["probe"]["id"]: r
                for r in baseline
                if r["probe"]["kind"] == kind and r["limit"] == limit
            }
            current = {r["probe"]["id"] for r in selected if r["rank"] is not None}
            prior = {key for key, r in old.items() if r["rank"] is not None}
            result[kind][str(limit)] = {
                "probes": len(selected),
                "found": len(current),
                "kept_from_baseline": len(current & prior),
                "lost_from_baseline": len(prior - current),
                "gained_from_baseline": len(current - prior),
                "fictional_hits": sum(r["fictional_hits"] for r in selected),
                "near_copy_pairs": sum(r["near_pairs"] for r in selected),
                "seconds": times([r["seconds"] for r in selected]),
            }
    counts = Counter()
    for row in rows:
        counts.update(row["services"])
    result["services"] = {
        key: counts[key]
        for key in (
            "embedding_calls",
            "rerank_calls",
            "rerank_successes",
            "rerank_fallbacks",
        )
    }
    result["services"]["rested_queries"] = sum(r["reranker_resting"] for r in rows)
    return result


async def run(args: argparse.Namespace) -> None:
    """Import and measure inside the private output boundary, resumably.

    :param args: validated private/checkpoint paths
    """
    root = args.private_output
    if any(
        urlsplit(url).hostname not in scale.LOCAL
        for url in (get_settings().embedding.url, get_settings().rerank.url)
    ):
        raise scale.PilotError("Both services must be local")
    source = scale.read(bulk.SOURCE / "export.json")
    spaces = scale.read(bulk.SOURCE / "spaces.json")
    if {r["space_id"] for r in source["engrams"]} != {
        s["space_id"] for s in spaces
    } or sum(s["kind"] == "personal" for s in spaces) != 1:
        raise scale.PilotError("Incomplete original space mapping")
    inputs = {
        "source": scale.digest(source),
        "spaces": scale.digest(spaces),
        "protocol": scale.digest(bulk.PROTOCOL.read_text()),
        "search": get_settings().search.model_dump(),
        "rerank": get_settings().rerank.model_dump(),
        "embedding_model": get_settings().embedding.model,
    }
    marker = root / "manifest.json"
    if marker.exists() and scale.read(marker) != inputs:
        raise scale.PilotError("Private source, protocol or settings changed")
    scale.write(marker, inputs)
    account = root / ("baseline" if args.checkpoint == 0 else "combined")
    folder = root / "checkpoints" / str(args.checkpoint)
    folder.mkdir(parents=True, exist_ok=True)
    account.mkdir(parents=True, exist_ok=True)
    if (folder / "aggregate.json").exists():
        return
    await base.prepare(account)
    try:
        principal = await owner(account, spaces)
        mapped, fictional = await load(principal, source, spaces, args, folder)
        probes = []
        for row in sorted(source["engrams"], key=lambda x: x["id"]):
            for kind, query in (
                ("title", row["title"]),
                ("heading", bulk.middle_heading(row["body"])),
            ):
                if query:
                    probes.append(
                        {
                            "id": row["id"],
                            "kind": kind,
                            "ref": mapped[row["id"]]["ref"],
                            "query": query,
                        }
                    )
        probe_file = root / "frozen-probes.json"
        if probe_file.exists() and scale.read(probe_file) != probes:
            raise scale.PilotError("Frozen probes changed")
        scale.write(probe_file, probes)
        clock = max(
            [
                datetime.fromisoformat(r["updated_at"]).replace(tzinfo=None)
                for r in source["engrams"]
            ]
            + [datetime.fromisoformat(bulk.life()[-1]["date"] + "T18:00:00")]
        ).isoformat()
        index = await index_measure(principal, folder)
        rows = await probe(principal, probes, fictional, folder, clock)
        baseline = (
            rows
            if args.checkpoint == 0
            else [
                scale.read(p)
                for p in sorted((root / "checkpoints/0/probes").glob("*.json"))
            ]
        )
        summary = aggregate(rows, baseline)
        summary.update(
            index=index,
            real_engrams=len(source["engrams"]),
            bulk_engrams=len(fictional),
            missing_heading_probes=sum(
                bulk.middle_heading(r["body"]) is None for r in source["engrams"]
            ),
            language_model_calls=0,
        )
        if not numeric(summary):
            raise scale.PilotError("Non-numeric public aggregate refused")
        scale.write(folder / "aggregate.json", summary)
        scale.write(args.output / "measures" / f"{args.checkpoint}.json", summary)
    finally:
        await DB.close_connection_pool()
