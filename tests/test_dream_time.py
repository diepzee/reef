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
        "total": 47,
        "recall": len(found) / 47,
        "protected_touched": protected,
        "protected_total": 123,
        "missed": missed,
        "selected": sum(map(len, selected.values())),
        "clean_notes_touched": extra_notes,
        "inventory_precision": len(found) / (len(found) + len(protected)),
    }


def test_time_inventory():
    """Find at least 80% of 47 defects, without touching any protected clause."""
    report = selection_report()
    print(report)
    assert report["recall"] >= 0.8, report
    assert report["protected_touched"] == [], report
    assert report["clean_notes_touched"] == [], report


@pytest.mark.parametrize(
    "body",
    [
        "My passport is valid until 4 March 2027.",
        "Garantie tot 2 december 2026.",
        "Jan comes on 12 January 2028.",
        "Jan was planned on 12 January 2026.",
        "As of 2 January 2026: Jan comes on 12 January 2026.",
    ],
)
def test_current_note_is_not_enough(body):
    """A date alone, a future date, or a historical statement is not a defect."""
    assert select_clauses("current.md", "Current", body, date(2027, 3, 15)) == []


def test_event_date_in_plan_filename_is_not_a_record():
    """An event date in a plan's name is not its author's vantage point."""
    assert select_clauses(
        "roof-plan-2027-01-12.md",
        "Roof plan",
        "Jan comes on 12 January 2027.",
        date(2027, 3, 15),
    )
