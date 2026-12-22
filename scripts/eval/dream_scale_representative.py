"""Replay a frozen, mixed-author document pilot; never generate a large world."""

import argparse
import asyncio
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median, quantiles

import dream_scale as scale

FIXTURE = scale.ROOT / "eval/dream/scale/representative"
PROTOCOL = scale.ROOT / "eval/dream/scale/REPRESENTATIVE-PROTOCOL.md"


def material(event: dict) -> str:
    """Read one complete authored document or dated section.

    :param event: frozen input with an optional section heading
    :returns: unchanged supplied text
    :raises PilotError: for an unsafe path or missing/ambiguous section
    """
    if "text" in event:
        return event["text"]
    path = (FIXTURE / event["material"]).resolve()
    if not path.is_relative_to(FIXTURE.resolve()):
        raise scale.PilotError("Material must stay inside the fixture")
    text = path.read_text()
    if "section" not in event:
        return text
    sections = [
        s
        for s in re.split(r"(?=^## )", text, flags=re.MULTILINE)
        if s.splitlines() and s.splitlines()[0] == event["section"]
    ]
    if len(sections) != 1:
        raise scale.PilotError("Section missing or ambiguous")
    return sections[0]


def edit(body: str, event: dict) -> str:
    """Apply an explicit person edit without fuzzy replacement or padding.

    :param body: current product text
    :param event: one frozen edit
    :returns: exact next text
    :raises PilotError: when the old span does not occur exactly once
    """
    if event["kind"] == "import":
        return material(event)
    if event["kind"] == "append":
        return body.rstrip() + "\n\n" + material(event)
    if event["kind"] != "replace" or body.count(event["old"]) != 1:
        raise scale.PilotError("Person edit no longer matches exactly once")
    return body.replace(event["old"], event["new"], 1)


def inputs() -> tuple[dict, str]:
    """Validate chronological edits and freeze all material, labels and protocol.

    :returns: input world and its combined digest
    """
    world = scale.read(FIXTURE / "pilot.json")
    seen, bodies, stamps = set(), {}, []
    supplied = {}
    for event in world["events"]:
        stamp = datetime.fromisoformat(event["at"])
        if stamp.tzinfo or event["id"] in seen:
            raise scale.PilotError("Use unique steps and naive simulated timestamps")
        seen.add(event["id"])
        stamps.append(stamp)
        if event["kind"] == "assistant":
            continue
        path = event["path"]
        if Path(path).is_absolute() or ".." in Path(path).parts:
            raise scale.PilotError("Unsafe engram path")
        if event["kind"] == "import" and path in bodies:
            raise scale.PilotError("Import would replace an existing document")
        bodies[path] = edit(bodies.get(path, ""), event)
        if "material" in event:
            supplied[event["material"]] = (FIXTURE / event["material"]).read_text()
    if (
        stamps != sorted(stamps)
        or not 1 <= len(bodies) <= 15
        or len(world["events"]) > 180
        or sum(e["kind"] == "assistant" for e in world["events"]) > 40
    ):
        raise scale.PilotError("This is a chronological small pilot only")
    facts = {f["id"]: f for f in world["facts"]}
    if len(facts) != len(world["facts"]):
        raise scale.PilotError("Duplicate ledger id")
    for question in world["questions"]:
        datetime.fromisoformat(question["today"])
        for identifier in question["fact_ids"]:
            fact = facts.get(identifier)
            if (
                not fact
                or fact["observed"] > question["today"]
                or not scale.current(fact, question["today"])
            ):
                raise scale.PilotError(
                    "Question requests an unavailable or outdated fact"
                )
    return world, scale.digest([world, supplied, PROTOCOL.read_text()])


def distribution(values: list[float]) -> dict:
    """Describe every observation with inclusive population quantiles.

    :param values: observed sizes, counts, ratios or time gaps
    :returns: count, median, quartiles, p90 and maximum; nulls for no observations
    """
    if not values:
        return {
            "n": 0,
            "median": None,
            "p10": None,
            "p25": None,
            "p75": None,
            "p90": None,
            "max": None,
        }
    cuts = (
        quantiles(values, n=100, method="inclusive") if len(values) > 1 else values * 99
    )
    return {
        "n": len(values),
        "median": median(values),
        "p10": cuts[9],
        "p25": cuts[24],
        "p75": cuts[74],
        "p90": cuts[89],
        "max": max(values),
    }


