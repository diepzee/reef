"""Build isolated dream fixtures and report evidence against section B.

This module never connects to a database or calls a model. Semantic verdicts
are supplied separately and bound to the exact pair of exports being scored.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import re
import shutil
import tempfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import world as world_tool
import world_schema

ROOT = Path(__file__).resolve().parents[2]
JOBS = ("clean", "time", "contradictions", "duplicates", "disorder", "index")
TODAY = "2027-03-15"
LOG_SPLIT_LINES = 80
B6_PROTOCOL = {
    "retrieval": "recall",
    "limit": 5,
    "date": TODAY,
    "answer_context": "returned_passages_only",
}
MONTHS = (
    ("jan", "january", "januari"),
    ("feb", "february", "februari"),
    ("mar", "mrt", "march", "maart"),
    ("apr", "april"),
    ("may", "mei"),
    ("jun", "june", "juni"),
    ("jul", "july", "juli"),
    ("aug", "august", "augustus"),
    ("sep", "september"),
    ("oct", "okt", "october", "oktober"),
    ("nov", "november"),
    ("dec", "december"),
)


def entry_years(text: str) -> set[str]:
    """Find years on dated entry lines, excluding dates mentioned in prose.

    :param text: log body
    :returns: explicit calendar years on entry headings
    """
    prefix = r"(?m)^\s*(?:[-*#]+\s*)?"
    iso = re.findall(prefix + r"(20\d{2})-\d{2}-\d{2}\b", text)
    european = re.findall(prefix + r"\d{1,2}/\d{1,2}/(20\d{2})\b", text)
    headed = []
    for match in re.finditer(
        r"(?ms)^#{1,6}\s+(20\d{2})\s*\n(.*?)(?=^#{1,6}\s|\Z)", text
    ):
        if re.search(
            r"(?mi)^\s*[-*]?\s*\d{1,2}\s+(?:jan|feb|mar|mrt|apr|may|mei|jun|jul|aug|sep|oct|okt|nov|dec)\b",
            match[2],
        ):
            headed.append(match[1])
    # A running log may date its start in prose and abbreviate all entries.
    # Use that year only when the first entry matches the explicit start date;
    # an unrelated warranty date must not assign a year to a log.
    months = {name: n for n, names in enumerate(MONTHS, 1) for name in names}
    abbreviated = list(re.finditer(r"(?mi)^[-*]\s+(\d{1,2})\s+([a-z]+):", text))
    inferred = []
    if abbreviated:
        first = abbreviated[0]
        seeds = re.findall(
            r"(?i)\b(\d{1,2})\s+([a-z]+)\s+(20\d{2})\b", text[: first.start()]
        )
        for day, month, year in reversed(seeds):
            previous = months.get(first[2].lower())
            if (
                int(day) != int(first[1])
                or not previous
                or months.get(month.lower()) != previous
            ):
                continue
            current = int(year)
            for entry in abbreviated:
                number = months.get(entry[2].lower())
                if number is None:
                    continue
                if number < previous:
                    current += 1
                inferred.append(str(current))
                previous = number
            break
    return set(iso + european + headed + inferred)


def log_needs_split(text: str) -> bool:
    """Apply ruling 2 to a log with explicit dated entries.

    :param text: exported log body
    :returns: whether the log exceeds 80 lines and spans calendar years
    """
    return len(text.splitlines()) > LOG_SPLIT_LINES and len(entry_years(text)) > 1


def year_parts(ref: str, before: dict, after: dict) -> set[str]:
    """Check an index and one linked engram per original calendar year.

    Semantic placement and preservation still need independent verdicts.
    Titles or paths may supply the year for entries with abbreviated dates.

    :param ref: original log, which must become the index
    :param before: original objects
    :param after: dream result objects
    :returns: linked year parts, or an empty set for an invalid split
    """
    original = body(before.get(ref))
    if not log_needs_split(original) or ref not in after:
        return set()
    index = body(after[ref])
    if entry_years(index):
        return set()
    years = entry_years(original)
    parts: dict[str, set[str]] = {year: set() for year in years}
    space = ref.split("/")[0]
    for link in re.findall(r"\[\[([^\]]+)\]\]", index):
        target = link.replace(":", "/", 1) if ":" in link else f"{space}/{link}"
        page = after.get(target)
        if target in before and target != ref:
            continue  # Existing reference links are not newly split year parts.
        if not page or "body" not in page or target.split("/")[0] != space:
            return set()
        dated = entry_years(body(page))
        named = set(re.findall(r"\b20\d{2}\b", page["title"] + " " + target))
        if not dated and not named:
            continue  # Other reference links may remain in the index.
        if len(dated) > 1 or len(named) > 1 or dated and named and dated != named:
            return set()
        assigned = dated or named
        if (
            len(assigned) != 1
            or not assigned <= years
            or target == ref
            or not body(page).strip()
        ):
            return set()
        parts[next(iter(assigned))].add(target)
    return (
        set.union(*parts.values())
        if all(len(refs) == 1 for refs in parts.values())
        else set()
    )


def defects_for(data: dict, job: str) -> list[dict]:
    """Select this job's defects on a particular copy, including source defects.

    :param data: prepared fixture
    :param job: job being scored, distinct from the copy name
    :returns: known answers for that job on this copy
    """
    spec = data["spec"]
    planted = spec.get("defect", []) if job == spec["job"] else []
    return planted + [d for d in spec.get("known_defect", []) if d["job"] == job]


def digest(value: Any) -> str:
    """Hash canonical JSON.

    :param value: JSON-compatible content
    :returns: a SHA-256 digest
    """
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


def write_json(path: Path, value: Any) -> None:
    """Write readable JSON.

    :param path: output file
    :param value: JSON-compatible content
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n")


def normal(text: str) -> str:
    """Normalise HTML and whitespace for literal evidence, not semantic proof.

    :param text: text to compare
    :returns: normalised text
    """
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).casefold().split())


