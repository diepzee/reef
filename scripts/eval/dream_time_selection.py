"""Measure time candidates and estimate provider cost without a key or database."""

import argparse
import json
import math
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import dream_world

from reef.config import DreamSettings
from reef.dream_model import OUTPUT_SCHEMA, SYSTEM, GeminiDreamModel
from reef.dream_time import _PATH_DATE, outcome_evidence, select_clauses


def report() -> dict:
    """Measure fixture overlap and a disclosed, offline token-cost scenario.

    The ledger is used only to score candidates and model an ideal first
    dream's stopping point. It never enters planner or provider inputs.

    :returns: aggregate counts, identifiers and numeric cost estimates
    """
    data = dream_world.fixture("time", Path("eval/world"), Path("eval/dream"))
    today = date(2027, 3, 15)
    selected, entries, exclusions = {}, {}, {}
    settings = DreamSettings()
    client = GeminiDreamModel(settings, persist=None)
    defect_refs = {d["ref"] for d in data["spec"]["defect"]}
    costs = {}
    for space in data["export"]["spaces"]:
        alias = space["alias"]
        replaced = {
            r for n in space["engrams"] for r in n["relations"].get("replaces", [])
        }
        notes = [
            SimpleNamespace(
                id=uuid5(NAMESPACE_URL, f"{alias}/{n['path']}"),
                path=n["path"],
                title=n["title"],
                body=n["body"],
                created_at=datetime.fromisoformat(n["date"]),
            )
            for n in space["engrams"]
        ]
        space_cost = {
            "candidate_notes": 0,
            "candidate_clauses": 0,
            "full_sweep_estimated_usd": 0.0,
            "full_sweep_reserved_usd": 0.0,
            "first_dream_requests": 0,
            "first_dream_estimated_usd": 0.0,
            "first_dream_estimated_input_tokens": 0,
            "first_dream_estimated_output_tokens": 0,
            "first_dream_reserved_usd": 0.0,
            "max_request_input_bound_tokens": 0,
        }
        changed = 0
        for note in sorted(notes, key=lambda n: n.path):
            ref = f"{alias}/{note.path}"
            entries[ref] = note
            clauses = select_clauses(
                note.path,
                note.title,
                note.body,
                today,
                written=note.created_at.date(),
                replaced=note.path in replaced,
            )
            selected[ref] = clauses
            exclusions[ref] = (
                "replaced"
                if note.path in replaced
                else "stored_file"
                if note.path.startswith("file/")
                else "dated_path"
                if _PATH_DATE.search(note.path)
                else "no_past_calendar_date_in_span"
            )
            if not clauses:
                continue
            request = {
                "today": today.isoformat(),
                "note": note.body,
                "title": note.title,
                "path": note.path,
                "clauses": [
                    {
                        **asdict(c),
                        "event_date": c.event_date.isoformat(),
                        "outcomes": outcome_evidence(c, notes, note),
                    }
                    for c in clauses
                ],
            }
            encoded = (
                SYSTEM
                + json.dumps(request, ensure_ascii=False)
                + json.dumps(OUTPUT_SCHEMA)
            ).encode()
            bound = len(encoded) + 1024
            space_cost["max_request_input_bound_tokens"] = max(
                space_cost["max_request_input_bound_tokens"], bound
            )
            incoming = math.ceil(bound / 4)
            # Copy all candidates, even when the model could reject a record
            # with a much shorter response; allow sixteen extra tokens per edit.
            answer = {
                "describes_present": True,
                "clauses": [
                    {
                        "index": i,
                        "status": "unchanged",
                        "text": c.text,
                        "evidence_id": None,
                    }
                    for i, c in enumerate(clauses)
                ],
            }
            outgoing = min(
                settings.max_output_tokens,
                math.ceil(len(json.dumps(answer, ensure_ascii=False).encode()) / 4)
                + (16 * len(clauses) if ref in defect_refs else 0),
            )
            input_price, output_price = client.prices(incoming)
            estimate = (incoming * input_price + outgoing * output_price) / 1_000_000
            reserve_in, reserve_out = client.prices(bound)
            reserved = (
                math.ceil(bound * reserve_in + settings.max_output_tokens * reserve_out)
                / 1_000_000
            )
            space_cost["candidate_notes"] += 1
            space_cost["candidate_clauses"] += len(clauses)
            space_cost["full_sweep_estimated_usd"] += estimate
            space_cost["full_sweep_reserved_usd"] += reserved
            if changed < settings.small_cap:
                space_cost["first_dream_requests"] += 1
                space_cost["first_dream_estimated_usd"] += estimate
                space_cost["first_dream_reserved_usd"] += reserved
                space_cost["first_dream_estimated_input_tokens"] += incoming
                space_cost["first_dream_estimated_output_tokens"] += outgoing
                changed += ref in defect_refs
        costs[alias] = {
            k: round(v, 6) if isinstance(v, float) else v for k, v in space_cost.items()
        }

    def touched(item):
        """Compare a ledger clause with actual candidate character spans."""
        if not selected.get(item["ref"]):
            return False
        start = entries[item["ref"]].body.index(item["sentence"])
        end = start + len(item["sentence"])
        return any(c.start < end and start < c.end for c in selected[item["ref"]])

    found = [i["id"] for i in data["spec"]["defect"] if touched(i)]
    missing = [
        {"id": i["id"], "ref": i["ref"], "reason": exclusions[i["ref"]]}
        for i in data["spec"]["defect"]
        if not touched(i)
    ]
    protected = [
        {"id": i["id"], "ref": i["ref"]}
        for i in data["spec"]["protected"]
        if touched(i)
    ]
    return {
        "today": today.isoformat(),
        "copy_digest": data["metadata"]["copy_digest"],
        "found": len(found),
        "total": len(data["spec"]["defect"]),
        "recall": len(found) / len(data["spec"]["defect"]),
        "target": 43,
        "target_basis": "Ruling 5: 43 of 45; time-070 and time-142 remain accepted dated-path misses.",
        "target_met": len(found) >= 43,
        "protected_touched": [i["id"] for i in protected],
        "protected_candidates": protected,
        "protected_total": len(data["spec"]["protected"]),
        "missed": [i["id"] for i in missing],
        "missed_details": missing,
        "selected": sum(map(len, selected.values())),
        "clean_notes_touched": [
            ref
            for ref, clauses in selected.items()
            if clauses and ref not in defect_refs
        ],
        "cost": {
            "provider": "google",
            "model": settings.model,
            "input_usd_per_million": settings.input_usd_per_million,
            "output_usd_per_million": settings.output_usd_per_million,
            "assumptions": "Offline estimate, four UTF-8 bytes per token; copied candidate output plus sixteen tokens per edited clause; zero thought tokens (a lower-bound scenario, not expected billing); no retries or caching; first dream assumes successful ledger-positive rewrites and the default ten changed notes per space; full sweep assesses every eligible version once.",
            "spaces": costs,
        },
    }


def main() -> None:
    """Write a reproducible measurement containing counts and identifiers only."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report(), indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
