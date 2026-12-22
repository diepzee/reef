"""Freeze read-only dream candidates from the isolated RUG-156 scale memory.

No model, embedding, retrieval, migration or memory write is performed.
All text-bearing output is confined to the owner's approved private folder.
The method file must exist before counting; completed lists cannot be replaced.
"""

import argparse
import asyncio
import contextlib
import hashlib
import json
import math
import random
import re
import sys
import traceback
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import asyncpg
import dream_scale as scale
import dream_scale_bulk as bulk

from reef.config import get_settings
from reef.dream_time import select_clauses
from reef.indexfields import index_fields, reference_targets
from reef.links import parse_target
from reef.sections import headings, split

TODAY = date(2026, 12, 15)
OUTPUT = bulk.SOURCE / "rug162-room"
MODEL = "embeddinggemma:300m"
SEED = 16220261215


def normal(text: str) -> str:
    """Normalise a label without language-specific vocabulary.

    :param text: title token or complete tag
    :returns: compatibility-normalised, casefolded, space-collapsed text
    """
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def labels(row: dict) -> set[str]:
    """Extract distinct tag and title labels; their namespaces remain separate.

    :param row: an engram
    :returns: possible shared labels
    """
    return {f"tag:{normal(t)}" for t in row["tags"] if normal(t)} | {
        f"title:{t}"
        for t in re.findall(r"[^\W\d_]+", normal(row["title"]))
        if len(t) >= 4
    }


def group_candidates(rows: list[dict], pairs: list[dict]) -> list[dict]:
    """Partition the fixed similarity-and-specific-label graph into components.

    :param rows: engram metadata with ids and space ids
    :param pairs: exact cosine pairs; no nearest-neighbour truncation
    :returns: disjoint candidate groups with their supporting edges
    """
    by_id = {r["id"]: r for r in rows}
    tags = {r["id"]: labels(r) for r in rows}
    counts = Counter(r["space_id"] for r in rows)
    frequency: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        frequency[r["space_id"]].update(tags[r["id"]])
    graph: dict[str, set[str]] = defaultdict(set)
    edges = []
    for pair in pairs:
        a, b = pair["a"], pair["b"]
        space = by_id[a]["space_id"]
        if space != by_id[b]["space_id"] or not pair["similarity"] >= 0.90:
            continue
        shared = sorted(
            label
            for label in tags[a] & tags[b]
            if frequency[space][label] <= max(2, math.floor(0.05 * counts[space]))
        )
        if not shared:
            continue
        graph[a].add(b)
        graph[b].add(a)
        edges.append({**pair, "shared_labels": shared})
    groups, visited = [], set()
    for start in sorted(graph):
        if start in visited:
            continue
        stack, members = [start], set()
        while stack:
            member = stack.pop()
            if member in members:
                continue
            members.add(member)
            stack.extend(graph[member] - members)
        visited.update(members)
        groups.append(
            {
                "id": scale.digest(sorted(members))[:20],
                "members": sorted(members),
                "edges": [e for e in edges if e["a"] in members],
            }
        )
    return groups


def spread_sample(groups: list[dict]) -> list[dict]:
    """Choose up to forty groups across the complete observed size range.

    :param groups: frozen candidate groups
    :returns: deterministic review sample; never invented extra groups
    """
    ordered = list(groups)
    random.Random(SEED).shuffle(ordered)
    ordered.sort(key=lambda g: len(g["members"]))
    if len(ordered) <= 40:
        return ordered
    return [ordered[round(i * (len(ordered) - 1) / 39)] for i in range(40)]


def broken_targets(rows: list[dict], aliases: dict[str, str]) -> list[dict]:
    """Resolve body wiki links without reading or changing the link table.

    :param rows: complete readable memory
    :param aliases: space-id to reader alias mapping
    :returns: distinct unresolved source/target pairs
    """
    spaces = {alias: sid for sid, alias in aliases.items()}
    present = {(r["space_id"], r["path"]) for r in rows}
    result = []
    for row in rows:
        for target in reference_targets(row["body"]):
            alias, path = parse_target(target)
            space = row["space_id"] if alias is None else spaces.get(alias)
            reason = (
                "empty_path"
                if not path
                else "unknown_alias"
                if space is None
                else "missing_path"
                if (space, path) not in present
                else None
            )
            if reason:
                result.append({"source": row["id"], "target": target, "reason": reason})
    return result