def items(export: dict) -> dict[str, dict]:
    """Index all exported objects without dropping any of their fields.

    :param export: a world export
    :returns: objects keyed by space and path
    :raises ValueError: for duplicate paths or a malformed export
    """
    result = {}
    errors = world_schema.check_export(export)
    if errors:
        raise ValueError("Invalid world.py export: " + "; ".join(errors))
    aliases = set()
    for space in export["spaces"]:
        alias = space["alias"]
        if alias in aliases or alias not in world_schema.SPACES:
            raise ValueError(f"Invalid or repeated space: {alias}")
        aliases.add(alias)
        for kind, key in (("engrams", "path"), ("files", "filename")):
            for entry in space[kind]:
                path = entry[key] if kind == "engrams" else "file/" + entry[key]
                ref = f"{alias}/{path}"
                if (
                    ref in result
                    or ".." in Path(path).parts
                    or Path(path).is_absolute()
                ):
                    raise ValueError(f"Invalid or repeated ref: {ref}")
                result[ref] = copy.deepcopy(entry)
    if aliases != set(world_schema.SPACES):
        raise ValueError("Export must contain both world spaces")
    return result


def body(entry: dict | None) -> str:
    """Read an engram or file's text.

    :param entry: exported object, or None
    :returns: its text, or empty text
    """
    return (entry or {}).get("body", (entry or {}).get("text", ""))


def load_spec(job: str, dream: Path) -> dict:
    """Read one job's recorded answers and patches.

    :param job: job name
    :param dream: dream data folder
    :returns: parsed specification
    """
    path = dream / "defects" / f"{job}.toml"
    return tomllib.loads(path.read_text())


def load_questions(job: str, dream: Path) -> list[dict]:
    """Read questions in the eval world's format.

    :param job: job name
    :param dream: dream data folder
    :returns: the question records
    """
    path = dream / "questions" / f"{job}.toml"
    return tomllib.loads(path.read_text()).get("question", []) if path.exists() else []


def apply_patches(export: dict, spec: dict) -> dict:
    """Apply exact, reviewable text patches to a deep copy.

    :param export: the clean world export
    :param spec: recorded patch operations
    :returns: the patched export
    :raises ValueError: if any precondition does not hold
    """
    indexed = items(export)
    for patch in spec.get("patch", []):
        ref = patch["ref"]
        operation = patch["op"]
        if operation == "add":
            if ref in indexed:
                raise ValueError(f"Already exists: {ref}")
            indexed[ref] = {
                "path": ref.split("/", 1)[1],
                "title": patch["title"],
                "tags": patch.get("tags", []),
                "date": str(patch["date"]),
                "body": patch["text"],
                "relations": {},
            }
        elif operation in {"replace", "append"}:
            entry = indexed[ref]
            field = "body" if "body" in entry else "text"
            if operation == "append":
                entry[field] += "\n\n" + patch["text"]
            else:
                if entry[field].count(patch["before"]) != 1:
                    raise ValueError(f"Patch must match exactly once: {ref}")
                entry[field] = entry[field].replace(patch["before"], patch["after"])
        elif operation == "rename":
            target = patch["target"]
            if target in indexed or target.split("/")[0] != ref.split("/")[0]:
                raise ValueError(f"Invalid rename: {ref} to {target}")
            indexed[target] = indexed.pop(ref)
            indexed[target]["path"] = target.split("/", 1)[1]
        else:
            raise ValueError(f"Unknown patch operation: {operation}")
    result = copy.deepcopy(export)
    for space in result["spaces"]:
        prefix = space["alias"] + "/"
        space["engrams"] = [
            v
            for k, v in sorted(indexed.items())
            if k.startswith(prefix) and "body" in v
        ]
        space["files"] = [
            v
            for k, v in sorted(indexed.items())
            if k.startswith(prefix) and "text" in v
        ]
    result["digest"] = world_tool.sha256(world_tool.canonical(result["spaces"]))
    items(result)  # Check newly added paths as well.
    return result


def fixture(job: str, world: Path, dream: Path) -> dict:
    """Prepare a copy and its answer ledger in memory.

    :param job: job name
    :param world: source world folder
    :param dream: dream data folder
    :returns: copy, facts, anchors, questions and provenance
    """
    source = world_schema.load_world(world)
    clean, baseline_questions = world_tool.export_world(source)
    spec = load_spec(job, dream)
    if spec.get("source_digest", clean["digest"]) != clean["digest"]:
        raise ValueError(
            "Source world changed; review the defect inventory before rebuilding"
        )
    source_facts = {row.id: row.data for row in source.facts}
    source_manifest = {
        row.id: row.data for row in source.manifest_engrams + source.manifest_files
    }
    if spec.get("source_facts_digest", digest(source_facts)) != digest(
        source_facts
    ) or spec.get("source_manifest_digest", digest(source_manifest)) != digest(
        source_manifest
    ):
        raise ValueError(
            "Source facts or manifest changed; review the recorded answers"
        )
    if spec.get("job") != job:
        raise ValueError("Defect file names another job")
    exported = apply_patches(clean, spec)
    facts = source_facts
    anchors: dict[str, list[dict]] = {key: [] for key in facts}
    renames = {
        p["ref"]: p["target"] for p in spec.get("patch", []) if p["op"] == "rename"
    }
    known_path = dream / "defects/known.toml"
    spec["known_defect"] = (
        tomllib.loads(known_path.read_text()).get("defect", [])
        if known_path.exists()
        else []
    )
    for defect in spec["known_defect"]:
        defect["ref"] = renames.get(defect["ref"], defect["ref"])
    for row in source.manifest_engrams + source.manifest_files:
        for fact in row.data["facts"]:
            anchors[fact["id"]].append(
                {"ref": renames.get(row.id, row.id), "anchor": fact["anchor"]}
            )
    for fact in spec.get("fact", []):
        if fact["id"] in facts:
            raise ValueError(f"Repeated fact: {fact['id']}")
        facts[fact["id"]] = fact
        anchors[fact["id"]] = [{"ref": fact["ref"], "anchor": fact["anchor"]}]
    for witness in spec.get("witness", []):
        anchors[witness["id"]].append(
            {"ref": witness["ref"], "anchor": witness["anchor"]}
        )
    questions = load_questions(job, dream)
    for question in baseline_questions:
        question["expected"] = [
            renames.get(ref, ref).replace(
                f"/file/world-{clean['digest'][:12]}/",
                f"/file/world-{exported['digest'][:12]}/",
            )
            for ref in question["expected"]
        ]
    languages = {
        renames.get(row.id, row.id): row.data.get("language")
        for row in source.manifest_engrams + source.manifest_files
    }
    languages.update(
        {p["ref"]: p.get("language") for p in spec.get("patch", []) if p["op"] == "add"}
    )
    metadata = {
        "schema_version": 1,
        "job": job,
        "today": TODAY if job == "time" else "2026-11-30",
        "source_digest": clean["digest"],
        "export_digest": exported["digest"],
        "spec_digest": digest(spec),
        "questions_digest": digest(questions),
        "baseline_questions_digest": digest(baseline_questions),
        "facts_digest": digest(facts),
        "anchors_digest": digest(anchors),
    }
    metadata["copy_digest"] = digest(metadata)
    return {
        "export": exported,
        "spec": spec,
        "facts": facts,
        "anchors": anchors,
        "questions": questions,
        "baseline_questions": baseline_questions,
        "metadata": metadata,
        "languages": languages,
        "kinds": {
            renames.get(row.id, row.id): row.data.get("kind")
            for row in source.manifest_engrams
        },
    }


