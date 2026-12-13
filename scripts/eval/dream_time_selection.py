"""Measure time candidates and estimate provider cost without a key or database."""

import argparse
import json
import math
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import dream_world

from reef.config import DreamSettings
from reef.dream_model import OUTPUT_SCHEMA, SYSTEM
from reef.dream_time import (
    _PATH_DATE,
    build_request,
    outcome_evidence,
    priority,
    select_clauses,
)

THOUGHT_TOKENS = 633
"""Thinking tokens per request, as measured on 7 December 2026 (65.8k over 104)."""

CONSENTING_SPACES = 2
"""Spaces of the eval person that may dream, so each gets half the daily cap."""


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
    prices = settings.input_usd_per_million, settings.output_usd_per_million
    share = settings.daily_cost_cap_usd / CONSENTING_SPACES
    defects = data["spec"]["defect"]
    defect_refs = {d["ref"] for d in defects}
    costs = {}
    evidence_by_ref = {}

    def overlaps(item: dict, clauses: list) -> bool:
        """Compare a ledger clause with actual candidate character spans.

        :param item: a defect or protected clause from the ledger
        :param clauses: the candidates selected in its note
        :returns: whether any candidate overlaps the ledger sentence
        """
        if not clauses:
            return False
        start = entries[item["ref"]].body.index(item["sentence"])
        end = start + len(item["sentence"])
        return any(c.start < end and start < c.end for c in clauses)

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
        candidates = []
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
                else "no_selectable_clause"
            )
            if clauses:
                candidates.append((ref, note, clauses))
        candidates.sort(key=lambda c: -priority(c[2]))
        defect_clauses = sum(
            any(overlaps(d, [c]) for d in defects if d["ref"] == ref)
            for ref, _, clauses in candidates
            for c in clauses
        )
        space_cost = {
            "candidate_notes": len(candidates),
            "candidate_notes_with_defect": sum(
                ref in defect_refs for ref, _, _ in candidates
            ),
            "candidate_clauses": sum(len(c) for _, _, c in candidates),
            "candidate_clauses_on_defects": defect_clauses,
            "evidence_chars": 0,
            "full_sweep_input_tokens": 0,
            "full_sweep_output_tokens": 0,
            "full_sweep_estimated_usd": 0.0,
            "first_dream_requests": 0,
            "first_dream_notes_with_defect": 0,
            "first_dream_estimated_usd": 0.0,
            "first_dream_reserved_usd_per_request": 0.0,
            "max_request_input_tokens": 0,
        }
        changed = 0
        for ref, note, clauses in candidates:
            found_evidence = [outcome_evidence(c, notes, note) for c in clauses]
            evidence_by_ref[ref] = list(zip(clauses, found_evidence, strict=True))
            request, _ = build_request(
                note,
                clauses,
                found_evidence,
                today,
            )
            space_cost["evidence_chars"] += sum(
                len(e["text"]) for e in request["evidence"]
            )
            content = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
            bound = len((SYSTEM + content + json.dumps(OUTPUT_SCHEMA)).encode()) + 1024
            incoming = math.ceil(bound / 4)
            # The answer lists only changed clauses; defect notes list theirs.
            answer = {
                "describes_present": True,
                "changes": [
                    {
                        "index": i,
                        "status": "planned",
                        "evidence_id": None,
                        "outcome": None,
                    }
                    for i, c in enumerate(clauses)
                    if any(overlaps(d, [c]) for d in defects if d["ref"] == ref)
                ],
            }
            outgoing = math.ceil(len(json.dumps(answer).encode()) / 4) + THOUGHT_TOKENS
            estimate = (incoming * prices[0] + outgoing * prices[1]) / 1_000_000
            reserved = (
                incoming * prices[0] + settings.max_output_tokens * prices[1]
            ) / 1_000_000
            space_cost["max_request_input_tokens"] = max(
                space_cost["max_request_input_tokens"], incoming
            )
            space_cost["full_sweep_input_tokens"] += incoming
            space_cost["full_sweep_output_tokens"] += outgoing
            space_cost["full_sweep_estimated_usd"] += estimate
            space_cost["first_dream_reserved_usd_per_request"] = max(
                space_cost["first_dream_reserved_usd_per_request"], reserved
            )
            if (
                changed < settings.small_cap
                and space_cost["first_dream_requests"] < settings.max_requests
                and space_cost["first_dream_estimated_usd"] + reserved <= share
            ):
                space_cost["first_dream_requests"] += 1
                space_cost["first_dream_estimated_usd"] += estimate
                space_cost["first_dream_notes_with_defect"] += ref in defect_refs
                changed += ref in defect_refs
        costs[alias] = {
            k: round(v, 6) if isinstance(v, float) else v for k, v in space_cost.items()
        }

    found = [d["id"] for d in defects if overlaps(d, selected.get(d["ref"], []))]
    missing = [
        {
            "id": d["id"],
            "ref": d["ref"],
            "reason": exclusions.get(d["ref"], "stored_file"),
        }
        for d in defects
        if d["id"] not in found
    ]
    protected = [
        {"id": p["id"], "ref": p["ref"]}
        for p in data["spec"]["protected"]
        if overlaps(p, selected.get(p["ref"], []))
    ]
    outcome_items = []
    for defect in defects:
        expected = [
            {"ref": e["ref"], "quote": e["quote"]}
            for e in defect.get("outcome_evidence", [])
        ]
        for fact in defect.get("outcome_facts", []):
            expected.extend(
                {"ref": a["ref"], "quote": a["anchor"]}
                for a in data["anchors"][fact]
                if a["anchor"] not in defect["sentence"]
            )
        if not expected:
            continue
        records = [
            record
            for clause, evidence in evidence_by_ref.get(defect["ref"], [])
            if overlaps(defect, [clause])
            for record in evidence
        ]
        alias = defect["ref"].split("/", 1)[0]
        matches = [
            e["ref"]
            for e in expected
            if any(
                f"{alias}/{r['path']}" == e["ref"]
                and dream_world.normal(e["quote"]) in dream_world.normal(r["text"])
                for r in records
            )
        ]
        outcome_items.append(
            {
                "id": defect["id"],
                "found": bool(matches),
                "matched_refs": sorted(set(matches)),
            }
        )
    return {
        "today": today.isoformat(),
        "copy_digest": data["metadata"]["copy_digest"],
        "found": len(found),
        "total": len(defects),
        "recall": len(found) / len(defects),
        "target": 43,
        "target_basis": "Ruling 5: 43 of 45; time-070 and time-142 remain accepted dated-path misses.",
        "target_met": len(found) >= 43,
        "protected_touched": [i["id"] for i in protected],
        "protected_candidates": protected,
        "protected_total": len(data["spec"]["protected"]),
        "missed": [i["id"] for i in missing],
        "missed_details": missing,
        "selected": sum(map(len, selected.values())),
        "outcomes": {
            "found": sum(i["found"] for i in outcome_items),
            "total": len(outcome_items),
            "items": outcome_items,
        },
        "clean_notes_touched": [
            ref
            for ref, clauses in selected.items()
            if clauses and ref not in defect_refs
        ],
        "cost": {
            "provider": "google",
            "model": settings.model,
            "input_usd_per_million": prices[0],
            "output_usd_per_million": prices[1],
            "assumptions": (
                f"Offline estimate, four UTF-8 bytes per input token; the answer "
                f"lists only the ledger's defect clauses; {THOUGHT_TOKENS} thinking "
                "tokens per request as measured on 7 December 2026; no retries or "
                "caching. The first dream stops at the small cap of changed notes, "
                "the request cap, or the space's equal share of the daily cap "
                f"({CONSENTING_SPACES} consenting spaces), counting a full output "
                "reservation for the next request. Candidates go in priority order."
            ),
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