def classify(rows: list[dict], pairs: list[dict], aliases: dict[str, str]) -> dict:
    """Compute all frozen lists in memory, without a model or database write.

    :param rows: snapshot including replacement and stored revision counts
    :param pairs: current, comparable whole-vector pairs
    :param aliases: reader's space aliases
    :returns: private lists and numeric aggregates
    """
    by_id = {r["id"]: r for r in rows}

    def member(identifier: str) -> dict:
        """Keep stable identity and version with every frozen list entry.

        :param identifier: local engram id
        :returns: private identity metadata
        """
        r = by_id[identifier]
        return {k: r[k] for k in ("id", "ref", "version", "origin")}

    def tally(ids: set[str]) -> dict:
        """Count distinct sources without exporting their identifiers.

        :param ids: selected ids
        :returns: fixed-key numeric split
        """
        return {
            "total": len(ids),
            "real": sum(by_id[i]["origin"] == "real" for i in ids),
            "fictional": sum(by_id[i]["origin"] == "fictional" for i in ids),
        }

    timed = []
    for r in rows:
        clauses = select_clauses(
            r["path"],
            r["title"],
            r["body"],
            TODAY,
            written=date.fromisoformat(r["created_at"][:10]),
            replaced=r["replaced"],
        )
        if clauses:
            timed.append(
                {
                    **member(r["id"]),
                    "clauses": [
                        {
                            "start": c.start,
                            "end": c.end,
                            "text": c.text,
                            "past_date": c.event_date.isoformat(),
                        }
                        for c in clauses
                    ],
                }
            )
    groups = group_candidates(rows, pairs)
    unstructured = {
        r["id"]
        for r in rows
        if len(r["body"]) > 6000
        and not any(level in {2, 3} for _, level, _ in headings(r["body"]))
    }
    revised = {r["id"] for r in rows if r["revision_count"] > 20}
    accumulated = unstructured | revised
    broken = broken_targets(rows, aliases)
    time_ids = {r["id"] for r in timed}
    group_ids = {i for g in groups for i in g["members"]}
    broken_ids = {r["source"] for r in broken}
    excluded = time_ids | group_ids | accumulated | broken_ids
    eligible = sorted(set(by_id) - excluded)
    clean = random.Random(SEED + 1).sample(eligible, min(200, len(eligible)))
    summary = {
        "engrams": tally(set(by_id)),
        "spaces": len(aliases),
        "time_engrams": tally(time_ids),
        "time_spans": {
            k: sum(len(r["clauses"]) for r in timed if k == "total" or r["origin"] == k)
            for k in ("total", "real", "fictional")
        },
        "same_subject": {
            "groups": len(groups),
            "members": tally(group_ids),
            "group_sizes": dict(
                sorted(Counter(len(g["members"]) for g in groups).items())
            ),
            "real_only": sum(
                all(by_id[i]["origin"] == "real" for i in g["members"]) for g in groups
            ),
            "fictional_only": sum(
                all(by_id[i]["origin"] == "fictional" for i in g["members"])
                for g in groups
            ),
            "mixed": sum(
                len({by_id[i]["origin"] for i in g["members"]}) > 1 for g in groups
            ),
            "sample_groups": len(spread_sample(groups)),
        },
        "unstructured_over_6000": tally(unstructured),
        "over_20_revisions": tally(revised),
        "accumulated_overlap": tally(unstructured & revised),
        "accumulated_union": tally(accumulated),
        "broken_pairs": {
            k: sum(k == "total" or by_id[r["source"]]["origin"] == k for r in broken)
            for k in ("total", "real", "fictional")
        },
        "broken_sources": tally(broken_ids),
        "broken_reasons": dict(Counter(r["reason"] for r in broken)),
        "clean_eligible": tally(set(eligible)),
        "clean_sample": tally(set(clean)),
        "gates_50": {
            "time_engrams": len(time_ids) >= 50,
            "time_spans": sum(len(r["clauses"]) for r in timed) >= 50,
            "same_subject_groups": len(groups) >= 50,
            "accumulated_engrams": len(accumulated) >= 50,
            "broken_pairs": len(broken) >= 50,
        },
    }
    return {
        "summary": summary,
        "past-plans": timed,
        "same-subject": [
            {**g, "members": [member(i) for i in g["members"]]} for g in groups
        ],
        "same-subject-sample": [
            {
                **g,
                "members": [
                    {**member(i), "title": by_id[i]["title"], "body": by_id[i]["body"]}
                    for i in g["members"]
                ],
            }
            for g in spread_sample(groups)
        ],
        "accumulated": [
            {
                **member(i),
                "characters": len(by_id[i]["body"]),
                "revision_count": by_id[i]["revision_count"],
                "unstructured_over_6000": i in unstructured,
                "over_20_revisions": i in revised,
            }
            for i in sorted(accumulated)
        ],
        "broken-links": [{**r, "source": member(r["source"])} for r in broken],
        "clean": [member(i) for i in clean],
    }