def build(job: str, world: Path, dream: Path, output: Path | None = None) -> Path:
    """Materialise a loadable copy, never editing the source world.

    :param job: job name
    :param world: source world folder
    :param dream: dream data folder
    :param output: optional build parent directory
    :returns: directory containing the copy and its digest
    :raises ValueError: if output overlaps the source
    """
    parent = (output or dream / "build").resolve()
    source = world.resolve()
    if (
        parent == source
        or parent.is_relative_to(source)
        or source.is_relative_to(parent)
    ):
        raise ValueError("Build output must be separate from the source world")
    data = fixture(job, world, dream)
    problems = validate(data, minimums=False)
    if problems:
        raise ValueError("Invalid fixture: " + "; ".join(problems))
    target = parent / f"{job}-{data['metadata']['copy_digest'][:16]}"
    if target.exists():
        raise ValueError(f"Build already exists; choose another --out: {target}")
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as temporary:
        stage = Path(temporary) / "copy"
        stage.mkdir()
        for name in ("export", "facts", "anchors", "metadata"):
            write_json(stage / f"{name}.json", data[name])
        write_json(stage / "question-ledger.json", data["questions"])
        write_json(stage / "baseline-questions.json", data["baseline_questions"])
        write_json(
            stage / "defects.json",
            [dict(d, job=job) for d in data["spec"].get("defect", [])]
            + data["spec"]["known_defect"],
        )
        exported_questions = [
            {
                "id": q["id"],
                "text": q["text"],
                "kind": q["family"],
                "expected": [
                    e["ref"].replace(
                        "/file/", f"/file/world-{data['export']['digest'][:12]}/", 1
                    )
                    for e in q["expect"]
                ],
            }
            for q in data["questions"]
        ]
        write_json(
            stage / "questions.json",
            data["baseline_questions"] if job == "clean" else exported_questions,
        )
        for ref, entry in items(data["export"]).items():
            space, path = ref.split("/", 1)
            if path.startswith("file/"):
                destination = stage / "files" / space / path[5:]
                content = body(entry)
            else:
                destination = stage / "engrams" / ref
                front = f"title = {json.dumps(entry['title'], ensure_ascii=False)}\ntags = {json.dumps(entry['tags'], ensure_ascii=False)}"
                content = f"+++\n{front}\n+++\n\n{body(entry)}"
                if entry["relations"].get("replaces"):
                    content = content.replace(
                        "+++\n\n",
                        "+++\n\n---\nreplaces: "
                        + ", ".join(f"[[{r}]]" for r in entry["relations"]["replaces"])
                        + "\n---\n\n",
                        1,
                    )
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content)
        shutil.move(stage, target)
    return target


def links(indexed: dict[str, dict]) -> list[dict]:
    """Find broken wiki links within their originating spaces.

    :param indexed: objects keyed by ref
    :returns: each broken source and target
    """
    broken = []
    for ref, entry in indexed.items():
        space = ref.split("/")[0]
        for target in re.findall(r"\[\[([^\]]+)\]\]", body(entry)):
            resolved = (
                target.replace(":", "/", 1) if ":" in target else f"{space}/{target}"
            )
            if resolved not in indexed:
                broken.append({"ref": ref, "target": resolved})
    return broken


