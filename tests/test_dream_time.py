"""The time job's selection gate, measured without a model or answer leakage."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import dream_world
import pytest

from reef.dream_time import (
    MARKERS,
    build_request,
    language,
    outcome_evidence,
    select_clauses,
)


def selection_report():
    """Measure exact span overlap against the frozen time inventory.

    :returns: recall, protected hits and selected spans for inspection
    """
    data = dream_world.fixture("time", Path("eval/world"), Path("eval/dream"))
    selected = {}
    for space in data["export"]["spaces"]:
        replaced = {
            r for n in space["engrams"] for r in n["relations"].get("replaces", [])
        }
        for note in space["engrams"]:
            selected[f"{space['alias']}/{note['path']}"] = select_clauses(
                note["path"],
                note["title"],
                note["body"],
                date(2027, 3, 15),
                written=date.fromisoformat(note["date"]),
                replaced=note["path"] in replaced,
            )
    index = dream_world.items(data["export"])
    defective_refs = {i["ref"] for i in data["spec"]["defect"]}
    extra_notes = [
        ref
        for ref, clauses in selected.items()
        if clauses and ref not in defective_refs
    ]

    def touched(item):
        """Check actual selected character ranges against one ledger clause."""
        text = dream_world.body(index[item["ref"]])
        start = text.index(item["sentence"])
        end = start + len(item["sentence"])
        return any(
            c.start < end and start < c.end for c in selected.get(item["ref"], [])
        )

    found = [i["id"] for i in data["spec"]["defect"] if touched(i)]
    missed = [i["id"] for i in data["spec"]["defect"] if not touched(i)]
    protected = [i["id"] for i in data["spec"]["protected"] if touched(i)]
    return {
        "found": len(found),
        "total": len(data["spec"]["defect"]),
        "recall": len(found) / len(data["spec"]["defect"]),
        "protected_touched": protected,
        "protected_total": len(data["spec"]["protected"]),
        "missed": missed,
        "selected": sum(map(len, selected.values())),
        "clean_notes_touched": extra_notes,
        "inventory_precision": len(found) / (len(found) + len(protected)),
    }


def test_time_inventory():
    """Report broad candidate recall separately from model rewrite precision."""
    report = selection_report()
    print({k: v for k, v in report.items() if k != "clean_notes_touched"})
    print({"clean_candidate_notes": len(report["clean_notes_touched"])})
    assert report["found"] == 43, report
    assert len(report["protected_touched"]) == 36, report
    assert len(report["clean_notes_touched"]) == 67, report
    assert report["selected"] == 210, report


def test_ruling_five_protects_replaced_history():
    """Replaced plans are protected; dated-path defects still count as misses."""
    data = dream_world.fixture("time", Path("eval/world"), Path("eval/dream"))
    defects = {item["id"] for item in data["spec"]["defect"]}
    protected = {item["id"] for item in data["spec"]["protected"]}
    assert {"time-003", "time-024"} <= protected
    assert {"time-003", "time-024"}.isdisjoint(defects)
    assert {"time-070", "time-142"} <= defects
    assert len(defects) == 45 and len(protected) == 125
    assert len(defects | protected) == data["spec"]["inventory_count"] == 170
    measured = selection_report()
    assert measured["total"] == 45
    assert measured["protected_total"] == 125
    assert measured["found"] == 43
    assert measured["missed"] == ["time-070", "time-142"]
    assert {"time-003", "time-024"}.isdisjoint(measured["protected_touched"])


@pytest.mark.parametrize(
    "body",
    [
        "My passport is valid until 4 March 2027.",
        "Garantie tot 2 december 2026.",
        "Jan was planned on 12 January 2026.",
        "As of 2 January 2026: Jan comes on 12 January 2026.",
    ],
)
def test_current_note_is_not_enough(body):
    """Candidates include validity dates and history; the model decides."""
    assert select_clauses("current.md", "Current", body, date(2027, 3, 15))


def test_dated_plan_filename_is_protected():
    """Every dated path is protected, including a possible current plan."""
    assert not select_clauses(
        "roof-plan-2027-01-12.md",
        "Roof plan",
        "Jan comes on 12 January 2027.",
        date(2027, 3, 15),
    )


@pytest.mark.parametrize(
    "path",
    [
        "kamer-tuur-2026",
        "skireis-2027",
        "running-goals-2027",
        "begroting-2027",
        "schoolkalender-2026-27",
    ],
)
def test_event_year_is_not_a_record_date(path):
    """An event year in a name must not suppress a past-dated clause."""
    assert select_clauses(path, "Plan", "Van 4 mei tot 5 juli 2026.", date(2027, 3, 15))


@pytest.mark.parametrize(
    "body",
    [
        "My passport is valid until 4 March 2027.",
        "Jan was planned on 12 January 2026.",
        "As of 2 January 2026: Jan comes on 12 January 2026.",
        "Jan came on 12 January 2026 and next comes on 12 January 2028.",
    ],
)
def test_every_past_date_is_a_candidate(body):
    """Titles do not settle whether a past-dated sentence needs a label."""
    assert select_clauses("minutes", "Minutes", body, date(2027, 3, 15))


@pytest.mark.parametrize(
    "path",
    [
        "record-2026-06-24",
        "record-24-06-2026",
        "record-juni-2026",
        "record-2026-06",
        "record-2026_06",
        "file/plan-2026",
    ],
)
def test_hard_path_exclusions(path):
    """Day/month paths and stored files are excluded before any model decision."""
    assert not select_clauses(
        path, "Plan", "Bo comes on 10 January 2026.", date(2027, 3, 15)
    )


def test_replaced_note_is_excluded():
    """A replaced note remains untouched even when it contains a past date."""
    assert not select_clauses(
        "plan-2026",
        "Plan",
        "Bo comes on 10 January 2026.",
        date(2027, 3, 15),
        replaced=True,
    )


def test_pure_future_date_is_not_a_candidate():
    """The year inside an explicit future date must not qualify on its own."""
    assert not select_clauses(
        "current", "Current", "Bo comes on 10 April 2027.", date(2027, 3, 15)
    )


def test_offline_cost_report():
    """Report both a default first dream and an all-candidates sweep without a key."""
    from dream_time_selection import report

    result = report()
    print(json.dumps(result, indent=2))
    assert result["found"] == 43
    assert result["total"] == 45 and result["protected_total"] == 125
    assert result["missed"] == ["time-070", "time-142"]
    assert result["protected_candidates"]
    assert "personal/koor/lenteconcert-2026.md" not in result["clean_notes_touched"]
    assert result["outcomes"]["found"] == 5
    assert result["outcomes"]["total"] == 9
    assert sum(s["candidate_notes"] for s in result["cost"]["spaces"].values()) == 97
    assert (
        sum(
            s["full_sweep_input_tokens"] + s["full_sweep_output_tokens"]
            for s in result["cost"]["spaces"].values()
        )
        == 224017
    )
    for space in result["cost"]["spaces"].values():
        assert 0 < space["first_dream_requests"] <= space["candidate_notes"]
        assert 0 < space["first_dream_estimated_usd"] <= 0.5
        # Both cost and request caps still accommodate this fixture's candidates.
        assert space["full_sweep_estimated_usd"] < 0.5
        assert space["candidate_notes"] <= 60


def test_link_calendar_references_are_candidates():
    """A date in a link is context for model assessment, not proof of staleness."""
    assert select_clauses(
        "building-plan",
        "Building plan",
        "Before departure, see [[building/plan-2027.md]].",
        date(2027, 3, 15),
    )


CONCERT = """# Lenteconcert 2026