async def read_snapshot() -> tuple[list[dict], list[dict], dict[str, str], dict]:
    """Read one consistent RLS-protected snapshot; SQL prevents writes.

    :returns: engrams, current vector pairs, aliases and provenance diagnostics
    """
    dsn = get_settings().dsn
    parsed = urlsplit(dsn)
    if (
        parsed.hostname not in scale.LOCAL
        or parsed.port != 5433
        or parsed.path != "/" + bulk.MIX_DB
        or parsed.query
        or parsed.fragment
    ):
        raise scale.PilotError("Only the dedicated scale memory is allowed")
    root = bulk.PRIVATE / "scale-156"
    identity = scale.read(root / "combined/identity.json")
    source_map = scale.read(root / "checkpoints/1000/source-map.json")
    real_refs = {r["ref"] for r in source_map.values()}
    connection = await asyncpg.connect(
        dsn,
        server_settings={
            "default_transaction_read_only": "on",
            "application_name": "reef-rug162-room",
        },
    )
    try:
        async with connection.transaction(isolation="repeatable_read", readonly=True):
            if await connection.fetchval(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
            ):
                raise scale.PilotError("Privileged database role refused")
            await connection.execute(
                "SELECT set_config('app.person_id', $1, true)", identity["id"]
            )
            aliases = {
                str(r["space_id"]): r["alias"]
                for r in await connection.fetch(
                    "SELECT space_id, alias FROM memberships WHERE person_id=$1",
                    UUID(identity["id"]),
                )
            }
            rows = []
            records = await connection.fetch(
                "SELECT e.*, (SELECT count(*) FROM revisions r WHERE r.engram_id=e.id) AS revision_count, "
                "EXISTS (SELECT 1 FROM links l JOIN engrams newer ON newer.id=l.from_engram_id "
                "WHERE l.to_engram_id=e.id AND l.kind='supersedes' AND l.status='active' "
                "AND newer.space_id=e.space_id) AS replaced FROM engrams e ORDER BY e.id"
            )
            for record in records:
                row = {
                    k: record[k]
                    for k in (
                        "path",
                        "title",
                        "body",
                        "tags",
                        "version",
                        "revision_count",
                        "replaced",
                    )
                }
                row.update(
                    id=str(record["id"]),
                    space_id=str(record["space_id"]),
                    created_at=record["created_at"].isoformat(),
                )
                row["ref"] = aliases[row["space_id"]] + "/" + row["path"]
                row["origin"] = "real" if row["ref"] in real_refs else "fictional"
                rows.append(row)
            if (
                len(rows) != 1037
                or len(real_refs) != 37
                or len({r["ref"] for r in rows} & real_refs) != 37
            ):
                raise scale.PilotError(
                    "Memory differs from the frozen scale checkpoint"
                )
            hashes = {}
            for row in rows:
                pieces = split(
                    row["title"], index_fields(row["body"])["description"], row["body"]
                )
                if pieces:
                    hashes[row["id"]] = pieces[0].content_hash
            vectors = await connection.fetch(
                "SELECT engram_id, content_hash, dims, vector_norm(embedding) AS norm "
                "FROM engram_embeddings WHERE section_anchor IS NULL AND model_id=$1",
                MODEL,
            )
            valid = [
                r["engram_id"]
                for r in vectors
                if r["content_hash"] == hashes.get(str(r["engram_id"]))
                and r["norm"] > 0
            ]
            pairs = await connection.fetch(
                "WITH v AS MATERIALIZED (SELECT e.engram_id, n.space_id, e.embedding, e.dims "
                "FROM engram_embeddings e JOIN engrams n ON n.id=e.engram_id "
                "WHERE e.section_anchor IS NULL AND e.model_id=$1 AND e.engram_id=ANY($2::uuid[])) "
                "SELECT a.engram_id AS a, b.engram_id AS b, 1-(a.embedding <=> b.embedding) AS similarity "
                "FROM v a JOIN v b ON a.engram_id<b.engram_id AND a.space_id=b.space_id AND a.dims=b.dims "
                "WHERE 1-(a.embedding <=> b.embedding)>=0.90",
                MODEL,
                valid,
            )
            diagnostics = {
                "valid_whole_vectors": len(valid),
                "missing_stale_or_zero_vectors": len(rows) - len(valid),
                "cosine_pairs_at_least_090": len(pairs),
                "read_only": await connection.fetchval("SHOW transaction_read_only")
                == "on",
            }
            return (
                rows,
                [
                    {"a": str(p["a"]), "b": str(p["b"]), "similarity": p["similarity"]}
                    for p in pairs
                ],
                aliases,
                diagnostics,
            )
    finally:
        await connection.close()