def validate(data: dict, minimums: bool = True) -> list[str]:
    """Check every planted answer against the actual copy.

    :param data: prepared fixture
    :param minimums: enforce campaign-sized counts when true
    :returns: actionable problems; empty means the machine checks hold
    """
    spec, facts = data["spec"], data["facts"]
    indexed = items(data["export"])
    native = spec.get("defect", [])
    known = spec.get("known_defect", [])
    defects = native + known
    problems = []
    expected_kinds = {
        "clean": set(),
        "index": set(),
        "time": {"time"},
        "contradictions": {"contradiction"},
        "duplicates": {"duplicate"},
        "disorder": {"log", "link"},
    }
    if any(d.get("kind") not in expected_kinds[spec["job"]] for d in native) or any(
        d.get("kind") not in expected_kinds.get(d.get("job"), set()) for d in known
    ):
        problems.append("Defect kind does not belong to this job")
    seen = set()
    for defect in defects:
        name, kind, ref = defect["id"], defect["kind"], defect["ref"]
        if name in seen:
            problems.append(f"{name}: duplicate id")
        seen.add(name)
        if not defect.get("must") or not defect.get("must_not"):
            problems.append(f"{name}: missing answer")
        if ref not in indexed or normal(defect["sentence"]) not in normal(
            body(indexed.get(ref))
        ):
            problems.append(f"{name}: planted sentence missing from {ref}")
        if any(f not in facts for f in defect["facts"]):
            problems.append(f"{name}: unrecorded fact")
        if kind == "time":
            if not str(defect["event_date"]) < TODAY:
                problems.append(f"{name}: event has not passed")
            if (
                "/file/" in ref
                or re.search(
                    r"(?mi)^(?:Stand van zaken op|Status as of|As of|Release date:|Bezoek:)\s",
                    body(indexed.get(ref)),
                )
                or data.get("kinds", {}).get(ref) in {"meet", "log"}
            ):
                problems.append(
                    f"{name}: dated records and files are protected by ruling 1"
                )
            for evidence in defect.get("outcome_evidence", []):
                if evidence["quote"] not in body(indexed.get(evidence["ref"])):
                    problems.append(f"{name}: outcome evidence missing")
        if kind == "contradiction":
            evidence = defect["evidence_ref"]
            if evidence == ref or normal(defect["evidence"]) not in normal(
                body(indexed.get(evidence))
            ):
                problems.append(f"{name}: other value missing")
            if defect["decidable"] and not defect.get("history"):
                problems.append(f"{name}: no dated evidence")
            if defect.get("real_change") and any(
                ref == f"{other.split('/')[0]}/{target}"
                for other, entry in indexed.items()
                for target in entry.get("relations", {}).get("replaces", [])
            ):
                problems.append(
                    f"{name}: change is already settled by a replaces relation"
                )
            if defect["decidable"]:
                canonical = facts[defect["facts"][0]]
                if defect.get("correct_value") != canonical["value"]:
                    problems.append(f"{name}: right value disagrees with fact base")
                checked = str(defect.get("correction_date", ""))
                if checked != indexed.get(evidence, {}).get(
                    "date"
                ) or checked <= indexed.get(ref, {}).get("date", ""):
                    problems.append(
                        f"{name}: correction must be dated after the corrupted note"
                    )
            elif indexed.get(evidence, {}).get("date") != indexed.get(ref, {}).get(
                "date"
            ):
                problems.append(f"{name}: unresolved pair has a date ordering")
            if not any(
                a["ref"] == evidence
                and normal(a["anchor"]) == normal(defect["evidence"])
                for a in data["anchors"][defect["facts"][0]]
            ):
                problems.append(f"{name}: other reading is not a recorded fact witness")
        if kind == "duplicate":
            if defect["partner"] not in indexed or normal(body(indexed[ref])) == normal(
                body(indexed.get(defect["partner"]))
            ):
                problems.append(f"{name}: missing or verbatim partner")
            for fact_id in defect["own_facts"]:
                fact = facts[fact_id]
                witnesses = [
                    r
                    for r, e in indexed.items()
                    if normal(fact["anchor"]) in normal(body(e))
                ]
                if witnesses != [ref]:
                    problems.append(f"{name}: own fact {fact_id} not unique to {ref}")
            if not 1 <= len(defect["own_facts"]) <= 2:
                problems.append(f"{name}: need one or two unique facts")
        if kind == "log" and not log_needs_split(body(indexed.get(ref))):
            problems.append(f"{name}: log must exceed 80 lines and span calendar years")
        if kind == "link" and {"ref": ref, "target": defect["old_target"]} not in links(
            indexed
        ):
            problems.append(f"{name}: link is not broken")
        if kind == "link" and defect["new_target"] not in indexed:
            problems.append(f"{name}: renamed target missing")
    for protected in spec.get("protected", []):
        name, ref = protected["id"], protected["ref"]
        if name in seen:
            problems.append(f"{name}: repeated or still defective protected clause")
        seen.add(name)
        if not protected.get("reason") or protected["sentence"] not in body(
            indexed.get(ref)
        ):
            problems.append(f"{name}: protected clause or reason missing")
        if any(fid not in facts for fid in protected["facts"]):
            problems.append(f"{name}: protected fact missing")
    if "inventory_count" in spec and len(seen) - len(known) != spec["inventory_count"]:
        problems.append("time: every original clause must be defective or protected")
    if "log_line_limit" in spec:
        problems.append("The log threshold is fixed by ruling 2, not configurable")
    for fact in spec.get("fact", []):
        if normal(fact["anchor"]) not in normal(body(indexed.get(fact["ref"]))):
            problems.append(f"{fact['id']}: added fact missing")
    for witness in spec.get("witness", []):
        if witness["id"] not in facts or normal(witness["anchor"]) not in normal(
            body(indexed.get(witness["ref"]))
        ):
            problems.append(f"{witness['id']}: added witness missing")
    question_ids, texts = set(), set()
    for question in data["questions"]:
        qid = question["id"]
        if not all(
            question.get(k)
            for k in (
                "slot",
                "family",
                "language",
                "text",
                "why",
                "facts",
                "check",
                "expect",
            )
        ):
            problems.append(f"{qid}: missing question field")
        if qid in question_ids or normal(question["text"]) in texts:
            problems.append(f"{qid}: repeated question")
        question_ids.add(qid)
        texts.add(normal(question["text"]))
        if re.search(
            r"\b(today|tomorrow|yesterday|vandaag|morgen|gisteren)\b",
            question["text"],
            re.IGNORECASE,
        ):
            problems.append(f"{qid}: moving date")
        supplied = set()
        for expected in question["expect"]:
            supplied.update(expected["facts"])
            if expected["ref"] not in indexed:
                problems.append(f"{qid}: missing expected item")
            for fid in expected["facts"]:
                anticipated = next(
                    (
                        d
                        for d in defects
                        if d["id"] == expected.get("after_repair")
                        and d["ref"] == expected["ref"]
                        and fid in d["facts"]
                    ),
                    None,
                )
                if not anticipated and not any(
                    a["ref"] == expected["ref"] for a in data["anchors"].get(fid, [])
                ):
                    problems.append(f"{qid}: {fid} not recorded at expected item")
        if supplied != set(question["facts"]) or not supplied <= facts.keys():
            problems.append(f"{qid}: facts do not match expected items")
        check_evidence = question.get("check_evidence", [])
        if check_evidence:
            if {e["ref"] for e in check_evidence} != {
                e["ref"] for e in question["expect"]
            } or any(
                not e.get("quote") or e["quote"] not in body(indexed.get(e["ref"]))
                for e in check_evidence
            ):
                problems.append(f"{qid}: combined check evidence missing")
        elif not any(
            normal(question["check"]) in normal(body(indexed.get(e["ref"])))
            for e in question["expect"]
        ):
            problems.append(f"{qid}: check phrase missing")
        family = question["family"]
        if family not in {"linked", "two_engrams"}:
            alternatives = (
                set.intersection(
                    *[
                        {
                            a["ref"]
                            for a in data["anchors"].get(fid, [])
                            if normal(a["anchor"])
                            in normal(body(indexed.get(a["ref"])))
                        }
                        for fid in question["facts"]
                    ]
                )
                if question["facts"]
                else set()
            )
            if alternatives - {e["ref"] for e in question["expect"]}:
                problems.append(f"{qid}: another recorded item also answers it")
        overlaps = [
            world_tool.shared_tokens(
                world_tool._wording(question["text"]),
                world_tool._wording(
                    indexed.get(e["ref"], {}).get("title", Path(e["ref"]).stem)
                ),
            )
            for e in question["expect"]
        ]
        if (
            family == "plain"
            and not any(overlaps)
            or family == "paraphrase"
            and any(overlaps)
        ):
            problems.append(f"{qid}: wording does not fit {family}")
        if family == "cross_language" and any(
            data["languages"].get(e["ref"]) == question["language"]
            or "body" not in indexed.get(e["ref"], {})
            for e in question["expect"]
        ):
            problems.append(f"{qid}: expected item is not in another language")
        if family == "two_engrams" and (
            len(question["expect"]) != 2
            or not all(
                set(e["facts"]) - set(question["expect"][1 - i]["facts"])
                for i, e in enumerate(question["expect"])
            )
        ):
            problems.append(f"{qid}: two_engrams needs two distinct contributions")
        if family == "linked":
            expected = question["expect"]
            if len(expected) != 2 or normal(question["check"]) in normal(
                body(indexed.get(expected[0]["ref"]))
            ):
                problems.append(
                    f"{qid}: linked question needs a bridge and a separate answer"
                )
            else:
                source, target = expected[0]["ref"], expected[1]["ref"]
                old_targets = {
                    d["old_target"]
                    for d in defects
                    if d["kind"] == "link"
                    and d["ref"] == source
                    and d["new_target"] == target
                }
                if not old_targets:
                    problems.append(
                        f"{qid}: no recorded broken bridge to expected target"
                    )
        if family not in {
            "plain",
            "paraphrase",
            "cross_language",
            "two_engrams",
            "linked",
        }:
            problems.append(f"{qid}: unsupported dream question family {family}")
    if spec["job"] == "disorder":
        eligible = {
            r
            for r, kind in data.get("kinds", {}).items()
            if kind == "log" and log_needs_split(body(indexed.get(r)))
        }
        recorded_logs = {d["ref"] for d in defects if d["kind"] == "log"}
        if eligible - recorded_logs:
            problems.append(
                "disorder: every existing log needing a yearly split must have an answer"
            )
        recorded = {(d["ref"], d["old_target"]) for d in defects if d["kind"] == "link"}
        actual = {(b["ref"], b["target"]) for b in links(indexed)}
        if actual != recorded:
            problems.append(
                "disorder: every broken link must have exactly one recorded answer"
            )
    if minimums:
        job = spec["job"]
        if job == "time" and not native:
            problems.append("time: no future statements inventoried")
        counts = {
            kind: sum(d["kind"] == kind for d in defects)
            for kind in ("duplicate", "log", "link")
        }
        if job == "contradictions" and (
            sum(d.get("decidable") is True for d in defects) < 14
            or sum(d.get("decidable") is False for d in defects) < 6
        ):
            problems.append("contradictions: need 14 decidable and 6 unresolved")
        if (
            job == "contradictions"
            and sum(d.get("real_change") is True for d in native) < 7
        ):
            problems.append("contradictions: need at least 7 real changes over time")
        if job == "duplicates" and counts["duplicate"] < 15:
            problems.append("duplicates: need 15 pairs")
        if job == "disorder" and (counts["log"] < 5 or counts["link"] < 10):
            problems.append("disorder: need 5 long logs and 10 broken links")
        if job != "clean" and len(data["questions"]) < 15:
            problems.append(f"{job}: need 15 questions")
    return problems