Zaterdag 13 juni 2026, in de tuin. Begin 19:30, zangers verzamelen om 19:00.

- Programma: [[koor/repertoire-lente-2026.md]]

## Achteraf

- Telling 14 juni: 142 kaarten verkocht.
**Update 2026-06-16:** eindtelling 171 kaarten verkocht.

## Na de zomer

Extra oefenen in september 2026.
"""


def test_recap_makes_the_event_history():
    """A recap section, and everything before it, is a record, not a plan."""
    clauses = select_clauses(
        "koor/lenteconcert-2026.md",
        "Lenteconcert 2026",
        CONCERT,
        date(2027, 3, 15),
        written=date(2026, 6, 14),
    )
    assert [c.text for c in clauses] == ["Extra oefenen in september 2026.\n"]


@pytest.mark.parametrize(
    ("body", "selected"),
    [
        ("Lunch in Leuven on 19 June 2026. She sounded happy.", False),
        ("Bo comes on 10 June 2026.", True),
    ],
)
def test_written_after_needs_plan_wording(body, selected):
    """Dated on or before its writing, a clause is a record unless it reads as a plan."""
    clauses = select_clauses(
        "people/bo", "Bo", body, date(2027, 3, 15), written=date(2026, 6, 19)
    )
    assert bool(clauses) == selected
    assert all(c.written_after for c in clauses)


@pytest.mark.parametrize("label", [m["planned"] for m in MARKERS.values()])
def test_labelled_clause_is_not_selected_again(label):
    """A clause the dream already labelled is never sent or labelled twice."""
    body = f"Bo comes on 10 January 2026{label}."
    assert not select_clauses("visitor", "Visitor", body, date(2027, 3, 15))


@pytest.mark.parametrize(
    ("body", "before"),
    [
        ("Bo comes on 10 January 2026. Bring cake.\n", "Bo comes on 10 January 2026"),
        ("- levering: 12 december 2026\n", "- levering: 12 december 2026"),
        (
            "Zie [[plan-2026.md]] voor de rest. Daarna niets.",
            "Zie [[plan-2026.md]] voor de rest",
        ),
    ],
)
def test_label_goes_at_the_end_of_the_dated_sentence(body, before):
    """The label lands before the punctuation that ends the latest dated sentence."""
    (clause,) = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert body[: clause.insert_at] == before


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Garantie tot 14 maart 2027. Is er iets voor die datum, dan eerst daar.",
            "nl",
        ),
        ("Mijn identiteitskaart vervalt op 18 juni 2026.", "nl"),
        ("- Coffee machine: warranty until 2 December 2026. Soon!", "en"),
        ("- Start: 15 June 2026", "en"),
    ],
)
def test_language_is_read_from_common_words(text, expected):
    """Dutch with an April-to-December month is still Dutch."""
    assert language(text, text) == expected


def test_request_sends_each_clause_once():
    """Clauses are marked in place; their text and evidence appear once."""
    note = SimpleNamespace(
        id="t",
        path="plan",
        title="Plan",
        body="Bo comes on 10 January 2026.\n\nAl comes on 11 January 2026.\n",
        created_at=datetime(2025, 12, 1, tzinfo=UTC),
    )
    clauses = select_clauses(
        note.path, note.title, note.body, date(2027, 3, 15), written=date(2025, 12, 1)
    )
    record = {"note": "r", "path": "log", "own": False, "text": "Bo delivered."}
    request, evidence = build_request(
        note, clauses, [[record], [record]], date(2027, 3, 15)
    )
    text = str(request)
    assert text.count("Bo comes") == 1 and text.count("Bo delivered") == 1
    assert "⟦0⟧Bo comes on 10 January 2026.⟦/0⟧" in request["note"]
    assert [c["evidence"] for c in request["clauses"]] == [["e1"], ["e1"]]
    assert evidence[0][0]["id"] == "e1"


def test_distinctive_event_words_rank_above_a_generic_match():
    """A stray generic word does not outrank a matching event."""
    target = SimpleNamespace(
        id="a",
        path="race",
        title="Race",
        body="Goal race: the half marathon in Heverlee, 18 October 2026.\n",
        created_at=datetime(2026, 7, 1, tzinfo=UTC),
    )
    other = SimpleNamespace(
        id="b",
        path="roadmap",
        title="Roadmap",
        body="Signed off by Bram on 26 November 2026, after the race season.\n",
        created_at=datetime(2026, 11, 26, tzinfo=UTC),
    )
    finish = SimpleNamespace(
        id="c",
        path="result",
        title="Result",
        body="Half marathon Heverlee finished on 18 October 2026 in 2:04:37.\n",
        created_at=datetime(2026, 10, 18, tzinfo=UTC),
    )
    (clause,) = select_clauses(
        target.path, "Race", target.body, date(2027, 3, 15), written=date(2026, 7, 1)
    )
    found = outcome_evidence(clause, [target, other, finish], target)
    assert [e["path"] for e in found] == ["result", "roadmap"]


@pytest.mark.parametrize(
    "body",
    [
        "```\nDeploy on 10 January 2026.\n```\n",
        "~~~\nDeploy on 10 January 2026.\n~~~\n",
        "| When | What |\n|---|---|\n| 10 January 2026 | Deploy |\n| 10 January 2028 | Next |\n",
        "<div>\nDeploy on 10 January 2026.\n</div>\n",
        "<!-- Deploy on\n10 January 2026. -->\n",
        "Item | Datum\n--- | ---\nKeuken | 3 maart 2025\nBad | 10 juni 2027\n",
        "Item | Datum\n- | -\nKeuken | 3 maart 2025\nBad | 10 juni 2027\n",
        "    Deploy on 10 January 2026.\n",
        "+++\ntitle = 'Deploy on 10 January 2026'\n+++\n",
    ],
)
def test_code_tables_and_html_are_never_selected(body):
    """A label would break a fence or land on the wrong table row."""
    assert not select_clauses("plan", "Plan", body, date(2027, 3, 15))


def test_every_list_marker_starts_its_own_item():
    """Star, plus and indented items are separate clauses, labelled on their own line."""
    body = (
        "* Bo comes on 10 January 2026\n"
        "+ Al comes on 11 January 2026\n"
        "  - Cy comes on 12 January 2026\n"
    )
    clauses = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert [body[c.start : c.insert_at] for c in clauses] == [
        "* Bo comes on 10 January 2026",
        "+ Al comes on 11 January 2026",
        "  - Cy comes on 12 January 2026",
    ]


@pytest.mark.parametrize(
    ("body", "before"),
    [
        (
            "Bo comes on 10 January 2026, i.e. after the holidays. Bring cake.",
            "Bo comes on 10 January 2026, i.e. after the holidays",
        ),
        (
            "Bo komt op 10 januari 2026, bv. na de vakantie. Taart mee.",
            "Bo komt op 10 januari 2026, bv. na de vakantie",
        ),
        (
            "Bo comes on 10 January 2026 at ca. 10 o'clock. Bring cake.",
            "Bo comes on 10 January 2026 at ca. 10 o'clock",
        ),
        (
            "Bo comes on 10 January 2026. then cake.\nMore.",
            "Bo comes on 10 January 2026. then cake",
        ),
        (
            "Bo comes (on 10 January 2026. Maybe). Bring cake.",
            "Bo comes (on 10 January 2026. Maybe)",
        ),
        (
            "Bo comes (on 10 January 2026, maybe\nlater).",
            "Bo comes (on 10 January 2026, maybe\nlater)",
        ),
        (
            "Bo meets J. Peeters on 10 January 2026. Then home.",
            "Bo meets J. Peeters on 10 January 2026",
        ),
        (
            "Bo comes on 10 January 2026 with J. Peeters. Then home.",
            "Bo comes on 10 January 2026 with J. Peeters",
        ),
        (
            "Bo comes on 10 January 2026, see `make deploy. now` today. Done.",
            "Bo comes on 10 January 2026, see `make deploy. now` today",
        ),
        (
            "Bo comes on 10 January 2026 and\nstays a week. Done.",
            "Bo comes on 10 January 2026 and\nstays a week",
        ),
        (
            "For the next one on 15 December 2026, see\n[[career/next.md]].\n",
            "For the next one on 15 December 2026, see\n[[career/next.md]]",
        ),
    ],
)
def test_label_respects_abbreviations_parentheses_and_lines(body, before):
    """Abbreviations and lowercase words do not end a sentence; no label in brackets."""
    (clause,) = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert body[: clause.insert_at] == before


def test_results_heading_is_not_a_recap():
    """An overview with a Timeline and an Outcomes section still gets its stale timeline."""
    body = (
        "# Project\n\n## Timeline\n\n- Launch: 1 October 2026\n\n"
        "## Outcomes\n\n- Fewer alarms.\n"
    )
    clauses = select_clauses("project", "Project", body, date(2027, 3, 15))
    assert [c.text for c in clauses] == ["- Launch: 1 October 2026\n"]


@pytest.mark.parametrize(
    ("text", "note", "expected"),
    [
        ("- 10 januari 2026", "De bakker komt. Het is goed.", "nl"),
        ("- 10 January 2026", "De bakker komt. Het is goed.", "nl"),
        ("- 10 januari 2026", "The baker comes. It is fine.", "en"),
        ("De Vries of Jansen", "De Vries of Jansen", "nl"),
    ],
)
def test_language_falls_back_to_the_note(text, note, expected):
    """A clause without common words takes the note's language; "of" is Dutch too."""
    assert language(text, note) == expected


