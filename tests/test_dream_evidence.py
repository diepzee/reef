"""Evidence relevance, citeable own outcomes and serialized request budgets."""

import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from conftest import caller_for, save_as

from reef.dream_time import (
    EVIDENCE_BUDGET,
    REQUEST_EVIDENCE_BUDGET,
    build_request,
    outcome_evidence,
    select_clauses,
)
from reef.dream_time_output import validate_output
from reef.dreams import DreamReader

TODAY = date(2027, 3, 15)


def engram(identifier, body, *, path=None, title="Record", written="2027-02-01"):
    """Make an already-scoped reader result without a database connection.

    :param identifier: local identifier, also used as the default path
    :param body: Markdown content
    :param path: optional path override
    :param title: engram title
    :param written: original writing date
    :returns: a small engram-shaped value
    """
    return SimpleNamespace(
        id=identifier,
        path=path or f"{identifier}.md",
        title=title,
        body=body,
        created_at=datetime.fromisoformat(written),
    )


def request_for(target, records):
    """Use the production selector, retrieval and request builder together.

    :param target: engram being assessed
    :param records: same-space reader results
    :returns: clauses, request and validator evidence
    """
    clauses = select_clauses(target.path, target.title, target.body, TODAY)
    request, allowed = build_request(
        target, clauses, [outcome_evidence(c, records, target) for c in clauses], TODAY
    )
    return clauses, request, allowed


@pytest.mark.parametrize(
    "plan,edit,outcome,label",
    [
        (
            "The roofer comes on 12 January 2027.",
            "Edit: he came.",
            "he came",
            "(planned; outcome: he came)",
        ),
        (
            "De dakwerker komt op 12 januari 2027.",
            "Bijwerking: hij kwam.",
            "hij kwam",
            "(gepland; uitkomst: hij kwam)",
        ),
    ],
)
def test_own_later_edit_can_be_cited_and_validated(plan, edit, outcome, label):
    """An undated later edit supports happened_here despite an older creation date."""
    target = engram("roof", plan + "\n\n" + edit, written="2026-12-01")
    clauses, request, allowed = request_for(target, [target])
    (record,) = request["evidence"]
    assert record["text"] == edit
    assert allowed[0][0]["own"] is True
    result = validate_output(
        target.body,
        clauses,
        allowed,
        {
            "describes_present": True,
            "changes": [
                {
                    "index": 0,
                    "status": "happened",
                    "evidence_id": record["id"],
                    "outcome": outcome,
                }
            ],
        },
    )
    assert label in result
    assert "outcome not recorded" not in result
    assert "see [[" not in result and "zie [[" not in result


def test_own_evidence_must_follow_the_clause_and_not_repeat_a_plan():
    """Neither an earlier record nor a later future sentence proves completion."""
    target = engram(
        "roof",
        "He came.\n\nThe roofer comes on 12 January 2027.\n\nHe will return.",
    )
    _, request, _ = request_for(target, [target])
    assert request["evidence"] == []


def test_unlinked_records_need_two_clause_terms_not_a_matching_title():
    """One shared body word or a topic title alone cannot admit an external block."""
    target = engram("plan", "Roof tiles scheduled for 12 January 2027.")
    one_word = engram("one", "Roof concert finished on 13 January 2027.")
    title_only = engram("title", "Dinner tasted good.", title="Roof tiles")
    related = engram("result", "Roof tiles fitted on 13 January 2027.")
    _, request, _ = request_for(target, [target, one_word, title_only, related])
    assert [r["path"] for r in request["evidence"]] == [related.path]


def test_linked_hub_blocks_still_need_clause_relevance_and_no_future_wording():
    """An explicit link does not admit a hub's unrelated blocks or later plans."""
    target = engram(
        "plan", "Roof tiles scheduled for 12 January 2027.\n\n[[hub.md|Log]]"
    )
    hub = engram(
        "hub",
        "Roof tiles fitted on 13 January 2027.\n\n"
        "Dinner tasted good.\n\n"
        "Roof tiles will be replaced on 16 January 2027.",
    )
    _, request, _ = request_for(target, [target, hub])
    assert [r["text"] for r in request["evidence"]] == [
        "Roof tiles fitted on 13 January 2027.\n"
    ]


@pytest.mark.parametrize(
    "reference,found",
    [
        ("[[log.md|Record]]", True),
        ("`[[log.md]]`", False),
        ("```\n[[log.md]]\n```", False),
    ],
)
def test_links_use_shared_prose_parser(reference, found):
    """Display labels link normally; code examples are not graph relationships."""
    target = engram("plan", "Roof tiles scheduled for 12 January 2027.\n\n" + reference)
    record = engram("log", "Roof inspected on 13 January 2027.")
    _, request, _ = request_for(target, [target, record])
    assert bool(request["evidence"]) is found


def test_links_do_not_outrank_more_specific_unlinked_records():
    """Shared clause terms rank first, with graph relationships only breaking ties."""
    target = engram("plan", "Roof tiles scheduled for 12 January 2027.\n\n[[hub.md]]")
    linked = engram("hub", "Roof inspected on 13 January 2027.")
    specific = engram("specific", "Roof tiles fitted on 13 January 2027.")
    clauses = select_clauses(target.path, target.title, target.body, TODAY)
    found = outcome_evidence(clauses[0], [target, linked, specific], target)
    assert [r["path"] for r in found] == [specific.path, linked.path]


def wire_bytes(records):
    """Count the actual wire records, independently of internal metadata.

    :param records: records sent to the model
    :returns: compact UTF-8 JSON bytes
    """
    return len(json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode())


def test_budgets_include_paths_ids_json_and_utf8_and_deduplicate_shared_records():
    """A text-only budget would admit these records; full serialized budgets must not."""
    target = engram(
        "plan",
        "\n\n".join(
            f"Roof tiles scheduled for {d} January 2027." for d in range(10, 20)
        ),
    )
    clauses = select_clauses(target.path, target.title, target.body, TODAY)
    records = [
        {"note": str(i), "path": f"{i}/" + "p" * 240, "own": False, "text": "é" * 180}
        for i in range(len(clauses))
    ]
    shared = {
        "note": "s",
        "path": "shared.md",
        "own": False,
        "text": "Roof tiles fitted.",
    }
    oversized = {
        "note": "big",
        "path": "p" * EVIDENCE_BUDGET,
        "own": False,
        "text": "Done.",
    }
    request, allowed = build_request(
        target, clauses, [[r, shared, oversized] for r in records], TODAY
    )
    assert wire_bytes(request["evidence"]) <= REQUEST_EVIDENCE_BUDGET
    assert len(request["evidence"]) < len(records)
    assert sum(r["path"] == shared["path"] for r in request["evidence"]) == 1
    assert all(r["path"] != oversized["path"] for r in request["evidence"])
    for found in allowed:
        sent = [{k: r[k] for k in ("id", "path", "text")} for r in found]
        assert wire_bytes(sent) <= EVIDENCE_BUDGET
        assert all(r in request["evidence"] for r in sent)


async def test_space_boundary_is_enforced_by_reader(world):
    """Matching records in another owned space never enter retrieval inputs."""
    caller = caller_for(world[0])
    await save_as(
        caller, "personal", "plan", "Roof tiles scheduled for 12 January 2027."
    )
    await save_as(caller, "team", "record", "Roof tiles fitted on 13 January 2027.")
    notes = await DreamReader(caller.principal, "personal").read()
    target = next(n for n in notes if n.path == "plan.md")
    _, request, _ = request_for(target, notes)
    assert request["evidence"] == []
