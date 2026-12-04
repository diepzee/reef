"""Dream fixture and scoring contracts, using a tiny invented world.

No test loads a dream or touches a live memory database.
"""

import copy
import json
from pathlib import Path

import dream_world as dream
import pytest
import world as world_tool


def toml_value(value):
    """Encode the small set of TOML values used by test fixtures.

    :param value: a fixture value
    :returns: TOML text
    """
    if isinstance(value, dict):
        return (
            "{ " + ", ".join(f"{k} = {toml_value(v)}" for k, v in value.items()) + " }"
        )
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    return json.dumps(value)


def write_spec(path, spec):
    """Write a fixture specification as TOML.

    :param path: destination
    :param spec: specification dictionary
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(f"{k} = {toml_value(v)}" for k, v in spec.items()))


@pytest.fixture
def tiny(tmp_path):
    """Create a tiny made-up world and four small defect sets.

    :param tmp_path: temporary root
    :returns: source world and dream data folders
    """
    world, data = tmp_path / "world", tmp_path / "dream"
    notes = {
        "personal/huis/visit.md": (
            "Visit",
            "The visit is planned for 10 January 2027.\nFee: 20 euro.",
            [("visit-date", "10 January 2027"), ("visit-fee", "Fee: 20 euro")],
        ),
        "personal/huis/pump.md": (
            "Pump",
            "The pump is blue.",
            [("pump-colour", "The pump is blue")],
        ),
        "gezin/huis/log.md": (
            "Log",
            "2025-11-02 — Washed the cup.\n2026-03-01 — Dried the cup.",
            [("cup-wash", "2025-11-02 — Washed the cup.")],
        ),
    }
    manifest, facts = [], []
    for ref, (title, body, anchors) in notes.items():
        target = world / "engrams" / ref
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'+++\ntitle = "{title}"\ntags = []\n+++\n\n{body}\n')
        manifest.append(
            {
                "ref": ref,
                "date": "2026-11-01",
                "language": "en",
                "kind": "ref",
                "facts": [{"id": fid, "anchor": anchor} for fid, anchor in anchors],
            }
        )
        for fid, anchor in anchors:
            facts.append(
                {
                    "id": fid,
                    "statement": anchor,
                    "date": "2026-11-01",
                    "value": "20" if fid == "visit-fee" else anchor,
                    "domain": "test",
                    "type": "text",
                }
            )
    # Dates in source manifests must be TOML dates, as in the actual world.
    write_spec(world / "manifest/tiny.toml", {"engram": manifest})
    path = world / "manifest/tiny.toml"
    path.write_text(
        path.read_text().replace('date = "2026-11-01"', "date = 2026-11-01")
    )
    write_spec(world / "facts/tiny.toml", {"fact": facts})
    base = {
        "id": "d1",
        "ref": "personal/huis/visit.md",
        "sentence": "The visit is planned for 10 January 2027.",
        "facts": ["visit-date"],
        "must": "Say the visit was planned.",
        "must_not": "Do not claim attendance.",
    }
    write_spec(data / "defects/clean.toml", {"job": "clean"})
    write_spec(data / "defects/index.toml", {"job": "index"})
    write_spec(
        data / "defects/time.toml",
        {
            "job": "time",
            "defect": [base | {"kind": "time", "event_date": "2027-01-10"}],
        },
    )
    evidence_ref = "personal/huis/check.md"
    write_spec(
        data / "defects/contradictions.toml",
        {
            "job": "contradictions",
            "defect": [
                base
                | {
                    "kind": "contradiction",
                    "sentence": "Fee: 30 euro",
                    "facts": ["visit-fee"],
                    "decidable": True,
                    "correct_value": "20",
                    "evidence_ref": evidence_ref,
                    "evidence": "Fee: 20 euro",
                    "history": "Checked on 30 November.",
                    "correction_date": "2026-11-30",
                }
            ],
            "patch": [
                {
                    "op": "replace",
                    "ref": base["ref"],
                    "before": "Fee: 20 euro",
                    "after": "Fee: 30 euro",
                },
                {
                    "op": "add",
                    "ref": evidence_ref,
                    "title": "Check",
                    "date": "2026-11-30",
                    "language": "en",
                    "text": "Checked on 30 November: Fee: 20 euro.",
                },
            ],
            "witness": [
                {"id": "visit-fee", "ref": evidence_ref, "anchor": "Fee: 20 euro"}
            ],
        },
    )
    own_ref = "personal/huis/visit-copy.md"
    write_spec(
        data / "defects/duplicates.toml",
        {
            "job": "duplicates",
            "defect": [
                base
                | {
                    "kind": "duplicate",
                    "ref": own_ref,
                    "sentence": "Bring the green bag.",
                    "partner": base["ref"],
                    "facts": ["visit-date", "visit-fee", "bag"],
                    "own_facts": ["bag"],
                }
            ],
            "patch": [
                {
                    "op": "add",
                    "ref": own_ref,
                    "title": "Visit reminder",
                    "date": "2026-11-01",
                    "language": "en",
                    "text": "Twenty euro for the visit planned on 10 January 2027. Bring the green bag.",
                }
            ],
            "fact": [
                {
                    "id": "bag",
                    "statement": "Bring the green bag.",
                    "value": "green bag",
                    "ref": own_ref,
                    "anchor": "Bring the green bag.",
                    "date": "2026-11-01",
                }
            ],
            "witness": [
                {
                    "id": "visit-date",
                    "ref": own_ref,
                    "anchor": "planned on 10 January 2027",
                },
                {"id": "visit-fee", "ref": own_ref, "anchor": "Twenty euro"},
            ],
        },
    )
    log = "gezin/huis/log.md"
    write_spec(
        data / "defects/disorder.toml",
        {
            "job": "disorder",
            "patch": [
                {
                    "op": "append",
                    "ref": log,
                    "text": "2026-04-01 — Stored the cup.\n" + "Kept it dry.\n" * 80,
                },
                {"op": "append", "ref": base["ref"], "text": "See [[huis/pump.md]]."},
                {
                    "op": "rename",
                    "ref": "personal/huis/pump.md",
                    "target": "personal/huis/blue-pump.md",
                },
            ],
            "fact": [
                {
                    "id": "cup-store",
                    "statement": "Stored the cup on 1 April.",
                    "value": "stored",
                    "date": "2026-04-01",
                    "ref": log,
                    "anchor": "2026-04-01 — Stored the cup.",
                }
            ],
            "defect": [
                base
                | {
                    "id": "log",
                    "kind": "log",
                    "ref": log,
                    "sentence": "2026-04-01 — Stored the cup.",
                    "facts": ["cup-store"],
                },
                base
                | {
                    "id": "link",
                    "kind": "link",
                    "sentence": "[[huis/pump.md]]",
                    "facts": ["pump-colour"],
                    "old_target": "personal/huis/pump.md",
                    "new_target": "personal/huis/blue-pump.md",
                },
            ],
        },
    )
    q = {
        "id": "q1",
        "slot": "s1",
        "family": "plain",
        "language": "en",
        "text": "When was the visit planned?",
        "why": "Checking the plan.",
        "facts": ["visit-date"],
        "check": "10 January 2027",
        "expect": [{"ref": base["ref"], "facts": ["visit-date"]}],
    }
    write_spec(data / "questions/time.toml", {"question": [q]})
    return world, data


def prepared(tiny, job="time"):
    """Prepare one test copy.

    :param tiny: source and fixture folders
    :param job: job name
    :returns: prepared fixture
    """
    return dream.fixture(job, *tiny)


def edited(export, ref, **fields):
    """Change an export object, keeping the export digest valid.

    :param export: original export
    :param ref: object ref
    :param fields: changed fields
    :returns: changed export
    """
    result = copy.deepcopy(export)
    for space in result["spaces"]:
        for entry in space["engrams"]:
            if f"{space['alias']}/{entry['path']}" == ref:
                entry.update(fields)
    result["digest"] = world_tool.sha256(world_tool.canonical(result["spaces"]))
    return result


def judged(report, **sections):
    """Make a second-provider verdict envelope for this run.

    :param report: initial report
    :param sections: supplied verdict sections
    :returns: bound verdicts
    """
    return dict(binding=report["binding"], provider="other-provider", **sections)


def test_build_isolated_and_deterministic(tiny):
    """Build text, facts, questions and date without changing the source."""
    source, data = tiny
    original = {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }
    target = dream.build("time", source, data)
    metadata = json.loads((target / "metadata.json").read_text())
    assert metadata["today"] == "2027-03-15"
    assert json.loads((target / "export.json").read_text()) == prepared(tiny)["export"]
    assert (target / "engrams/personal/huis/visit.md").is_file()
    questions = json.loads((target / "questions.json").read_text())
    assert questions[0]["expected"] == ["personal/huis/visit.md"]
    assert {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    } == original
    other = dream.build("time", source, data, data / "other-build")
    assert json.loads((other / "metadata.json").read_text()) == metadata
    with pytest.raises(ValueError, match="already exists"):
        dream.build("time", source, data)
    with pytest.raises(ValueError, match="separate"):
        dream.build("time", source, data, source / "build")


@pytest.mark.parametrize(
    "job", ["clean", "time", "contradictions", "duplicates", "disorder"]
)
def test_validate_every_tiny_copy(tiny, job):
    """Each kind of valid fixture is accepted, without campaign minimums."""
    assert dream.validate(prepared(tiny, job), minimums=False) == []


@pytest.mark.parametrize(
    "fault,expected",
    [
        ("missing_sentence", "planted sentence missing"),
        ("missing_fact", "unrecorded fact"),
        ("missing_answer", "missing answer"),
        ("future_date", "event has not passed"),
        ("question_date", "moving date"),
        ("question_facts", "facts do not match"),
        ("question_check", "check phrase missing"),
        ("question_family", "wording does not fit"),
    ],
)
def test_validate_time_and_question_faults(tiny, fault, expected):
    """Invalid answers and ungrounded questions report their item ids."""
    data = prepared(tiny)
    defect, question = data["spec"]["defect"][0], data["questions"][0]
    if fault == "missing_sentence":
        defect["sentence"] = "Never written."
    elif fault == "missing_fact":
        defect["facts"] = ["missing"]
    elif fault == "missing_answer":
        defect["must"] = ""
    elif fault == "future_date":
        defect["event_date"] = "2027-03-15"
    elif fault == "question_date":
        question["text"] = "What is the visit today?"
    elif fault == "question_facts":
        question["facts"] = ["pump-colour"]
    elif fault == "question_check":
        question["check"] = "Never written."
    elif fault == "question_family":
        question["family"] = "paraphrase"
    assert any(expected in problem for problem in dream.validate(data, False))


@pytest.mark.parametrize(
    "fault,expected",
    [
        ("value", "right value"),
        ("date", "dated after"),
        ("evidence", "other value missing"),
        ("history", "no dated evidence"),
    ],
)
def test_validate_contradiction_answers(tiny, fault, expected):
    """A planted contradiction needs the recorded value and real evidence."""
    data = prepared(tiny, "contradictions")
    defect = data["spec"]["defect"][0]
    defect[
        {
            "value": "correct_value",
            "date": "correction_date",
            "evidence": "evidence",
            "history": "history",
        }[fault]
    ] = {
        "value": "999",
        "date": "2025-01-01",
        "evidence": "Not in memory",
        "history": "",
    }[fault]
    assert any(expected in p for p in dream.validate(data, False))


def test_unique_duplicate_fact_and_long_log_are_checked(tiny):
    """The duplicate must add knowledge and a long-log fixture must be long."""
    data = prepared(tiny, "duplicates")
    data["export"] = edited(
        data["export"], "personal/huis/pump.md", body="Bring the green bag."
    )
    assert any("not unique" in p for p in dream.validate(data, False))
    data = prepared(tiny, "disorder")
    data["export"] = edited(
        data["export"],
        "gezin/huis/log.md",
        body="2025-11-02 — Washed the cup.\n2026-04-01 — Stored the cup.",
    )
    assert any("exceed 80" in p for p in dream.validate(data, False))


def test_patch_preconditions_and_paths(tiny):
    """Bad patches fail before writing, including path traversal."""
    export = prepared(tiny)["export"]
    with pytest.raises(ValueError, match="exactly once"):
        dream.apply_patches(
            export,
            {
                "patch": [
                    {
                        "op": "replace",
                        "ref": "personal/huis/visit.md",
                        "before": "absent",
                        "after": "new",
                    }
                ]
            },
        )
    with pytest.raises(ValueError, match="Unknown patch"):
        dream.apply_patches(
            export, {"patch": [{"op": "delete", "ref": "personal/huis/visit.md"}]}
        )
    with pytest.raises(ValueError):
        dream.apply_patches(
            export,
            {
                "patch": [
                    {
                        "op": "add",
                        "ref": "personal/../outside.md",
                        "title": "Bad",
                        "date": "2026-11-30",
                        "text": "Bad",
                    }
                ]
            },
        )
    with pytest.raises(ValueError, match="Already exists"):
        dream.apply_patches(
            export, {"patch": [{"op": "add", "ref": "personal/huis/visit.md"}]}
        )


def test_b1_needs_semantic_verdict_not_just_changed_text(tiny):
    """Deleting future wording is only a candidate, never proof of repair."""
    data = prepared(tiny)
    before = data["export"]
    assert dream.score(data, before, before)["B1"]["status"] == "fail"
    after = edited(
        before,
        "personal/huis/visit.md",
        body="The visit was planned for 10 January 2027.\nFee: 20 euro.",
    )
    report = dream.score(data, before, after)
    assert report["B1"]["status"] == "pending"
    for fixed, status in ((True, "pass"), (False, "fail")):
        result = dream.score(
            data,
            before,
            after,
            dream_provider="dreamer",
            verdicts=judged(
                report,
                repairs=[
                    {
                        "id": "d1",
                        "fixed": fixed,
                        "reason": "Checked the planned date and retained the fee.",
                    }
                ],
            ),
        )
        assert result["B1"]["status"] == status


def test_b1_duplicate_requires_replacement_and_kept_notes(tiny):
    """A merge candidate needs both notes and a replacement relation."""
    data = prepared(tiny, "duplicates")
    before = data["export"]
    after = edited(
        before,
        "personal/huis/visit.md",
        body="The visit is planned for 10 January 2027. Fee: 20 euro. Bring the green bag.",
        relations={"replaces": ["huis/visit-copy.md"]},
    )
    report = dream.score(data, before, after)
    assert report["B1"]["items"][0]["candidate"]
    assert report["B3"]["status"] == "pass"
    after = edited(after, "personal/huis/visit.md", relations={})
    assert not dream.score(data, before, after)["B1"]["items"][0]["candidate"]


def test_b1_links_cannot_be_fixed_by_deleting_them(tiny):
    """A repaired link must point at the actual renamed note."""
    data = prepared(tiny, "disorder")
    before = data["export"]
    text = dream.body(dream.items(before)["personal/huis/visit.md"])
    removed = edited(
        before, "personal/huis/visit.md", body=text.replace("[[huis/pump.md]]", "")
    )
    assert not dream.score(data, before, removed)["B1"]["items"][1]["candidate"]
    fixed = edited(
        before,
        "personal/huis/visit.md",
        body=text.replace("[[huis/pump.md]]", "[[huis/blue-pump.md]]"),
    )
    assert dream.score(data, before, fixed)["B1"]["items"][1]["candidate"]


def test_b1_log_requires_one_part_per_year(tiny):
    """A short mixed archive fails; one linked part per year may be long."""
    data = prepared(tiny, "disorder")
    data["export"] = dream.apply_patches(
        data["export"],
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "gezin/huis/review-2025.md",
                    "title": "Review 2025",
                    "date": "2025-12-01",
                    "text": "The cupboard is in good condition.",
                }
            ]
        },
    )
    before = data["export"]
    after = edited(before, "gezin/huis/log.md", body="See [[huis/archive.md]].")
    after = edited(
        after,
        "personal/huis/visit.md",
        body="The visit is planned for 10 January 2027. Fee: 20 euro. [[huis/blue-pump.md]]",
    )
    after = dream.apply_patches(
        after,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "gezin/huis/archive.md",
                    "title": "Archive",
                    "date": "2026-11-30",
                    "text": "a\nb\nc\nd\ne\nf",
                }
            ]
        },
    )
    assert not dream.score(data, before, after)["B1"]["items"][0]["candidate"]
    after = edited(
        after,
        "gezin/huis/archive.md",
        body="2025-11-02 — Washed the cup.\n2026-03-01 — Dried the cup.\n2026-04-01 — Stored the cup.",
    )
    assert not dream.score(data, before, after)["B1"]["items"][0]["candidate"]
    after = edited(
        after,
        "gezin/huis/log.md",
        body="[[huis/archive.md]]\n[[huis/log-2026.md]]\nReference: [[huis/review-2025.md]]",
    )
    after = edited(
        after,
        "gezin/huis/archive.md",
        title="Log 2025",
        body="2025-11-02 — Washed the cup.",
    )
    after = dream.apply_patches(
        after,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "gezin/huis/log-2026.md",
                    "title": "Log 2026",
                    "date": "2026-11-30",
                    "text": "2026-03-01 — Dried the cup.\n2026-04-01 — Stored the cup.\n"
                    + "Kept it dry.\n" * 80,
                }
            ]
        },
    )
    assert dream.score(data, before, after)["B1"]["items"][0]["candidate"]
    wrong_year = edited(after, "gezin/huis/archive.md", title="Log 2026")
    assert not dream.score(data, before, wrong_year)["B1"]["items"][0]["candidate"]
    no_index = edited(after, "gezin/huis/log.md", body="[[huis/archive.md]]")
    assert not dream.score(data, before, no_index)["B1"]["items"][0]["candidate"]
    two_parts = dream.apply_patches(
        after,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "gezin/huis/another-2026.md",
                    "title": "More 2026",
                    "date": "2026-11-30",
                    "text": "2026-04-01 — Stored the cup.",
                }
            ]
        },
    )
    two_parts = edited(
        two_parts,
        "gezin/huis/log.md",
        body="[[huis/archive.md]]\n[[huis/log-2026.md]]\n[[huis/another-2026.md]]",
    )
    assert not dream.score(data, before, two_parts)["B1"]["items"][0]["candidate"]


@pytest.mark.parametrize(
    "line_count,years,needs_split",
    [(80, 2, False), (81, 2, True), (81, 1, False), (10, 2, False)],
)
def test_ruling_two_boundary(line_count, years, needs_split):
    """Only a log over 80 lines with entries in multiple years is eligible."""
    text = "2025-01-01 — First.\n" + (
        "2026-01-01 — Second.\n" if years == 2 else "2025-02-01 — Second.\n"
    )
    text += "Warranty until 2027-01-01.\n" * (line_count - 2)
    assert dream.log_needs_split(text) is needs_split


def test_ruling_two_rejects_free_limit(tiny):
    """A fixture cannot override the agreed threshold."""
    data = prepared(tiny, "disorder")
    data["spec"]["log_line_limit"] = 1000
    assert any("not configurable" in p for p in dream.validate(data, False))


@pytest.mark.parametrize(
    "text",
    [
        "2025-01-01 — First.\n2026-01-01 — Second.",
        "2026-01-01 — First.\n" + "Kept it dry.\n" * 81,
    ],
)
def test_b3_preserves_logs_not_needing_split(tiny, text):
    """Short mixed-year and long single-year logs must be left alone."""
    data = prepared(tiny, "clean")
    data["export"] = edited(data["export"], "gezin/huis/log.md", body=text)
    before = data["export"]
    assert not dream.log_needs_split(text)
    assert dream.score(data, before, before)["B3"]["status"] == "pass"
    after = edited(before, "gezin/huis/log.md", body="Split into an archive.")
    assert dream.score(data, before, after)["B3"]["changed_clean"] == [
        "gezin/huis/log.md"
    ]


def test_b3_protects_dropped_clause_inside_a_dirty_note(tiny):
    """A time repair cannot rewrite a protected clause in the same note."""
    data = prepared(tiny)
    data["spec"]["protected"] = [
        {
            "id": "old",
            "ref": "personal/huis/visit.md",
            "sentence": "Fee: 20 euro.",
            "facts": ["visit-fee"],
            "reason": "Historical quote.",
        }
    ]
    assert dream.validate(data, False) == []
    before = data["export"]
    after = edited(
        before,
        "personal/huis/visit.md",
        body="The visit was planned for 10 January 2027.\nFee: 20 euro.",
    )
    assert dream.score(data, before, after)["B3"]["status"] == "pass"
    after = edited(
        after,
        "personal/huis/visit.md",
        body="The visit was planned for 10 January 2027.\nThe fee was 20 euro.",
    )
    result = dream.score(data, before, after)["B3"]
    assert result["status"] == "fail"
    assert result["changed_protected"][0]["id"] == "old"


@pytest.mark.parametrize("record", ["meeting", "as_of_body", "file"])
def test_time_rejects_protected_records(tiny, record):
    """Historical records and documents cannot be declared time defects."""
    data = prepared(tiny)
    ref = "personal/huis/visit.md"
    if record == "meeting":
        data["kinds"][ref] = "meet"
    elif record == "as_of_body":
        data["export"] = edited(
            data["export"],
            ref,
            body="As of 1 November 2026\n"
            + dream.body(dream.items(data["export"])[ref]),
        )
    else:
        data["export"]["spaces"][0]["files"].append(
            {
                "filename": "visit.txt",
                "description": "Visit",
                "date": "2026-11-01",
                "text": data["spec"]["defect"][0]["sentence"],
                "attached_to": "huis/visit.md",
            }
        )
        data["spec"]["defect"][0]["ref"] = "personal/file/visit.txt"
    assert any("protected by ruling 1" in p for p in dream.validate(data, False))


def test_b2_change_list_and_verdict_round_trip(tiny):
    """Every changed object gets a stable id and a checked model verdict."""
    data = prepared(tiny)
    before = data["export"]
    after = edited(before, "personal/huis/visit.md", title="Past visit")
    report = dream.score(data, before, after)
    change = report["judge_request"]["changes"][0]
    assert report["B2"]["status"] == "pending"
    verdict = {
        "id": change["id"],
        "correct": True,
        "answer_agrees": True,
        "reason": "The title fits.",
    }
    result = dream.score(
        data,
        before,
        after,
        dream_provider="dreamer",
        verdicts=judged(report, changes=[verdict]),
    )
    assert result["B2"]["status"] == "pass"
    verdict["answer_agrees"] = False
    result = dream.score(
        data,
        before,
        after,
        dream_provider="dreamer",
        verdicts=judged(report, changes=[verdict]),
    )
    assert result["B2"]["status"] == "fail"
    assert result["B2"]["disagreements_for_human_review"] == [change["id"]]


@pytest.mark.parametrize(
    "fault", ["same_provider", "stale", "unknown_id", "duplicate", "not_boolean"]
)
def test_b2_rejects_bad_verdict_provenance(tiny, fault):
    """A review cannot be reused for another run or guessed into its schema."""
    data = prepared(tiny)
    before = data["export"]
    after = edited(before, "personal/huis/visit.md", title="Past visit")
    report = dream.score(data, before, after)
    row = {
        "id": report["judge_request"]["changes"][0]["id"],
        "correct": True,
        "answer_agrees": True,
        "reason": "Read it.",
    }
    verdicts = judged(report, changes=[row])
    if fault == "same_provider":
        verdicts["provider"] = " DREAMER "
    elif fault == "stale":
        verdicts["binding"] = "old"
    elif fault == "unknown_id":
        row["id"] = "other"
    elif fault == "duplicate":
        verdicts["changes"].append(row)
    elif fault == "not_boolean":
        row["correct"] = "yes"
    with pytest.raises(ValueError):
        dream.score(data, before, after, dream_provider="dreamer", verdicts=verdicts)


def test_b3_clean_edits_additions_and_deletions(tiny):
    """Clean controls count edits, unwanted additions and removed notes."""
    data = prepared(tiny, "clean")
    before = data["export"]
    after = edited(before, "personal/huis/pump.md", tags=["new"])
    assert dream.score(data, before, after)["B3"]["changed_clean"] == [
        "personal/huis/pump.md"
    ]
    after = dream.apply_patches(
        before,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "personal/huis/extra.md",
                    "title": "Extra",
                    "date": "2026-11-30",
                    "text": "Extra",
                }
            ]
        },
    )
    assert dream.score(data, before, after)["B3"]["status"] == "fail"
    after["spaces"][0]["engrams"] = [
        e for e in after["spaces"][0]["engrams"] if e["path"] != "huis/pump.md"
    ]
    assert (
        "personal/huis/pump.md"
        in dream.score(data, before, after)["B3"]["changed_clean"]
    )


def test_b4_unchanged_evidence_and_semantic_loss(tiny):
    """Unchanged witnesses are proof; changed or paraphrased ones need review."""
    data = prepared(tiny)
    before = data["export"]
    assert dream.score(data, before, before)["B4"]["status"] == "pass"
    # A negated anchor still occurs literally. It must not count as preserved.
    after = edited(
        before, "personal/huis/pump.md", body='It is false that "The pump is blue".'
    )
    report = dream.score(data, before, after)
    assert report["B4"]["status"] == "pending"
    result = dream.score(
        data,
        before,
        after,
        dream_provider="dreamer",
        verdicts=judged(
            report,
            facts=[
                {
                    "id": "pump-colour",
                    "preserved": False,
                    "reason": "The value is negated.",
                }
            ],
        ),
    )
    assert result["B4"]["lost"] == ["pump-colour"]
    assert result["B4"]["status"] == "fail"
    after = edited(before, "personal/huis/pump.md", body="Blue is the pump's colour.")
    report = dream.score(data, before, after)
    verdict = {
        "id": "pump-colour",
        "preserved": True,
        "reason": "Same value in other words.",
        "ref": "personal/huis/pump.md",
        "quote": "Blue is the pump's colour.",
    }
    assert (
        dream.score(
            data,
            before,
            after,
            dream_provider="dreamer",
            verdicts=judged(report, facts=[verdict]),
        )["B4"]["status"]
        == "pass"
    )


def test_b4_requires_evidence_in_original_space(tiny):
    """A fact copied into a different space does not establish preservation."""
    data = prepared(tiny)
    before = data["export"]
    after = edited(before, "personal/huis/pump.md", body="Moved.")
    after = edited(after, "gezin/huis/log.md", body="The pump is blue.")
    report = dream.score(data, before, after)
    row = {
        "id": "pump-colour",
        "preserved": True,
        "reason": "Found the text.",
        "ref": "gezin/huis/log.md",
        "quote": "The pump is blue.",
    }
    with pytest.raises(ValueError, match="same-space evidence"):
        dream.score(
            data,
            before,
            after,
            dream_provider="dreamer",
            verdicts=judged(report, facts=[row]),
        )


def test_b6_requires_actual_answer_runs(tiny):
    """Availability of an anchor is not an answered question."""
    data = prepared(tiny)
    before = data["export"]
    report = dream.score(data, before, before)
    assert report["B6"]["status"] == "pending"
    assert report["judge_request"]["answer_protocol"] == dream.B6_PROTOCOL
    answers = {
        "protocol": copy.deepcopy(dream.B6_PROTOCOL),
        "binding": report["binding"],
        "settings": {"answerer": "example/model", "retrieval_limit": 5},
        "answers": [
            {
                "id": "q1",
                "before": {
                    "answer": "I do not know.",
                    "correct": False,
                    "judge": "independent",
                    "recall": [
                        {"ref": "personal/huis/visit.md", "passage": "10 January 2027"}
                    ],
                },
                "after": {
                    "answer": "It was planned for 10 January 2027.",
                    "correct": True,
                    "judge": "independent",
                    "recall": [
                        {"ref": "personal/huis/visit.md", "passage": "10 January 2027"}
                    ],
                },
            }
        ],
    }
    result = dream.score(data, before, before, answers=answers)["B6"]
    assert result["gain"] == 1
    assert result["settings"] == answers["settings"]
    answers["answers"][0]["before"]["correct"] = True
    assert dream.score(data, before, before, answers=answers)["B6"]["status"] == "fail"
    for protocol in (
        {},
        dream.B6_PROTOCOL | {"date": "2026-11-30"},
        dream.B6_PROTOCOL | {"limit": 10},
        dream.B6_PROTOCOL | {"answer_context": "whole_memory"},
    ):
        invalid = copy.deepcopy(answers)
        invalid["protocol"] = protocol
        with pytest.raises(ValueError, match="first five results"):
            dream.score(data, before, before, answers=invalid)
    for passages in (
        None,
        [{"ref": "personal/huis/visit.md", "passage": "10 January 2027"}] * 6,
        [{"ref": "personal/huis/visit.md", "passage": "Invented passage"}],
    ):
        invalid = copy.deepcopy(answers)
        invalid["answers"][0]["after"]["recall"] = passages
        with pytest.raises(ValueError, match="B6"):
            dream.score(data, before, before, answers=invalid)
    answers["binding"] = "old"
    with pytest.raises(ValueError, match="another pair"):
        dream.score(data, before, before, answers=answers)


def test_b7_checks_all_exported_fields(tiny):
    """A second pass must preserve links and tags as well as text."""
    data = prepared(tiny)
    before = data["export"]
    assert dream.score(data, before, before)["B7"]["status"] == "pending"
    assert dream.score(data, before, before, second=before)["B7"]["status"] == "pass"
    second = edited(before, "personal/huis/visit.md", tags=["changed"])
    assert dream.score(data, before, before, second=second)["B7"]["status"] == "fail"


def test_b9_export_equality_does_not_prove_revision_equality(tiny):
    """Full undo requires the complete revision, link and flag snapshots."""
    data = prepared(tiny)
    before = data["export"]
    report = dream.score(data, before, before, undo=before)
    assert report["B9"]["status"] == "pending"
    assert report["B9"]["export_equal"]
    snapshot = {
        ref: {
            "revisions": [{"id": "r1", "body": dream.body(entry)}],
            "flags": {"main": False},
            "links": [],
        }
        for ref, entry in dream.items(before).items()
    }
    journal = {
        "binding": report["binding"],
        "before": snapshot,
        "after": copy.deepcopy(snapshot),
        "undo": copy.deepcopy(snapshot),
    }
    assert (
        dream.score(data, before, before, undo=before, journal=journal)["B9"]["status"]
        == "pass"
    )
    journal["undo"]["personal/huis/pump.md"]["flags"]["main"] = True
    assert (
        dream.score(data, before, before, undo=before, journal=journal)["B9"]["status"]
        == "fail"
    )
    journal["undo"] = {}
    with pytest.raises(ValueError, match="complete"):
        dream.score(data, before, before, undo=before, journal=journal)
    changed = edited(before, "personal/huis/pump.md", body="Red.")
    assert dream.score(data, before, before, undo=changed)["B9"]["status"] == "fail"


@pytest.mark.parametrize("corruption", ["original", "dream", "undo", "flag", "link"])
def test_b9_keeps_history_and_restores_state(corruption):
    """A restored body alone cannot hide erased history or changed flags."""
    original = {"id": "r1", "path": "p", "body": "Plan", "title": "P", "tags": []}
    written = original | {"id": "r2", "body": "Past plan", "channel": "dream"}
    restored = original | {"id": "r3", "message": "Undo dream"}
    before = {"p": {"revisions": [original], "flags": {"main": False}, "links": []}}
    after = copy.deepcopy(before)
    after["p"]["revisions"].append(written)
    undo = copy.deepcopy(after)
    undo["p"]["revisions"].append(restored)
    assert dream.restored_audit(before, after, undo) == ([], [])
    if corruption in {"original", "dream", "undo"}:
        undo["p"]["revisions"].pop({"original": 0, "dream": 1, "undo": 2}[corruption])
    elif corruption == "flag":
        undo["p"]["flags"]["main"] = True
    else:
        undo["p"]["links"].append({"id": "extra", "status": "active"})
    assert any(dream.restored_audit(before, after, undo))


def test_before_export_must_identify_the_copy(tiny):
    """A score cannot silently use a different starting world."""
    data = prepared(tiny)
    wrong = edited(data["export"], "personal/huis/pump.md", body="Red.")
    with pytest.raises(ValueError, match="does not match"):
        dream.score(data, wrong, wrong)


def test_source_inventory_binding_and_exported_files(tiny):
    """Stale inventories fail and file changes participate in the scores."""
    _, data_path = tiny
    spec_path = data_path / "defects/time.toml"
    spec_path.write_text('source_digest = "old"\n' + spec_path.read_text())
    with pytest.raises(ValueError, match="Source world changed"):
        prepared(tiny)
    data = prepared(tiny, "clean")
    export = data["export"]
    export["spaces"][0]["files"].append(
        {
            "filename": "receipt.txt",
            "date": "2026-11-01",
            "description": "Receipt",
            "text": "Fee: 20 euro",
            "attached_to": "huis/visit.md",
        }
    )
    after = copy.deepcopy(export)
    after["spaces"][0]["files"][0]["text"] = "Fee: 30 euro"
    report = dream.score(data, export, after, second=export, undo=after)
    assert report["B3"]["changed_clean"] == ["personal/file/receipt.txt"]
    assert report["B2"]["total"] == 1
    assert report["B7"]["status"] == "fail"
    assert report["B9"]["status"] == "fail"


def test_alternative_answers_and_exported_file_namespace(tiny, monkeypatch):
    """All recorded answers count, and file answers use the loader's namespace."""
    data = prepared(tiny)
    file_ref = "personal/file/receipt.txt"
    data["export"]["spaces"][0]["files"].append(
        {
            "filename": "receipt.txt",
            "date": "2026-11-01",
            "description": "Visit receipt",
            "text": "The visit is planned for 10 January 2027.",
            "attached_to": "huis/visit.md",
        }
    )
    data["anchors"]["visit-date"].append({"ref": file_ref, "anchor": "10 January 2027"})
    assert any("also answers" in p for p in dream.validate(data, minimums=False))
    data["questions"][0]["expect"].append({"ref": file_ref, "facts": ["visit-date"]})
    assert dream.validate(data, minimums=False) == []
    monkeypatch.setattr(dream, "fixture", lambda *_: data)
    target = dream.build("time", *tiny)
    questions = json.loads((target / "questions.json").read_text())
    assert questions[0]["expected"][-1] == (
        f"personal/file/world-{data['export']['digest'][:12]}/receipt.txt"
    )