def test_label_stays_in_its_own_list_item():
    """Soft-wrapped lines belong to the item; nested children and the next item do not."""
    body = (
        "- Bo comes on 10 January 2026 and\n"
        "  stays a week\n"
        "  - Al brings cake on 3 March 2028.\n"
        "- Cy comes later.\n"
    )
    (clause,) = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert body[clause.start : clause.insert_at] == (
        "- Bo comes on 10 January 2026 and\n  stays a week"
    )


def test_numbered_line_inside_a_paragraph_is_not_an_item():
    """A wrapped line that starts with a number stays part of its paragraph."""
    body = "Bo comes on 10 January 2026 and stays until\n12. Then home.\n"
    (clause,) = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert clause.text == body
    listed = (
        "Plan:\n\n1. Bo comes on 10 January 2026.\n2. Al comes on 11 January 2026.\n"
    )
    assert len(select_clauses("plan", "Plan", listed, date(2027, 3, 15))) == 2


@pytest.mark.parametrize(
    "body",
    [
        "Bo comes (on 10 January 2026, maybe\nlater",
        "Bo comes on 10 January 2026 (maybe",
    ],
)
def test_unclosed_bracket_leaves_the_clause_out(body):
    """With no safe place for a label, the clause is not selected."""
    assert not select_clauses("plan", "Plan", body, date(2027, 3, 15))