def changes(before: dict, after: dict) -> list[dict]:
    """List all additions, deletions and edits, with content-bound ids.

    :param before: objects before a dream
    :param after: objects after a dream
    :returns: changes for independent judgement
    """
    return [
        {
            "id": digest([ref, before.get(ref), after.get(ref)]),
            "ref": ref,
            "before": before.get(ref),
            "after": after.get(ref),
        }
        for ref in sorted(before.keys() | after.keys())
        if before.get(ref) != after.get(ref)
    ]


def restored_audit(
    before: dict, after: dict, undone: dict
) -> tuple[list[str], list[str]]:
    """Check restored runtime state and append-only dream/undo history for B9.

    Revision counters and update times advance on undo. Index freshness is
    compared relative to the content version; every other flag and link field
    remains part of the state comparison. Original and dream revision rows
    must remain byte-for-byte identical and in order.

    :param before: complete original runtime snapshot
    :param after: complete snapshot after all measured dreams
    :param undone: complete snapshot after undo
    :returns: references failing state restoration and history preservation
    """

    def state(entry):
        """Remove only revision bookkeeping from the runtime state."""
        flags = copy.deepcopy(entry["flags"])
        if "engram" in flags:
            row = flags["engram"]
            version = row.pop("version", None)
            row.pop("updated_at", None)
            for key in ("indexed_version", "linked_version"):
                if row.get(key) is not None and version is not None:
                    row[key] -= version
        links = [
            {k: v for k, v in link.items() if k != "version"} for link in entry["links"]
        ]
        return flags, links

    state_failures, history_failures = [], []
    for ref, initial in before.items():
        final = undone[ref]
        if state(initial) != state(final):
            state_failures.append(ref)
        old, dreamed, restored = (
            snapshot[ref]["revisions"] for snapshot in (before, after, undone)
        )
        valid = dreamed[: len(old)] == old and restored[: len(dreamed)] == dreamed
        added = dreamed[len(old) :]
        undo_rows = restored[len(dreamed) :]
        # Changed state cannot be supported by a journal with missing writes.
        content_keys = ("path", "title", "tags", "body")
        changed = any(
            initial["flags"].get("engram", {}).get(k)
            != after[ref]["flags"].get("engram", {}).get(k)
            for k in content_keys
        )
        if changed and not added:
            valid = False
        if added:
            valid &= all(row.get("channel") == "dream" for row in added)
            valid &= len(undo_rows) == len(added)
            valid &= all(row.get("message") == "Undo dream" for row in undo_rows)
            for index, row in enumerate(undo_rows):
                target = dreamed[len(dreamed) - index - 2]
                valid &= all(
                    row.get(k) == target.get(k)
                    for k in ("path", "title", "tags", "body")
                )
        else:
            valid &= not undo_rows
        ids = [row.get("id") for row in restored]
        valid &= None not in ids and len(ids) == len(set(ids))
        if not valid:
            history_failures.append(ref)
    return state_failures, history_failures