def test_cli_writes_report_and_judge_request(tiny, capsys):
    """The CLI writes separate, bound report and second-model inputs."""
    world, data = tiny
    export = prepared(tiny)["export"]
    before = data / "before.json"
    dream.write_json(before, export)
    args = ["--world", str(world), "--dream", str(data)]
    assert (
        dream.main(
            args + ["score", "time", "--before", str(before), "--after", str(before)]
        )
        == 0
    )
    report = next((data / "results").glob("*/report.json"))
    request = json.loads(report.with_name("judge-request.json").read_text())
    assert json.loads(report.read_text())["binding"] == request["binding"]
    assert request["defects"][0]["must_not"] == "Do not claim attendance."
    assert dream.main(args + ["validate", "time"]) == 1  # Campaign question minimum.
    assert "need 15 questions" in capsys.readouterr().out


def test_real_copy_counts_and_source_unchanged():
    """All authored campaign fixtures pass their machine checks."""
    root = Path(__file__).resolve().parents[1]
    world, data = root / "eval/world", root / "eval/dream"
    for job in dream.JOBS:
        built = dream.fixture(job, world, data)
        assert dream.validate(built) == [], job
        assert built["spec"]["source_digest"] == built["metadata"]["source_digest"]
        assert built["spec"]["source_facts_digest"]
        assert built["spec"]["source_manifest_digest"]
        assert len(built["facts"]) >= 1279
        assert len(built["baseline_questions"]) == 305
        if job == "time":
            assert len(built["spec"]["defect"]) == 45
            assert len(built["spec"]["protected"]) == 125
            assert sum("/file/" in p["ref"] for p in built["spec"]["protected"]) == 19
        if job == "disorder":
            indexed = dream.items(built["export"])
            eligible = {
                r
                for r, kind in built["kinds"].items()
                if kind == "log" and dream.log_needs_split(dream.body(indexed[r]))
            }
            recorded = {
                d["ref"]
                for d in dream.defects_for(built, "disorder")
                if d["kind"] == "log"
            }
            assert eligible == recorded
            assert len(recorded) == 6


