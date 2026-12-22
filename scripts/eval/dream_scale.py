"""Validate a chronological fictional pilot and measure retrieval without a judge."""

import argparse
import hashlib
import json
import os
import re
import traceback
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[2]
LOCAL = {"localhost", "127.0.0.1", "::1"}


class PilotError(ValueError):
    """A fixed, credential-free refusal of the pilot protocol."""


def digest(value: Any) -> str:
    """Hash JSON independently of dictionary order.

    :param value: JSON-compatible content
    :returns: SHA-256 digest
    """
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read(path: Path) -> Any:
    """Read an explicitly named JSON artifact.

    :param path: artifact path
    :returns: parsed JSON
    """
    return json.loads(path.read_text())


def write(path: Path, value: Any) -> None:
    """Atomically replace a local artifact using a sibling file.

    :param path: destination in the worktree
    :param value: JSON-compatible content
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    pending.replace(path)


def validate(world: dict, questions: list[dict]) -> None:
    """Reject broken chronology, evidence and dated question labels.

    :param world: frozen roster, assertions and session choices
    :param questions: development questions, never used to generate sessions
    :raises ValueError: for inconsistent or unsafe fixture data
    """
    facts = {f["id"]: f for f in world["facts"]}
    if len(facts) != len(world["facts"]):
        raise PilotError("Duplicate fact id")
    known, seen, prior = set(), set(), ""
    entities = {e["id"] for e in world["entities"]}
    for session in world["sessions"]:
        day = session["date"]
        date.fromisoformat(day)
        if day < prior or session["id"] in seen:
            raise PilotError("Sessions must have unique ids in date order")
        seen.add(session["id"])
        prior = day
        for call in session["calls"]:
            if call["tool"] not in {"write", "remember", "log"}:
                raise PilotError("Unsupported pilot tool")
            if call["space"] not in {"personal", "gezin"}:
                raise PilotError("Unknown space")
            path = call.get("path", "inbox.md")
            if Path(path).is_absolute() or ".." in Path(path).parts:
                raise PilotError("Unsafe path")
            for fid in call["facts"]:
                f = facts[fid]
                if f["entity"] not in entities or f["observed"] > day:
                    raise PilotError("Unknown entity or future knowledge")
                if f["quote"] not in call["text"]:
                    raise PilotError("Evidence quote absent from session write")
                known.add(fid)
    for f in facts.values():
        for field in ("observed", "valid_from"):
            date.fromisoformat(f[field])
        if f.get("valid_to") and f["valid_to"] <= f["valid_from"]:
            raise PilotError("Empty fact validity interval")
        if f.get("supersedes"):
            old = facts[f["supersedes"]]
            if (old["entity"], old["property"]) != (f["entity"], f["property"]):
                raise PilotError("A change must refer to the same property")
            if old.get("valid_to") != f["valid_from"]:
                raise PilotError("Changed fact intervals must meet")
    if len({q["id"] for q in questions}) != len(questions):
        raise PilotError("Duplicate question id")
    for q in questions:
        if q["today"] != prior:
            raise PilotError("Pilot questions must use the final loaded date")
        if not q["fact_ids"] or not q["question"] or not q["answer"]:
            raise PilotError("Question needs facts, wording and answer")
        for fid in q["fact_ids"]:
            f = facts[fid]
            if fid not in known or not current(f, q["today"]):
                raise PilotError("Question fact is unrecorded or not valid that day")


def current(fact: dict, today: str) -> bool:
    """Check both knowledge time and the half-open validity interval.

    :param fact: ledger assertion
    :param today: ISO question date
    :returns: whether this assertion is current and known
    """
    return (
        fact["observed"] <= today
        and fact["valid_from"] <= today
        and (not fact.get("valid_to") or today < fact["valid_to"])
    )


def near_pairs(hits: list[dict]) -> list[list[str]]:
    """Count near-copy passages by the fixed word-trigram diagnostic.

    :param hits: actual ordered recall results
    :returns: ref pairs with at least ten trigrams and Jaccard >= 0.85
    """
    sets = []
    for hit in hits:
        words = re.findall(r"\w+", hit["passage"].casefold())
        sets.append(set(zip(words, words[1:], words[2:])))
    return [
        [hits[i]["ref"], hits[j]["ref"]]
        for i, a in enumerate(sets)
        for j, b in enumerate(sets[:i])
        if min(len(a), len(b)) >= 10 and len(a & b) / len(a | b) >= 0.85
    ]


def measure_hits(
    question: dict, facts: list[dict], evidence: dict, hits: list[dict]
) -> dict:
    """Score refs, equivalent sources, literal support and old/current ranks.

    :param question: frozen question labels
    :param facts: life ledger
    :param evidence: fact ids to live source refs and exact quotes
    :param hits: one complete recall response
    :returns: deterministic counts and diagnostic ranks, never answer accuracy
    """
    by_id = {f["id"]: f for f in facts}
    ranks = {h["ref"]: i + 1 for i, h in enumerate(hits)}
    needed = {r["ref"] for fid in question["fact_ids"] for r in evidence[fid]}
    covered, visible, ordering = [], [], []
    for fid in question["fact_ids"]:
        sources = evidence[fid]
        if any(s["ref"] in ranks for s in sources):
            covered.append(fid)
        if any(
            h["ref"] == s["ref"]
            and " ".join(s["quote"].split()) in " ".join(h["passage"].split())
            for s in sources
            for h in hits
        ):
            visible.append(fid)
        f = by_id[fid]
        old_ids = [
            old["id"]
            for old in facts
            if (old["entity"], old["property"]) == (f["entity"], f["property"])
            and old.get("valid_to")
            and old["valid_to"] <= question["today"]
        ]
        if old_ids:
            current_refs = {s["ref"] for s in sources}
            old_refs = {
                s["ref"] for old in old_ids for s in evidence.get(old, [])
            } - current_refs
            cr = min((ranks[r] for r in current_refs if r in ranks), default=None)
            old_rank = min((ranks[r] for r in old_refs if r in ranks), default=None)
            ordering.append(
                {
                    "fact": fid,
                    "current_rank": cr,
                    "old_rank": old_rank,
                    "current_above_old": cr < old_rank if cr and old_rank else None,
                    "mixed_refs": sorted(
                        current_refs
                        & {s["ref"] for old in old_ids for s in evidence.get(old, [])}
                    ),
                }
            )
    return {
        "needed_refs": sorted(needed),
        "found_refs": sorted(needed & ranks.keys()),
        "facts_covered": covered,
        "facts_in_passages": visible,
        "all_facts": len(covered) == len(question["fact_ids"]),
        "current_order": ordering,
        "near_copy_pairs": near_pairs(hits),
    }


def configure(database: str) -> None:
    """Bind only a named dedicated local database before importing product DB.

    :param database: one allowed pilot database
    :raises ValueError: for unsafe inherited database or service settings
    """
    from reef.config import DatabaseSettings

    default = DatabaseSettings.model_fields["url"].default
    dsn = os.environ.get("DATABASE_URL") or urlunsplit(
        urlsplit(default)._replace(path="/" + database)
    )
    parsed = urlsplit(dsn)
    if (
        database not in {"reef_dream_a", "reef_dream_b", "reef_dream_c"}
        or parsed.scheme not in {"postgres", "postgresql"}
        or parsed.query
        or parsed.fragment
        or parsed.hostname not in LOCAL
        or parsed.port != 5433
        or parsed.path != "/" + database
    ):
        raise PilotError("Use the named dedicated database on localhost:5433")
    if os.environ.get("REEF_MIGRATION_DATABASE_URL") or any(
        k.startswith("RAILWAY_") for k in os.environ
    ):
        raise PilotError("Remove migration and deployment overrides")
    os.environ["DATABASE_URL"] = dsn
    os.environ["REEF_DREAM_ENABLED"] = "0"


def main() -> None:
    """Run only the pilot, refusing large fixtures until their design is reviewed."""
    import asyncio

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        choices=("reef_dream_a", "reef_dream_b", "reef_dream_c"),
        required=True,
    )
    parser.add_argument(
        "--world", type=Path, default=ROOT / "eval/dream/scale/pilot.json"
    )
    parser.add_argument(
        "--questions", type=Path, default=ROOT / "eval/dream/scale/questions-dev.json"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        configure(args.database)
        from dream_scale_runtime import run

        asyncio.run(run(args))
    except Exception as error:  # noqa: BLE001 - never echo a driver DSN
        if args.output.exists() and args.output.resolve().is_relative_to(ROOT):
            write(
                args.output / "stopped.json",
                {
                    "error_type": type(error).__name__,
                    "reason": str(error) if isinstance(error, PilotError) else None,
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
            f"Pilot stopped: {str(error) if isinstance(error, PilotError) else type(error).__name__}; no model judge was called."
        ) from None


if __name__ == "__main__":
    main()