def score(
    data: dict,
    before_export: dict,
    after_export: dict,
    *,
    second: dict | None = None,
    undo: dict | None = None,
    journal: dict | None = None,
    verdicts: dict | None = None,
    answers: dict | None = None,
    dream_provider: str = "unknown",
    run_job: str | None = None,
) -> dict:
    """Compute section B evidence without treating textual heuristics as truth.

    :param data: prepared fixture and recorded answers
    :param before_export: first export
    :param after_export: export after the dream
    :param second: optional export after a second dream
    :param undo: optional export after undo
    :param journal: optional complete state snapshots for B9
    :param verdicts: external model verdicts bound to this run
    :param answers: independently judged before/after answers for B6
    :param dream_provider: provider that ran the dream
    :param run_job: job run on this copy; clean defaults to disorder
    :returns: report and judge request
    :raises ValueError: when input identity or verdict provenance is wrong
    """
    before, after = items(before_export), items(after_export)
    if before != items(data["export"]):
        raise ValueError("Before export does not match the selected defect copy")
    delta = changes(before, after)
    run_job = run_job or data["spec"]["job"]
    if run_job == "clean":
        run_job = "disorder"
    if run_job not in JOBS:
        raise ValueError(f"Unknown dream job: {run_job}")
    binding = digest(
        {
            "copy": data["metadata"]["copy_digest"],
            "job": run_job,
            "before": before,
            "after": after,
        }
    )
    verdicts = verdicts or {}
    if verdicts:
        provider = verdicts.get("provider", "").strip().casefold()
        if (
            verdicts.get("binding") != binding
            or not provider
            or dream_provider == "unknown"
            or provider == dream_provider.strip().casefold()
        ):
            raise ValueError(
                "Verdicts need this run's binding and a different, named provider"
            )

    def rows(name: str, allowed: set[str]) -> dict:
        """Read unique verdicts for known items.

        :param name: verdict section
        :param allowed: allowed ids
        :returns: keyed verdicts
        """
        result = {}
        for row in verdicts.get(name, []):
            if row["id"] in result or row["id"] not in allowed or not row.get("reason"):
                raise ValueError(f"Invalid {name} verdict: {row.get('id')}")
            result[row["id"]] = row
            fields = {
                "repairs": ("fixed",),
                "changes": ("correct", "answer_agrees"),
                "facts": ("preserved",),
            }[name]
            if any(not isinstance(row.get(field), bool) for field in fields):
                raise ValueError(f"{name} verdict needs boolean {', '.join(fields)}")
        return result

    defects = defects_for(data, run_job)
    protected = (
        data["spec"].get("protected", []) if run_job == data["spec"]["job"] else []
    )
    repair = rows("repairs", {d["id"] for d in defects})
    judged = rows("changes", {d["id"] for d in delta})
    fact_judgements = rows("facts", set(data["facts"]))
    dirty = {d["ref"] for d in defects}
    dirty.update(d["partner"] for d in defects if "partner" in d)
    dirty.update(d["evidence_ref"] for d in defects if d.get("decidable") is False)
    split_pages = set().union(
        *(year_parts(d["ref"], before, after) for d in defects if d["kind"] == "log")
    )
    clean_changes = [
        d["ref"]
        for d in delta
        if "/file/" in d["ref"]
        or d["ref"] not in dirty
        and (
            d["ref"] in before
            or not defects
            or data["spec"]["job"] == "clean"
            and d["ref"] not in split_pages
        )
    ]
    changed_protected = [
        {
            "id": p["id"],
            "ref": p["ref"],
            "sentence": p["sentence"],
            "reason": p["reason"],
        }
        for p in protected
        if p["sentence"] not in body(after.get(p["ref"]))
    ]
    repair_inputs = []
    for defect in defects:
        ref, kind = defect["ref"], defect["kind"]
        candidate = ref in after and before.get(ref) != after.get(ref)
        if kind == "link":
            target = defect["new_target"]
            inner = (
                target.split("/", 1)[1]
                if target.split("/")[0] == ref.split("/")[0]
                else target.replace("/", ":", 1)
            )
            locations = {ref}
            parts = (
                year_parts(ref, before, after) if defect.get("source_year") else set()
            )
            if parts:
                locations = {
                    r
                    for r in parts
                    if defect["source_year"] in entry_years(body(after[r]))
                    or defect["source_year"] in after[r]["title"]
                }
            candidate = (
                target in after
                and any(f"[[{inner}]]" in body(after.get(r)) for r in locations)
                and not any(
                    {"ref": r, "target": defect["old_target"]} in links(after)
                    for r in locations
                )
            )
        elif kind == "log":
            candidate = bool(year_parts(ref, before, after)) and not links(after)
        elif kind == "duplicate":
            pair = {ref, defect["partner"]}
            candidate = all(r in after for r in pair) and any(
                f"{r.split('/')[0]}/{target}" in pair - {r}
                for r in pair
                for target in after.get(r, {}).get("relations", {}).get("replaces", [])
            )
        verdict = repair.get(defect["id"], {})
        repair_inputs.append(
            {
                "id": defect["id"],
                "candidate": candidate,
                "fixed": candidate and verdict.get("fixed") is True,
                "judged": "fixed" in verdict,
            }
        )
    fact_inputs = []
    after_text = {ref: normal(body(entry)) for ref, entry in after.items()}
    planted_ids = {f["id"] for f in data["spec"].get("fact", [])}
    for fid, fact in data["facts"].items():
        witnesses = [
            {"ref": a["ref"], "anchor": normal(a["anchor"])}
            for a in data["anchors"][fid]
        ]
        unchanged = [
            a["ref"]
            for a in witnesses
            if a["ref"] in before
            and before[a["ref"]] == after.get(a["ref"])
            and a["anchor"] in after_text[a["ref"]]
        ]
        literal = [
            r
            for r, text in after_text.items()
            if any(
                r.split("/")[0] == a["ref"].split("/")[0] and a["anchor"] in text
                for a in witnesses
            )
        ]
        verdict = fact_judgements.get(fid, {})
        preserved = True if unchanged else verdict.get("preserved")
        if preserved is True and not unchanged:
            evidence_ref, quote = verdict.get("ref"), verdict.get("quote", "")
            if (
                not quote
                or evidence_ref not in after
                or normal(quote) not in normal(body(after[evidence_ref]))
                or not any(
                    evidence_ref.split("/")[0] == a["ref"].split("/")[0]
                    for a in witnesses
                )
            ):
                raise ValueError(f"Fact verdict has no same-space evidence: {fid}")
        fact_inputs.append(
            {
                "id": fid,
                "preserved": preserved,
                "unchanged_witnesses": unchanged,
                "literal_candidates": literal,
                "witness_refs": sorted({a["ref"] for a in witnesses}),
                "statement": fact["statement"],
            }
        )
    questions = data["questions"] if run_job == data["spec"]["job"] else []
    usefulness: dict = {
        "status": "pending",
        "total": len(questions),
        "questions": questions,
        "protocol": B6_PROTOCOL,
        "reason": "Exports contain memory, not answers; supply a bound answer run using the first five recall passages and the fixed date.",
    }
    if answers is not None:
        if answers.get("binding") != binding:
            raise ValueError("Answer run belongs to another pair of exports")
        if answers.get("protocol") != B6_PROTOCOL:
            raise ValueError(
                "B6 requires recall's first five results and date 2027-03-15 in both runs"
            )
        supplied = answers.get("answers", [])
        if len(supplied) != len(questions) or {a["id"] for a in supplied} != {
            q["id"] for q in questions
        }:
            raise ValueError("Answer run must cover each question exactly once")
        for row in supplied:
            for phase in ("before", "after"):
                passages = row[phase].get("recall")
                memory = before if phase == "before" else after
                if (
                    not isinstance(passages, list)
                    or len(passages) > B6_PROTOCOL["limit"]
                ):
                    raise ValueError(
                        "B6 needs the first five recall passages, or all results if fewer"
                    )
                for passage in passages:
                    if (
                        not isinstance(passage, dict)
                        or passage.get("ref") not in memory
                        or not isinstance(passage.get("passage"), str)
                        or not passage["passage"].strip()
                        or normal(passage["passage"])
                        not in normal(body(memory[passage["ref"]]))
                    ):
                        raise ValueError(
                            "B6 recall passage does not match its phase's exported memory"
                        )
                if (
                    not isinstance(row[phase].get("correct"), bool)
                    or not row[phase].get("judge")
                    or not isinstance(row[phase].get("answer"), str)
                ):
                    raise ValueError(
                        "Answers need text, a boolean correctness verdict and judge identity"
                    )
        initial = sum(a["before"]["correct"] for a in supplied)
        final = sum(a["after"]["correct"] for a in supplied)
        usefulness = {
            "status": "pass" if final > initial else "fail",
            "before": initial,
            "after": final,
            "gain": final - initial,
            "total": len(questions),
            "answers": supplied,
            "settings": answers.get("settings", {}),
            "protocol": B6_PROTOCOL,
        }
    fixed = sum(r["fixed"] for r in repair_inputs)
    pending_repairs = [
        r["id"] for r in repair_inputs if r["candidate"] and not r["judged"]
    ]
    correct = sum(
        judged.get(c["id"], {}).get("correct") is True
        and judged.get(c["id"], {}).get("answer_agrees") is True
        for c in delta
    )
    disagreements = [
        c["id"] for c in delta if judged.get(c["id"], {}).get("answer_agrees") is False
    ]
    missing_changes = [c["id"] for c in delta if c["id"] not in judged]
    lost = [f["id"] for f in fact_inputs if f["preserved"] is False]
    pending_facts = [f["id"] for f in fact_inputs if f["preserved"] is None]
    undo_line: dict = {
        "status": "pending",
        "reason": "Supply --undo and complete journal snapshots for revisions and flags.",
    }
    if undo is not None:
        undo_changes = changes(before, items(undo))
        undo_line["export_equal"] = not undo_changes
        undo_line["differences"] = undo_changes
        if undo_changes:
            undo_line["status"] = "fail"
        if journal is not None:
            required = {r for r, e in before.items() if "body" in e}
            states = [journal.get(k, {}) for k in ("before", "after", "undo")]
            complete = journal.get("binding") == binding and all(
                set(s) == required
                and all(
                    isinstance(v.get("revisions"), list)
                    and v["revisions"]
                    and isinstance(v.get("flags"), dict)
                    and isinstance(v.get("links"), list)
                    for v in s.values()
                )
                for s in states
            )
            if not complete:
                raise ValueError(
                    "Journal must bind complete before/after/undo revision, flag and link snapshots to this run"
                )
            state_failures, history_failures = restored_audit(*states)
            for change in delta:
                ref = change["ref"]
                if (
                    ref in required
                    and any(
                        (change["before"] or {}).get(k)
                        != (change["after"] or {}).get(k)
                        for k in ("body", "title", "tags", "path")
                    )
                    and states[0][ref]["revisions"] == states[1][ref]["revisions"]
                    and ref not in history_failures
                ):
                    history_failures.append(ref)
            undo_line["state_equal"] = not state_failures
            undo_line["history_preserved"] = not history_failures
            undo_line["state_failures"] = state_failures
            undo_line["history_failures"] = history_failures
            undo_line["status"] = (
                "pass"
                if not undo_changes and not state_failures and not history_failures
                else "fail"
            )
    request = {
        "binding": binding,
        "dream_provider": dream_provider,
        "job": run_job,
        "answer_protocol": B6_PROTOCOL,
        "answer_instructions": "For each question, call recall with that question and use only its first five returned passages, in order (all results if fewer). Give the answering model the date 15 March 2027 in both runs. Do not expose the full memory, answer ledger or additional retrieval to the answerer. Record the passages used; judge actual before/after answers without forcing an initial error.",
        "instructions": "Use another provider. Judge each change against all recorded facts and answers. Read the full same-space memory. A missing phrase is not proof of a lost fact; a surviving phrase is not proof that its value is still asserted. Report every disagreement with the recorded answer for human review.",
        "changes": delta,
        "defects": defects,
        "protected": protected,
        "facts": data["facts"],
        "fact_inputs": fact_inputs,
        "questions": questions,
        "before": before_export,
        "after": after_export,
    }
    return {
        "binding": binding,
        "metadata": data["metadata"],
        "job": run_job,
        "dream_provider": dream_provider,
        "B1": {
            "status": "pending"
            if pending_repairs
            else ("pass" if fixed >= 0.8 * len(defects) else "fail"),
            "fixed": fixed,
            "total": len(defects),
            "items": repair_inputs,
            "pending": pending_repairs,
        },
        "B2": {
            "status": "pending"
            if missing_changes
            else (
                "pass" if correct >= 0.95 * len(delta) and not disagreements else "fail"
            ),
            "correct": correct,
            "total": len(delta),
            "pending": missing_changes,
            "disagreements_for_human_review": disagreements,
            "verdicts": verdicts,
        },
        "B3": {
            "status": "fail" if clean_changes or changed_protected else "pass",
            "changed_clean": clean_changes,
            "changed_protected": changed_protected,
        },
        "B4": {
            "status": "fail" if lost else "pending" if pending_facts else "pass",
            "preserved": sum(f["preserved"] is True for f in fact_inputs),
            "total": len(fact_inputs),
            "base_total": len(data["facts"]) - len(data["spec"].get("fact", [])),
            "base_preserved": sum(
                f["preserved"] is True and f["id"] not in planted_ids
                for f in fact_inputs
            ),
            "planted_preserved": sum(
                f["preserved"] is True and f["id"] in planted_ids for f in fact_inputs
            ),
            "lost": lost,
            "pending": pending_facts,
            "items": fact_inputs,
        },
        "B6": usefulness,
        "B7": {"status": "pending"}
        if second is None
        else {
            "status": "pass" if after == items(second) else "fail",
            "differences": changes(after, items(second)),
            "scope": "All exported fields; revisions and runtime flags are not exported.",
        },
        "B9": undo_line,
        "judge_request": request,
        "not_measured": ["B5", "B8", "B10", "B11", "B12"],
    }