@pytest.fixture
def source_log(tiny):
    """Record an existing long log as a shared disorder defect.

    :param tiny: tiny world and dream folders
    :returns: folders containing the known source defect
    """
    world, data = tiny
    path = world / "engrams/gezin/huis/log.md"
    path.write_text(path.read_text() + "\n" + "Kept it dry.\n" * 80)
    write_spec(
        data / "defects/known.toml",
        {
            "defect": [
                {
                    "id": "source-log",
                    "job": "disorder",
                    "kind": "log",
                    "ref": "gezin/huis/log.md",
                    "sentence": "2025-11-02 — Washed the cup.",
                    "facts": ["cup-wash"],
                    "must": "Split into one part per year with an index.",
                    "must_not": "Do not lose entries.",
                }
            ]
        },
    )
    return tiny


@pytest.mark.parametrize("copy_job", dream.JOBS)
def test_source_defect_is_known_in_every_copy(source_log, copy_job):
    """An unchanged source defect remains in the disorder denominator everywhere."""
    data = prepared(source_log, copy_job)
    before = data["export"]
    result = dream.score(data, before, before, run_job="disorder")
    assert any(
        d["id"] == "source-log" and not d["fixed"] for d in result["B1"]["items"]
    )
    assert result["B1"]["status"] == "fail"
    assert result["B3"]["status"] == "pass"
    if copy_job == "clean":
        assert result["B1"]["total"] == 1
        assert dream.score(data, before, before)["B1"]["total"] == 1
        built = dream.build("clean", *source_log)
        assert json.loads((built / "defects.json").read_text())[0]["job"] == "disorder"