def shape(live: dict, history: list[dict], events: list[dict], metadata: dict) -> dict:
    """Measure authored revisions separately from Reef's automatic persona.

    :param live: current ref-keyed product text
    :param history: ordered, versioned revision observations
    :param events: completed replay receipts
    :param metadata: tags and creation dates under row security
    :returns: calibration diagnostics without target-based filtering
    """
    content = {r: v for r, v in live.items() if not r.endswith("/meta/persona.md")}
    groups = defaultdict(list)
    for row in history:
        if row["ref"] in content:
            groups[row["ref"]].append(row)
    lengths = [len(v["body"]) for v in content.values()]
    first, ratios, changes, gaps, spans, versions = [], [], [], [], [], []
    channels = Counter()
    long_versions, short_versions = [], []
    for ref, current in content.items():
        rows = sorted(groups[ref], key=lambda r: r["version"])
        if not rows or rows[-1]["version"] != current["version"]:
            raise scale.PilotError("Incomplete revision observations")
        first.append(len(rows[0]["body"]))
        ratios.append(
            len(rows[0]["body"]) / len(current["body"]) if current["body"] else 0
        )
        versions.append(len(rows))
        (long_versions if len(current["body"]) > 6000 else short_versions).append(
            len(rows)
        )
        times = [datetime.fromisoformat(r["date"]) for r in rows]
        spans.append((times[-1] - times[0]).total_seconds() / 86400)
        channels.update(r["channel"] for r in rows)
        for before, after, t1, t2 in zip(rows, rows[1:], times, times[1:]):
            changes.append(len(after["body"]) - len(before["body"]))
            gaps.append((t2 - t1).total_seconds())
    long_bodies = [v["body"] for v in content.values() if len(v["body"]) > 6000]
    links = [len(re.findall(r"\[\[[^\]]+\]\]", v["body"])) for v in content.values()]
    return {
        "content_engrams": len(content),
        "automatic_engrams": len(live) - len(content),
        "length": distribution(lengths),
        "first_length": distribution(first),
        "first_final_ratio": distribution(ratios),
        "first_above_6000": sum(v > 6000 for v in first),
        "above_6000": len(long_bodies),
        "above_24000": sum(v > 24000 for v in lengths),
        "revisions": distribution(versions),
        "long_revisions": distribution(long_versions),
        "short_revisions": distribution(short_versions),
        "channels": dict(channels),
        "changes": distribution(changes),
        "absolute_changes": distribution([abs(v) for v in changes]),
        "additions": sum(v > 0 for v in changes),
        "removals": sum(v < 0 for v in changes),
        "same_length": sum(v == 0 for v in changes),
        "large_changes": sum(abs(v) >= 2000 for v in changes),
        "gaps_seconds": distribution(gaps),
        "zero_gaps": sum(v == 0 for v in gaps),
        "edit_span_days": distribution(spans),
        "at_least_14_days": sum(v >= 14 for v in spans),
        "at_least_77_days": sum(v >= 77 for v in spans),
        "first_day_only": sum(v < 1 for v in spans),
        "long_h2": distribution(
            [len(re.findall(r"^## ", b, re.MULTILINE)) for b in long_bodies]
        ),
        "long_h3": distribution(
            [len(re.findall(r"^### ", b, re.MULTILINE)) for b in long_bodies]
        ),
        "long_with_h3": sum(
            bool(re.search(r"^### ", b, re.MULTILINE)) for b in long_bodies
        ),
        "long_with_h1": sum(
            bool(re.search(r"^# ", b, re.MULTILINE)) for b in long_bodies
        ),
        "long_lists": distribution(
            [
                len(re.findall(r"^\s*(?:[-*]|\d+\.) ", b, re.MULTILINE))
                for b in long_bodies
            ]
        ),
        "long_bold": distribution(
            [len(re.findall(r"\*\*.+?\*\*", b)) for b in long_bodies]
        ),
        "linked": sum(v > 0 for v in links),
        "links_per_engram": distribution(links),
        "top_level": sum(r.count("/") == 1 for r in content),
        "path_depth": distribution([r.count("/") - 1 for r in content]),
        "tagged": sum(bool(metadata[r]["tags"]) for r in content),
        "logs": sum("log" in metadata[r]["tags"] for r in content),
        "inboxes": sum(r.endswith("/inbox.md") for r in content),
        "creation_weeks": len(
            {
                datetime.fromisoformat(metadata[r]["created_at"]).isocalendar()[:2]
                for r in content
            }
        ),
        "events": len(events),
        "engrams_per_event": len(content) / len(events) if events else 0,
        "assistant_sessions": sum(e["kind"] == "assistant" for e in events),
        "assistant_seconds": sum(
            e["seconds"] for e in events if e["kind"] == "assistant"
        ),
    }


def main() -> None:
    """Bind only a dedicated database before importing the product runtime."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "serve", "measure"))
    parser.add_argument(
        "--database", choices=("reef_dream_b", "reef_dream_c"), required=True
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--date")
    parser.add_argument("--session")
    args = parser.parse_args()
    if args.action == "serve" and not (args.date and args.session):
        parser.error("serve needs --date and --session")
    scale.configure(args.database)
    # Database imports must follow configure; otherwise modules bind the shared default.
    import dream_scale_representative_runtime as runtime

    if args.action == "serve":
        args.trace_snapshots = True
        runtime.assistant.serve(args)
    else:
        asyncio.run(runtime.run(args))


if __name__ == "__main__":
    main()
