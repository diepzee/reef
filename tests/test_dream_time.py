"""The time job's selection gate, measured without a model or answer leakage."""

from datetime import date
from pathlib import Path

import dream_world
import pytest

from reef.dream_time import select_clauses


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
    assert len(report["protected_touched"]) == 44, report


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
        "- [x] Jan came on 12 January 2026.",
        "Jan came on 12 January 2026 and next comes on 12 January 2028.",
    ],
)
def test_every_past_date_is_a_candidate(body):
    """Selection does not decide whether a dated statement needs rewriting."""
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
    assert result["found"] == 43
    assert result["target"] == 43 and result["target_met"]
    assert result["total"] == 45 and result["protected_total"] == 125
    assert result["missed"] == ["time-070", "time-142"]
    assert result["protected_candidates"]
    for space in result["cost"]["spaces"].values():
        assert 0 < space["first_dream_requests"] <= space["candidate_notes"]
        assert (
            0 < space["first_dream_estimated_usd"] < space["first_dream_reserved_usd"]
        )


def test_link_calendar_references_are_candidates():
    """A date in a link is context for model assessment, not proof of staleness."""
    assert select_clauses(
        "building-plan",
        "Building plan",
        "Before departure, see [[building/plan-2027.md]].",
        date(2027, 3, 15),
    )