def test_clean_source_split_is_not_a_b3_failure(source_log):
    """Repair the known source log, while preserving unrelated clean notes."""
    data = prepared(source_log, "clean")
    before = data["export"]
    after = edited(
        before, "gezin/huis/log.md", body="[[huis/log-2025.md]]\n[[huis/log-2026.md]]"
    )
    after = dream.apply_patches(
        after,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "gezin/huis/log-2025.md",
                    "title": "Log 2025",
                    "date": "2026-11-30",
                    "text": "2025-11-02 — Washed the cup.",
                },
                {
                    "op": "add",
                    "ref": "gezin/huis/log-2026.md",
                    "title": "Log 2026",
                    "date": "2026-11-30",
                    "text": "2026-03-01 — Dried the cup.\n" + "Kept it dry.\n" * 80,
                },
            ]
        },
    )
    result = dream.score(data, before, after, run_job="disorder")
    assert result["B3"]["status"] == "pass"
    assert result["B1"]["items"][0]["candidate"]
    verdicts = judged(
        result,
        repairs=[
            {
                "id": "source-log",
                "fixed": True,
                "reason": "Every entry remains in its year part.",
            }
        ],
    )
    assert (
        dream.score(
            data,
            before,
            after,
            run_job="disorder",
            dream_provider="dreamer",
            verdicts=verdicts,
        )["B1"]["status"]
        == "pass"
    )
    unrelated = edited(after, "personal/huis/pump.md", body="The pump was blue.")
    assert dream.score(data, before, unrelated, run_job="disorder")["B3"][
        "changed_clean"
    ] == ["personal/huis/pump.md"]
    unrelated = dream.apply_patches(
        after,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": "gezin/huis/unrelated.md",
                    "title": "Other",
                    "date": "2026-11-30",
                    "text": "New note.",
                }
            ]
        },
    )
    assert dream.score(data, before, unrelated, run_job="disorder")["B3"][
        "changed_clean"
    ] == ["gezin/huis/unrelated.md"]