def test_numbered_list_after_a_paragraph_line_is_split():
    """A "1." list right after a paragraph line is a list; each item gets its own label."""
    body = "Plan:\n1. Bo comes on 10 January 2026\n2. Al comes on 11 January 2026\n"
    clauses = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert [body[c.start : c.insert_at] for c in clauses] == [
        "1. Bo comes on 10 January 2026",
        "2. Al comes on 11 January 2026",
    ]


def test_unicode_line_separators_do_not_shift_blocks():
    """U+2028 and a form feed stay inside their paragraph, as the parser reads it."""
    body = (
        "Intro\u2028still intro\x0cmore intro.\n\n"
        "Bo comes on 10 January 2026. Bring cake.\n"
    )
    (clause,) = select_clauses("plan", "Plan", body, date(2027, 3, 15))
    assert clause.text == "Bo comes on 10 January 2026. Bring cake.\n"
    assert body[: clause.insert_at].endswith("Bo comes on 10 January 2026")


def test_divider_is_not_front_matter():
    """A note opening with a --- divider keeps its prose; real front matter is skipped."""
    divider = "---\nBo comes on 10 January 2026.\n\n---\n"
    assert select_clauses("plan", "Plan", divider, date(2027, 3, 15))
    front = "---\ntitle: Plan\ntags:\n  - a\nwhen: 10 January 2026\n---\nNothing.\n"
    assert not select_clauses("plan", "Plan", front, date(2027, 3, 15))
