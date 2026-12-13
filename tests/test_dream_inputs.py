"""Regressions for structural selection and bounded outcome retrieval."""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from reef.dream_time import (
    EVIDENCE_BUDGET,
    REQUEST_EVIDENCE_BUDGET,
    build_request,
    outcome_evidence,
    select_clauses,
)

TODAY = date(2027, 3, 15)


@pytest.mark.parametrize(
    "title",
    [
        "Meeting with notary",
        "Reservation restaurant Saturday",
        "Overleg",
        "Boeking",
        "Unclassified",
    ],
)
@pytest.mark.parametrize(
    "body", ["Nora will visit on 4 May 2026.", "Nora komt op 4 mei 2026."]
)
def test_titles_do_not_decide_eligibility(title, body):
    """The same dated sentence stays eligible under any title in either language."""
    assert select_clauses("plain", title, body, TODAY)


@pytest.mark.parametrize(
    "body",
    [
        "As of 2 January 2026: Nora comes on 4 May 2026.",
        "Stand van zaken op 2 januari 2026: Nora komt op 4 mei 2026.",
    ],
)
def test_dated_introductions_remain_for_model_assessment(body):
    """A heading-like phrase alone cannot settle a sentence's current intent."""
    assert select_clauses("plain", "Status", body, TODAY)


@pytest.mark.parametrize(
    "body", ["Nora comes on 4 May 2026.", "Nora komt op 4 mei 2026."]
)
@pytest.mark.parametrize("marker", ["- [x]", "* [X]", "+ [x]", "1. [x]", "1) [X]"])
def test_checked_task_is_complete_in_both_languages(body, marker):
    """A checked Markdown task marks completion independently of its wording."""
    assert not select_clauses("plain", "Tasks", f"{marker} {body}", TODAY)
    assert select_clauses("plain", "Tasks", f"- [ ] {body}", TODAY)


def test_checkbox_text_requires_task_syntax():
    """An inline bracket or word prefix is not a checked Markdown task."""
    for body in ("[x] Nora comes on 4 May 2026.", "- [x]ylophone comes on 4 May 2026."):
        assert select_clauses("plain", "Tasks", body, TODAY)


def test_long_link_cannot_create_a_record_classification():
    """An arbitrary prefix boundary inside a link must not hide a later plan."""
    body = (
        "A decision: [["
        + "a" * 270
        + "-2026-01-01-archive-continued.md]].\n\nNora comes on 4 May 2026."
    )
    assert body.index("2026-01-01") < 300 < body.index("]]")
    clauses = select_clauses("plain", "Current", body, TODAY)
    assert any("Nora" in c.text for c in clauses)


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


def test_request_caps_unique_evidence_and_never_repeats_target():
    """Many clauses share a finite request budget, with the target supplied once."""
    target = engram(
        "p",
        "plans/machine",
        "Cooling unit",
        "Delivery: 7 May 2026.\n\nDelivery: 8 May 2026.\n\nDelivery: 9 May 2026.\n\nDelivery: 10 May 2026.",
    )
    clauses = select_clauses(target.path, target.title, target.body, TODAY)
    records = [
        [
            {
                "note": str(i),
                "path": f"record/{i}",
                "text": str(i) * EVIDENCE_BUDGET,
                "own": False,
            }
        ]
        for i in range(len(clauses))
    ]
    records[0].append(
        {"note": target.id, "path": target.path, "text": target.body, "own": True}
    )
    request, supplied = build_request(target, clauses, records, TODAY)
    assert sum(len(e["text"]) for e in request["evidence"]) == REQUEST_EVIDENCE_BUDGET
    assert all(e["path"] != target.path for e in request["evidence"])
    assert [len(e) for e in supplied] == [1, 1, 1, 0]
    assert outcome_evidence(clauses[0], [target], target) == []


def test_evidence_keeps_its_section_heading():
    """A paragraph retains its structural heading within the excerpt budget."""
    target = engram("p", "plans/machine", "Cooling unit", "Delivery: 7 May 2026.")
    record = engram(
        "r",
        "archive/2026-06",
        "Service record",
        "## 8 June 2026\n\n[[plans/machine]]: pressure stable.\n",
    )
    (clause,) = select_clauses(target.path, target.title, target.body, TODAY)
    found = outcome_evidence(clause, [target, record], target)
    assert found[0]["text"] == "8 June 2026\n[[plans/machine]]: pressure stable.\n"