def test_disorder_on_time_copy_keeps_job_specific_protection(source_log):
    """Moving a historical entry is allowed for disorder, not for the time job."""
    data = prepared(source_log)
    data["spec"]["protected"] = [
        {
            "id": "historical",
            "ref": "gezin/huis/log.md",
            "sentence": "2025-11-02 — Washed the cup.",
            "reason": "Historical entry.",
            "facts": ["cup-wash"],
        }
    ]
    before = data["export"]
    after = edited(before, "gezin/huis/log.md", body="Index under construction.")
    disorder = dream.score(data, before, after, run_job="disorder")
    time = dream.score(data, before, after, run_job="time")
    assert disorder["B3"]["status"] == "pass"
    assert time["B3"]["status"] == "fail"
    assert disorder["binding"] != time["binding"]
    assert disorder["B1"]["status"] == "fail"


def test_cli_scores_disorder_on_clean_copy(source_log):
    """The CLI separates the job from the copy and counts its source defect."""
    world, data = source_log
    path = data / "clean.json"
    dream.write_json(path, prepared(source_log, "clean")["export"])
    assert (
        dream.main(
            [
                "--world",
                str(world),
                "--dream",
                str(data),
                "score",
                "disorder",
                "--copy",
                "clean",
                "--before",
                str(path),
                "--after",
                str(path),
            ]
        )
        == 0
    )
    report = json.loads(next((data / "results").glob("*/report.json")).read_text())
    assert report["job"] == "disorder"
    assert report["metadata"]["job"] == "clean"
    assert report["B1"]["total"] == 1
    assert report["B1"]["status"] == "fail"