async def run(output: Path) -> dict:
    """Freeze private artifacts and return only numeric aggregate values.

    :param output: approved private output folder
    :returns: counts only
    """
    method = output / "method.md"
    if not method.is_file() or (output / "complete.json").exists():
        raise scale.PilotError("Method missing or measurement already complete")
    inputs = {
        "today": TODAY.isoformat(),
        "method_sha256": hashlib.sha256(method.read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "product_sha256": {
            name: hashlib.sha256(
                (scale.ROOT / "src/reef" / name).read_bytes()
            ).hexdigest()
            for name in ("dream_time.py", "sections.py", "indexfields.py", "links.py")
        },
    }
    marker = output / "inputs.json"
    if marker.exists() and scale.read(marker) != inputs:
        raise scale.PilotError("Frozen method or script changed")
    scale.write(marker, inputs)
    rows, pairs, aliases, diagnostics = await read_snapshot()
    result = classify(rows, pairs, aliases)
    result["summary"]["vectors"] = diagnostics
    for name, value in result.items():
        scale.write(output / f"{name}.json", value)
    scale.write(
        output / "complete.json",
        {
            **inputs,
            "snapshot_sha256": scale.digest(rows),
            "inventory": [
                {k: r[k] for k in ("id", "ref", "version", "origin")} for r in rows
            ],
        },
    )
    return result["summary"]


def main() -> None:
    """Run only the approved database and keep any traceback private."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.output.resolve() != OUTPUT.resolve():
        parser.error("Use the approved private rug162-room directory")
    bulk.configure(bulk.MIX_DB)
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        with (
            (args.output / "run.log").open("a") as log,
            contextlib.redirect_stdout(log),
            contextlib.redirect_stderr(log),
        ):
            try:
                result = asyncio.run(run(args.output))
            except Exception:
                traceback.print_exc()
                raise
    except Exception as error:  # noqa: BLE001 — keep private error text out of stdout
        print(
            f"Room measurement stopped: {type(error).__name__}; details are private.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