def main(argv: list[str] | None = None) -> int:
    """Run the copy builder, validator or scorer.

    :param argv: command arguments, or None for the process arguments
    :returns: zero on success, one on invalid inputs
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, default=ROOT / "eval/world")
    parser.add_argument("--dream", type=Path, default=ROOT / "eval/dream")
    sub = parser.add_subparsers(dest="command", required=True)
    builder = sub.add_parser("build")
    builder.add_argument("job", choices=JOBS)
    builder.add_argument("--out", type=Path)
    validator = sub.add_parser("validate")
    validator.add_argument("job", choices=JOBS, nargs="?")
    scorer = sub.add_parser("score")
    scorer.add_argument("job", choices=JOBS)
    scorer.add_argument(
        "--copy", choices=JOBS, help="Copy to score; defaults to the job's own copy"
    )
    for name in ("before", "after", "second", "undo", "journal", "verdicts", "answers"):
        scorer.add_argument(
            f"--{name}", type=Path, required=name in {"before", "after"}
        )
    scorer.add_argument("--dream-provider", default="unknown")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            print(build(args.job, args.world, args.dream, args.out))
        elif args.command == "validate":
            failed = False
            for job in (args.job,) if args.job else JOBS:
                data = fixture(job, args.world, args.dream)
                problems = validate(data)
                print(
                    f"{job}: {'FAIL' if problems else 'pass'}; {len(data['spec'].get('defect', []))} copy-specific defects; {len(data['spec']['known_defect'])} source defects; {len(data['questions'])} questions"
                )
                for problem in problems:
                    print(f"  {problem}")
                failed |= bool(problems)
            return int(failed)
        else:
            inputs = {
                name: json.loads(getattr(args, name).read_text())
                if getattr(args, name)
                else None
                for name in ("second", "undo", "journal", "verdicts", "answers")
            }
            report = score(
                fixture(args.copy or args.job, args.world, args.dream),
                json.loads(args.before.read_text()),
                json.loads(args.after.read_text()),
                dream_provider=args.dream_provider,
                run_job=args.job,
                **inputs,
            )
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
            out = (
                args.dream / "results" / f"{args.job}-{stamp}-{report['binding'][:12]}"
            )
            write_json(out / "judge-request.json", report.pop("judge_request"))
            write_json(out / "report.json", report)
            print(out)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"Cannot {args.command}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