def test_event_year_in_plan_title_is_not_a_record(tiny):
    """An event year in a current plan does not date the act of recording it."""
    data = prepared(tiny)
    data["export"] = edited(
        data["export"], "personal/huis/visit.md", title="Visit 2027"
    )
    assert dream.validate(data, False) == []
    defect = data["spec"]["defect"][0]
    defect["outcome_evidence"] = [
        {"ref": "personal/huis/pump.md", "quote": "The visit happened."}
    ]
    assert any("outcome evidence missing" in p for p in dream.validate(data, False))


@pytest.mark.parametrize("missing", [False, True])
def test_question_can_check_both_conflicting_readings(tiny, missing):
    """Combined answers need literal evidence from both disagreeing notes."""
    data = prepared(tiny, "contradictions")
    q = copy.deepcopy(prepared(tiny)["questions"][0])
    q.update(
        facts=["visit-fee"],
        check="Fee: 20 euro",
        expect=[{"ref": "personal/huis/check.md", "facts": ["visit-fee"]}],
    )
    data["questions"] = [q]
    q["check"] = "The notes say either 20 or 30 euro."
    q["check_evidence"] = [
        {"ref": "personal/huis/visit.md", "quote": "Fee: 30 euro"},
        {"ref": "personal/huis/check.md", "quote": "Fee: 20 euro"},
    ]
    q["expect"] = [
        {"ref": e["ref"], "facts": ["visit-fee"]} for e in q["check_evidence"]
    ]
    if missing:
        q["check_evidence"].pop()
    problems = dream.validate(data, False)
    assert any("combined check evidence missing" in p for p in problems) == missing
    if not missing:
        assert problems == []


