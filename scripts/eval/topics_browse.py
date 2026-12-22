"""Approve and freeze the local, read-only RUG-163 browsing baseline."""

import argparse
import copy
import hashlib
import itertools
import json
import os
import random
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path.home() / ".reef-eval-private/topics-fiction/2026-12-15/browse"
DATABASE = "reef_topics_base_163"
DSN = f"postgresql://reef:reef@localhost:5433/{DATABASE}"
METHOD = ROOT / "eval/dream/topics/BROWSE-METHOD.md"
SEED = 16320261216
MAX_SESSIONS = 72
MAX_SECONDS = 5400
READ_METHODS = {
    "load_index",
    "recall",
    "open",
    "brief",
    "catch_up",
    "search",
    "fetch",
}


def read(path: Path):
    """Read one private artifact."""
    return json.loads(path.read_text())


def write(path: Path, value) -> None:
    """Save public conversation data or experiment metadata, never reasoning."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def digest(path: Path) -> str:
    """Hash exact bytes, without normalising their text."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def configure() -> None:
    """Bind the only permitted database before importing any Reef module."""
    for key in ("DATABASE_URL", "REEF_DATABASE_URL", "RIF_DATABASE_URL"):
        if os.environ.get(key) and os.environ[key] != DSN:
            raise ValueError(
                "Only the fixed topics baseline application DSN is allowed"
            )
    if any(k.startswith("RAILWAY_") for k in os.environ) or any(
        os.environ.get(k)
        for k in ("REEF_MIGRATION_DATABASE_URL", "RIF_MIGRATION_DATABASE_URL")
    ):
        raise ValueError("Deployment and migration overrides are refused")
    # Eliminate inherited tuning, auth and remote service configuration. The
    # baseline has product defaults, with only the declared overrides below.
    for key in list(os.environ):
        if key.startswith(("REEF_", "RIF_", "WORKOS_", "GEMINI_", "GOOGLE_")):
            del os.environ[key]
    os.environ.update(
        DATABASE_URL=DSN,
        REEF_DATABASE_URL=DSN,
        REEF_SEARCH_PARTS="true",
        REEF_EMBEDDING_URL="http://127.0.0.1:11434",
        REEF_RERANK_URL="http://127.0.0.1:18787",
        REEF_DREAM_ENABLED="false",
    )
    os.environ.pop("LOGFIRE_TOKEN", None)


def support_counts(question: dict) -> None:
    """Recompute support union and minimum cover after mechanical key edits."""
    choices = [set(x["engram_ids"]) for x in question["expected_items"]]
    sources = set().union(*choices) if choices else set()
    forced = set().union(*(s for s in choices if len(s) == 1)) if choices else set()
    remaining = [s for s in choices if not s & forced]
    candidates = sorted(sources - forced)
    for size in range(len(candidates) + 1):
        if any(
            all(s & (forced | set(extra)) for s in remaining)
            for extra in itertools.combinations(candidates, size)
        ):
            question.update(
                expected_item_count=len(choices),
                expected_engram_ids=sorted(sources),
                expected_engram_count=len(sources),
                minimum_sufficient_engram_count=len(forced) + size,
            )
            return
    raise ValueError("Expected item has no supporting engram")


def apply_vetting(draft: dict, vetting: list[dict]) -> dict:
    """Apply the independent edits verbatim; refuse unknown or duplicate IDs."""
    approved = copy.deepcopy(draft)
    edits = {v["id"]: v for v in vetting}
    if len(edits) != len(vetting) or set(edits) != {
        q["id"] for q in draft["questions"]
    }:
        raise ValueError("Vetting IDs do not exactly cover the draft")
    for q in approved["questions"]:
        v = edits[q["id"]]
        if v["verdict"] not in {"keep", "fix"}:
            raise ValueError("A dropped question needs coordinator direction")
        if v.get("fixed_question") is not None:
            q["question"] = v["fixed_question"]
        items = {x["item_id"]: x for x in q["expected_items"]}
        for removed in v.get("expected_remove", []):
            identifier = removed if isinstance(removed, str) else removed["item_id"]
            del items[identifier]
        for corrected in v.get("expected_corrections", []):
            if corrected["item_id"] not in items:
                raise ValueError("Correction names an unknown expected item")
            items[corrected["item_id"]] = copy.deepcopy(corrected)
        for added in v.get("expected_add", []):
            if added["item_id"] in items:
                raise ValueError("Addition repeats an expected item")
            items[added["item_id"]] = copy.deepcopy(added)
        q["expected_items"] = list(items.values())
        q["independent_vetting"] = copy.deepcopy(v)
        support_counts(q)
    approved["status"] = "approved_by_coordinator_after_independent_vetting"
    approved["vetting_precedence"] = (
        "Independent vetting and corrected expected items supersede draft scope "
        "and vetting notes where they conflict. Stored memory is the answer key."
    )
    return approved


def approve() -> None:
    """Preserve draft and vetting; write one mechanically approved artifact."""
    target = OUTPUT / "questions-approved.json"
    if target.exists():
        raise ValueError("Approved questions already exist; do not overwrite")
    approved = apply_vetting(
        read(OUTPUT / "questions-draft.json"), read(OUTPUT / "vetting.json")
    )
    approved["approval_sources"] = {
        name: digest(OUTPUT / name) for name in ("questions-draft.json", "vetting.json")
    }
    write(target, approved)
    print(json.dumps({"questions": len(approved["questions"]), "path": str(target)}))


