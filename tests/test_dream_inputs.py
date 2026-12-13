"""Independent examples for record selection and bounded outcome retrieval."""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from reef.dream_time import EVIDENCE_BUDGET, outcome_evidence, select_clauses

TODAY = date(2027, 3, 15)


@pytest.mark.parametrize("title", ["Meeting minutes", "Dagboek", "Journal", "Review"])
def test_record_genres_preserve_their_original_plans(title):
    """A historical record's future tense is not a current instruction."""
    assert not select_clauses("plain", title, "Nora will visit on 4 May 2026.", TODAY)


def test_snapshot_speaks_from_its_recorded_date():
    """An undated path does not make an explicitly dated snapshot current."""
    assert not select_clauses(
        "plain", "Status", "As of 2 January 2026: Nora comes on 4 May 2026.", TODAY
    )


@pytest.mark.parametrize(
    "title", ["Review preparation", "Meeting agenda", "Overleg onderwerpen"]
)
def test_preparation_is_still_a_plan(title):
    """Preparing a meeting does not turn its plan into minutes."""
    assert select_clauses("plain", title, "Nora will visit on 4 May 2026.", TODAY)


def test_record_sections_do_not_hide_current_tasks():
    """An explicit log section is history; the rest of a current card is eligible."""
    body = (
        "## Log\n\nNora comes on 4 May 2026.\n\n## Tasks\n\nBo comes on 8 June 2026.\n"
    )
    clauses = select_clauses("card", "Current card", body, TODAY)
    assert len(clauses) == 1 and "Bo" in clauses[0].text


def test_update_timestamps_and_since_are_not_deadlines():
    """A revision date or the start of a standing fact is not a pending event."""
    body = (
        "**Update 2026-07-14:** the fee is now 80 euro.\n\nMember since 12 May 2026.\n"
    )
    assert not select_clauses("card", "Account", body, TODAY)
    changed_plan = body + "\n**Update 2026-07-14:** Delivery moved to 1 August 2026.\n"
    assert len(select_clauses("card", "Account", changed_plan, TODAY)) == 1


def test_link_dates_need_timing_intent_and_do_not_classify_the_whole_engram():
    """An archive link supplies neither a deadline nor the referring card's genre."""
    body = "Reference: [[decision-2026.md]].\n\nNora comes on 4 May 2026.\n"
    clauses = select_clauses("card", "Current", body, TODAY)
    assert len(clauses) == 1 and "Nora" in clauses[0].text


def engram(identifier, path, title, body, *, space="a", written="2026-12-01"):
    """Build a small reader result with an explicit space and writing date.

    :returns: an engram-shaped value without database access
    """
    return SimpleNamespace(
        id=identifier,
        path=path,
        title=title,
        body=body,
        space_id=space,
        created_at=datetime.fromisoformat(written),
    )


def test_links_retrieve_dated_evidence_without_a_completion_verb():
    """A backlink can tie an unfamiliar result to the plan across vocabulary."""
    target = engram("p", "plans/machine", "Cooling unit", "Delivery: 7 May 2026.")
    records = [
        engram(
            str(i),
            f"archive/2026-06-0{i}",
            "Inspection",
            f"[[plans/machine]]: reading {i}, pressure stable.\n",
        )
        for i in range(1, 5)
    ]
    foreign = engram("f", "foreign", "Cooling unit", "Secret reading.", space="b")
    stored = engram("s", "file/scan", "Cooling unit", "Scanned reading.")
    (clause,) = select_clauses(target.path, target.title, target.body, TODAY)
    found = outcome_evidence(clause, [target, *records, foreign, stored], target)
    assert {r["note"] for r in found} == {"1", "2", "3", "4"}
    assert sum(len(r["text"]) for r in found) <= EVIDENCE_BUDGET


def test_evidence_keeps_negations_and_is_bounded():
    """Retrieval supplies unedited uncertainty, leaving outcome decisions to the model."""
    target = engram("p", "plans/machine", "Cooling unit", "Delivery: 7 May 2026.")
    records = [
        engram(
            str(i),
            f"record/{i}",
            "Cooling unit",
            "The cooling unit was not delivered. " * 100,
        )
        for i in range(10)
    ]
    (clause,) = select_clauses(target.path, target.title, target.body, TODAY)
    found = outcome_evidence(clause, [target, *records], target)
    assert found and sum(len(r["text"]) for r in found) <= EVIDENCE_BUDGET
    assert all(
        r["text"].startswith("The cooling unit was not delivered.") for r in found
    )


def test_evidence_keeps_a_separate_dateline_with_the_event():
    """A document's dated header supplies context for the linked event below it."""
    target = engram("p", "plans/machine", "Cooling unit", "Delivery: 7 May 2026.")
    record = engram(
        "r",
        "archive/2026-06",
        "Service record",
        "Issued on 8 June 2026.\n\n## Result\n\n[[plans/machine]]: pressure stable.\n",
    )
    (clause,) = select_clauses(target.path, target.title, target.body, TODAY)
    found = outcome_evidence(clause, [target, record], target)
    assert any(
        "Issued on 8 June 2026." in r["text"] and "pressure stable" in r["text"]
        for r in found
    )
