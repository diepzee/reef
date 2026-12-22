"""Deterministic pilot labels and diagnostics; no generated answers or judges."""

import copy
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import dream_scale as scale
import pytest


def pilot() -> tuple[dict, list[dict]]:
    """Read only the committed development fixture.

    :returns: fictional sessions and development questions
    """
    return (
        scale.read(scale.ROOT / "eval/dream/scale/pilot.json"),
        scale.read(scale.ROOT / "eval/dream/scale/questions-dev.json"),
    )


def test_frozen_pilot_chronology_and_evidence() -> None:
    """All questions use observed, current assertions with actual write evidence."""
    world, questions = pilot()
    scale.validate(world, questions)
    assert len(world["sessions"]) == 114
    assert len(questions) == 12
    assert {c["tool"] for s in world["sessions"] for c in s["calls"]} == {
        "write",
        "log",
        "remember",
    }


def test_future_knowledge_and_missing_quote_rejected() -> None:
    """The writer cannot cite a fact before learning it or omit its evidence."""
    world, questions = pilot()
    bad = copy.deepcopy(world)
    bad["facts"][0]["observed"] = "2025-01-01"
    with pytest.raises(ValueError, match="future knowledge"):
        scale.validate(bad, questions)
    bad = copy.deepcopy(world)
    bad["facts"][0]["quote"] = "This is absent."
    with pytest.raises(ValueError, match="quote absent"):
        scale.validate(bad, questions)


def test_question_cannot_request_a_superseded_value_as_current() -> None:
    """A dated change invalidates old current-value labels, without a model."""
    world, questions = pilot()
    old = next(f for f in world["facts"] if f.get("valid_to"))
    questions[0]["fact_ids"] = [old["id"]]
    with pytest.raises(ValueError, match="not valid"):
        scale.validate(world, questions)


def test_alternative_sources_and_passage_visibility_are_separate() -> None:
    """One equivalent ref covers the fact; an omitted passage quote does not."""
    facts = [{"id": "f", "entity": "e", "property": "p"}]
    evidence = {
        "f": [
            {"ref": "personal/a.md", "quote": "value 37"},
            {"ref": "personal/b.md", "quote": "value 37"},
        ]
    }
    q = {"fact_ids": ["f"], "today": "2024-03-31"}
    row = scale.measure_hits(
        q, facts, evidence, [{"ref": "personal/b.md", "passage": "Another section"}]
    )
    assert row["all_facts"] is True
    assert row["facts_in_passages"] == []
    assert len(row["needed_refs"]) == 2 and len(row["found_refs"]) == 1


def test_old_missing_is_not_a_current_ranking_win() -> None:
    """Only compare ranks when both distinct current and old sources occur."""
    facts = [
        {"id": "new", "entity": "e", "property": "p"},
        {"id": "old", "entity": "e", "property": "p", "valid_to": "2024-02-01"},
    ]
    evidence = {
        "new": [{"ref": "personal/new.md", "quote": "42"}],
        "old": [{"ref": "personal/old.md", "quote": "39"}],
    }
    q = {"fact_ids": ["new"], "today": "2024-03-31"}
    hits = [{"ref": "personal/new.md", "passage": "42"}]
    assert (
        scale.measure_hits(q, facts, evidence, hits)["current_order"][0][
            "current_above_old"
        ]
        is None
    )
    hits.insert(0, {"ref": "personal/old.md", "passage": "39"})
    assert (
        scale.measure_hits(q, facts, evidence, hits)["current_order"][0][
            "current_above_old"
        ]
        is False
    )


def test_near_copy_rule_does_not_remove_any_result() -> None:
    """Long copies are diagnostic pairs; very short matches are not counted."""
    text = " ".join(f"word{i}" for i in range(25))
    hits = [
        {"ref": "a", "passage": text},
        {"ref": "b", "passage": text.upper()},
        {"ref": "c", "passage": "brief note"},
        {"ref": "d", "passage": "brief note"},
    ]
    assert scale.near_pairs(hits) == [["b", "a"]]
    assert len(hits) == 4


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://localhost/reef",
        "postgresql://localhost:5433/reef_test",
        "postgresql://elsewhere:5433/reef_dream_c",
        "postgresql://localhost:5432/reef_dream_c",
        "postgresql://localhost:5433/reef_dream_c?host=elsewhere",
        "postgresql://localhost:5433/reef_dream_c#fragment",
    ],
)
def test_unsafe_database_refused(monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    """Reject unsafe destinations before importing the runtime or connecting."""
    monkeypatch.setenv("DATABASE_URL", dsn)
    with pytest.raises(ValueError):
        scale.configure("reef_dream_c")


def test_session_clock_is_fixed() -> None:
    """The inbox uses the fictional date, including on a later resume."""
    from dream_scale_runtime import session_clock

    clock = session_clock(datetime(2024, 2, 11, 12, tzinfo=UTC).replace(tzinfo=None))
    assert clock.now(UTC).isoformat() == "2024-02-11T12:00:00+00:00"


async def test_failed_query_embedding_refuses_measurement(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The pilot cannot silently report a keyword-only product fallback."""
    import dream_scale_runtime as runtime

    fake = AsyncMock(return_value=None)
    monkeypatch.setattr(runtime.embedding, "embed_question", fake)
    monkeypatch.setattr(
        runtime.find, "load_index", AsyncMock(return_value={"spaces": []})
    )

    async def recalling(*args, **kwargs):
        """Follow the same query-embedding entry point used by product recall."""
        return await runtime.embedding.embed_question("fictional question")

    monkeypatch.setattr(runtime.find, "recall", recalling)
    with pytest.raises(scale.PilotError, match="query embedding failed"):
        await runtime.measure(
            None,
            {"sessions": [{"date": "2024-03-31"}]},
            [{"id": "q", "question": "fictional", "space": None}],
            {"live": {}, "evidence": {}},
            tmp_path,
        )
    assert runtime.embedding.embed_question is fake
