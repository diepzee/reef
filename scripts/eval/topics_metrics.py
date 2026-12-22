"""Search-independent provenance and shape measurements for fictional topics."""

from collections import Counter
from pathlib import PurePosixPath
from statistics import median, quantiles


def index_followups(payload: dict) -> list[dict]:
    """Follow both folder summaries and opaque continuation pages."""
    requests = [
        {"space": space["alias"], "folder": line.split(" | ")[0]}
        for space in payload["spaces"]
        for line in space.get("folders", [])
    ]
    if payload.get("next"):
        requests.append(payload["next"])
    return requests


def summarize(subjects: list[str], live: dict, mutations: list[dict]) -> dict:
    """Count live sources by stable identity and actual writing session labels."""
    provenance: dict[str, dict] = {}
    sessions: dict[str, list[dict]] = {}
    for call in mutations:
        sessions.setdefault(call["session"], [])
        for change in call["changes"]:
            identifier = change["id"]
            entry = provenance.setdefault(
                identifier, {"subjects": set(), "sessions": set()}
            )
            entry["subjects"].add(call["subject"])
            entry["sessions"].add(call["session"])
            sessions[call["session"]].append(change)
    authored = {
        i: row for i, row in live.items() if not row["ref"].endswith("/meta/persona.md")
    }
    counts = dict.fromkeys(subjects, 0)
    multi, multilabel, oneoff, only_oneoff, unlabelled = 0, 0, 0, 0, 0
    folders: Counter = Counter()
    tags: set[str] = set()
    for identifier, row in authored.items():
        labels = provenance.get(identifier, {}).get("subjects", set())
        recurring = labels - {"none"}
        for label in recurring:
            counts[label] += 1
        multi += len(recurring) > 1
        multilabel += len(labels) > 1
        oneoff += "none" in labels
        only_oneoff += labels == {"none"}
        unlabelled += not labels
        folders[str(PurePosixPath(row["ref"]).parent)] += 1
        tags.update(row["tags"])
    values = list(counts.values())
    cuts = quantiles(values, n=100, method="inclusive")
    total = len(authored)
    for identifier in live:
        # Bootstrap records also get an explicit empty truth set.
        provenance.setdefault(identifier, {"subjects": set(), "sessions": set()})
    return {
        "live_authored": total,
        "automatic_personas": len(live) - total,
        "engrams_per_subject": counts,
        "distribution": {
            "min": min(values),
            "median": median(values),
            "p75": cuts[74],
            "p90": cuts[89],
            "max": max(values),
            "frequency": dict(sorted(Counter(values).items())),
        },
        "multiple_recurring_subjects": {
            "count": multi,
            "share": multi / total if total else 0,
        },
        "multiple_labels_including_none": {
            "count": multilabel,
            "share": multilabel / total if total else 0,
        },
        "any_oneoff": {"count": oneoff, "share": oneoff / total if total else 0},
        "only_oneoff": {
            "count": only_oneoff,
            "share": only_oneoff / total if total else 0,
        },
        "unlabelled": unlabelled,
        "folders": dict(sorted(folders.items())),
        "distinct_tags": len(tags),
        "tags": sorted(tags),
        "truth": {
            identifier: {
                "subjects": sorted(value["subjects"]),
                "sessions": sorted(value["sessions"]),
                "live_ref": live.get(identifier, {}).get("ref"),
            }
            for identifier, value in provenance.items()
        },
        "session_changes": sessions,
    }