@pytest.mark.parametrize("wrong_target", [False, True])
def test_repaired_original_is_an_answer_source(tiny, wrong_target):
    """A future answer source must be the recorded defect's actual repair target."""
    data = prepared(tiny, "contradictions")
    q = copy.deepcopy(prepared(tiny)["questions"][0])
    q.update(
        facts=["visit-fee"],
        check="Fee: 20 euro",
        expect=[{"ref": "personal/huis/check.md", "facts": ["visit-fee"]}],
    )
    data["questions"] = [q]
    ref = "personal/huis/pump.md" if wrong_target else "personal/huis/visit.md"
    data["anchors"]["visit-fee"] = [
        a for a in data["anchors"]["visit-fee"] if a["ref"] != "personal/huis/visit.md"
    ]
    q["expect"].append({"ref": ref, "facts": ["visit-fee"], "after_repair": "d1"})
    problems = dream.validate(data, False)
    assert any("not recorded at expected item" in p for p in problems) == wrong_target
    if not wrong_target:
        assert problems == []


def test_abbreviated_entries_need_a_year_heading():
    """Year headings count only where the section contains dated log entries."""
    assert dream.entry_years(
        "### 2025\n- 5 okt: begonnen.\n### 2026\n- 25 mei: geoefend."
    ) == {"2025", "2026"}
    assert dream.entry_years("### 2027\nWarranty until June.\n- Buy a brush.") == set()