def inputs() -> dict:
    """Bind product code, runner, questions, method and the preserved checkpoint."""
    paths = [
        METHOD,
        ROOT / "scripts/eval/topics_browse.py",
        ROOT / "scripts/eval/topics_browse_runtime.py",
        ROOT / "scripts/eval/dream_scale_assistant.py",
        OUTPUT / "questions-approved.json",
        OUTPUT / "vetting.json",
        OUTPUT.parent / "identity.json",
        OUTPUT.parent / "checkpoints/0300/snapshot.json",
    ]
    paths += sorted((ROOT / "src/reef").rglob("*.py"))
    paths += sorted((ROOT / "src/reef").rglob("*.md"))
    paths += sorted((ROOT / "scripts/conversations").glob("*.py"))
    return {
        str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p): digest(p)
        for p in paths
    }


def check_frozen() -> dict:
    """Refuse changed inputs before every new session and server process."""
    manifest = read(OUTPUT / "manifest.json")
    if manifest["inputs"] != inputs():
        raise ValueError("Frozen baseline inputs changed")
    return manifest


def character_counts(calls: list[dict]) -> dict:
    """Count delivered text once; subtract first JSON protocol field only."""
    total = sum(len(c["output_text"]) for c in calls)
    excluded = 0
    for call in calls:
        text = call["output_text"]
        try:
            payload = json.loads(text)
        except (ValueError, TypeError):
            continue
        if isinstance(payload, dict) and isinstance(
            payload.get("operating_protocol"), str
        ):
            # FastMCP uses compact JSON. Subtract the encoded field and its
            # separator, leaving actual spaces/index/error text in the count.
            encoded = (
                json.dumps("operating_protocol")
                + ":"
                + json.dumps(payload["operating_protocol"], ensure_ascii=False)
            )
            if encoded not in text:
                raise ValueError(
                    "Unexpected protocol serialization; cannot count exactly"
                )
            excluded = len(encoded) + int(len(payload) > 1)
            break
    return {
        "characters_total": total,
        "first_protocol_characters": excluded,
        "characters": total - excluded,
    }


def summarize(rows: list[dict]) -> dict:
    """Describe costs only; do not score or classify answer quality."""
    result = {}
    for kind in sorted({r["kind"] for r in rows}):
        group = [r for r in rows if r["kind"] == kind]
        tools = sorted({t for r in group for t in r["calls_by_kind"]})
        result[kind] = {
            "sessions": len(group),
            "questions": len({r["question_id"] for r in group}),
            **{
                f"median_{k}": median(r[k] for r in group)
                for k in ("calls", "characters", "seconds")
            },
            "median_calls_by_kind": {
                t: median(r["calls_by_kind"].get(t, 0) for r in group) for t in tools
            },
            "total_calls_by_kind": dict(
                sum((Counter(r["calls_by_kind"]) for r in group), Counter())
            ),
        }
    return {"sessions": len(rows), "by_kind": result}


def finish() -> None:
    """Prepare blind judge inputs, with the key kept in a separate private file."""
    check_frozen()
    rows = [read(p) for p in sorted((OUTPUT / "sessions").glob("*.json"))]
    if not (OUTPUT / "finished.json").exists():
        raise ValueError("Finish or stop the run before preparing judging")
    if (OUTPUT / "judging.json").exists():
        raise ValueError("Judging file already exists")
    questions = {
        q["id"]: q for q in read(OUTPUT / "questions-approved.json")["questions"]
    }
    random.Random(SEED + 1).shuffle(rows)
    blind, key = [], []
    for n, r in enumerate(rows, 1):
        q = questions[r["question_id"]]
        identifier = f"case-{n:03}"
        blind.append(
            {
                "id": identifier,
                "question": q["question"],
                "expected_items": [
                    {
                        "engram_ids": x["engram_ids"],
                        "expected_answer": x["expected_answer"],
                    }
                    for x in q["expected_items"]
                ],
                "expected_answer": q.get("expected_answer"),
                "vetter_notes": q["independent_vetting"]["notes"],
                "answer": r["answer"],
            }
        )
        key.append({"id": identifier, "session": r["id"], "question_id": q["id"]})
    write(OUTPUT / "judging.json", blind)
    write(OUTPUT / "judging-key.json", key)
    write(OUTPUT / "measurements.json", summarize(rows))
    print(json.dumps(summarize(rows), indent=2))


def main() -> None:
    """Select a process role before importing product code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("approve", "freeze", "run", "serve", "finish")
    )
    parser.add_argument("--session")
    parser.add_argument("--deadline", type=float)
    args = parser.parse_args()
    configure()
    if args.action == "approve":
        approve()
    elif args.action == "finish":
        finish()
    else:
        import asyncio

        import topics_browse_runtime as runtime

        if args.action == "serve":
            if not args.session or not args.deadline:
                parser.error("serve requires session and deadline")
            runtime.serve(args)
        else:
            asyncio.run(runtime.freeze() if args.action == "freeze" else runtime.run())


if __name__ == "__main__":
    main()