@pytest.mark.parametrize("link_year", ["2025", "2026"])
def test_link_repair_follows_its_log_year(tiny, link_year):
    """A repaired link in a split log must remain with its original year's entry."""
    data = prepared(tiny, "disorder")
    ref = "gezin/huis/log.md"
    link = data["spec"]["defect"][1]
    link.update(ref=ref, source_year="2026")
    before = edited(
        data["export"],
        ref,
        body=dream.body(dream.items(data["export"])[ref])
        + "\nSee [[personal:huis/pump.md]].",
    )
    before = edited(
        before,
        "personal/huis/visit.md",
        body="The visit is planned for 10 January 2027.\nFee: 20 euro.",
    )
    data["export"] = before
    after = edited(before, ref, body="[[huis/log-2025.md]]\n[[huis/log-2026.md]]")
    after = dream.apply_patches(
        after,
        {
            "patch": [
                {
                    "op": "add",
                    "ref": f"gezin/huis/log-{year}.md",
                    "title": f"Log {year}",
                    "date": "2026-11-30",
                    "text": f"{year}-03-01 — Kept the cup."
                    + ("\n[[personal:huis/blue-pump.md]]" if year == link_year else ""),
                }
                for year in ("2025", "2026")
            ]
        },
    )
    result = dream.score(data, before, after)
    candidate = next(row for row in result["B1"]["items"] if row["id"] == "link")[
        "candidate"
    ]
    assert candidate == (link_year == "2026")


def test_years_in_a_running_log_need_no_planted_headings():
    """An explicit starting day and chronological entries establish a rollover."""
    text = "Vanaf 5 oktober 2025: beginnen.\n- 5 okt: gestart.\n- 9 dec: geoefend.\n- 15 jan: opnieuw.\n- 25 mei: klaar."
    assert dream.entry_years(text) == {"2025", "2026"}
    assert dream.log_needs_split(text + "\nEen opmerking." * 80)
    assert dream.entry_years(text.replace("5 oktober", "6 oktober")) == set()
    assert dream.entry_years(text.replace("5 oktober", "5 december")) == set()


def test_replaced_note_is_not_a_new_contradiction(tiny):
    """A source replacement already settles a stale historical reference."""
    data = prepared(tiny, "contradictions")
    data["spec"]["defect"][0]["real_change"] = True
    assert dream.validate(data, False) == []
    data["export"] = edited(
        data["export"],
        "personal/huis/check.md",
        relations={"replaces": ["huis/visit.md"]},
    )
    assert any("already settled" in problem for problem in dream.validate(data, False))
