"""Guard the scale experiment's isolation, frozen probes and hard creation cap."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import dream_scale as scale
import dream_scale_bulk as bulk
import pytest
from dream_scale_bulk_measure import aggregate, numeric, remap
from dream_scale_bulk_runtime import creation_bound


def test_life_is_bounded_dated_and_reproducible() -> None:
    """Dates are person-visible; new subjects precede all follow-up references."""
    events = bulk.life()
    assert len(events) == 3500
    assert scale.digest(events) == scale.digest(bulk.life())
    assert len({e["id"] for e in events}) == 3500
    assert [e["date"] for e in events] == sorted(e["date"] for e in events)
    for i, event in enumerate(events):
        assert event["message"].startswith(f"Het is {event['date']}.")
        assert event["subject"] <= i // 2
        assert "expected_version" not in event["message"]
        assert "tags" not in event["message"]


def test_middle_heading_is_not_selected_for_retrieval_success() -> None:
    """Only document order chooses the probe; code examples never become probes."""
    assert bulk.middle_heading("No heading") is None
    body = "# One\n```md\n## hidden\n```\n## Two\n### Three\n#### Four ###\n"
    assert bulk.middle_heading(body) == "Three"
    assert bulk.middle_heading("## One\n## Two\n") == "Two"


def test_private_output_is_contained(tmp_path: Path) -> None:
    """Raw private artifacts cannot be redirected into a repository fixture."""
    with pytest.raises(scale.PilotError):
        bulk.private_path(tmp_path)
    assert (
        bulk.private_path(bulk.PRIVATE / "scale-156")
        == (bulk.PRIVATE / "scale-156").resolve()
    )


def test_namespaced_fiction_links_keep_labels_fragments_and_code() -> None:
    """Real text is never remapped; fiction retains its original link semantics."""
    body = "[[a.md]] [[gezin:b.md#today|B]] `[[a.md]]`\n```\n[[a.md]]\n```\n"
    assert (
        remap(body, "personal", {"personal": "personal", "gezin": "household"})
        == "[[bulk/personal/a.md]] [[household:bulk/gezin/b.md#today|B]] `[[a.md]]`\n```\n[[a.md]]\n```\n"
    )
    with pytest.raises(scale.PilotError):
        remap("[[meta/persona.md]]", "personal", {"personal": "personal"})


def test_fiction_import_keeps_shared_to_personal_links_cross_space() -> None:
    """An otherwise forbidden edge must not become a same-space edge on import."""
    mapping = {"personal": "personal", "gezin": "household"}
    assert remap("[[personal:a.md]] [[b.md]]", "gezin", mapping) == (
        "[[personal:bulk/personal/a.md]] [[bulk/gezin/b.md]]"
    )
    with pytest.raises(scale.PilotError):
        remap("[[unknown:a.md]]", "gezin", mapping)


def test_creation_bound_counts_new_paths_not_revisions() -> None:
    """Updates remain possible near the ceiling; a multi-create cannot exceed it."""
    refs = {"personal/kept.md", "personal/inbox.md"}
    assert (
        creation_bound(
            "write",
            {
                "space": "personal",
                "engrams": [
                    {"path": "kept.md"},
                    {"path": "new.md"},
                    {"path": "new.md"},
                ],
            },
            refs,
        )
        == 1
    )
    assert creation_bound("remember", {"space": "personal"}, refs) == 0
    assert creation_bound("remember", {"space": "gezin"}, refs) == 1
    assert creation_bound("log", {}, refs) == 1
    assert creation_bound("undo", {}, refs) == 0
    assert creation_bound("recall", {}, refs) == 0


def test_aggregates_keep_only_counts_not_queries_or_refs() -> None:
    """Paired losses are counted per target even when two queries are identical."""

    def row(identifier: str, rank: int | None) -> dict:
        return {
            "probe": {
                "id": identifier,
                "kind": "title",
                "query": "private query",
                "ref": "private/ref",
            },
            "limit": 5,
            "rank": rank,
            "seconds": 1.0,
            "fictional_hits": 2,
            "near_pairs": 1,
            "services": {"embedding_calls": 1},
            "reranker_resting": False,
        }

    result = aggregate([row("a", None), row("b", 1)], [row("a", 1), row("b", 1)])
    assert numeric(result)
    assert result["title"]["5"]["lost_from_baseline"] == 1
    assert result["title"]["5"]["kept_from_baseline"] == 1
    assert "private" not in str(result)
    assert not numeric({"unexpected": "source text"})
    assert not numeric({"nested": [{"text": "source text"}]})


async def test_import_keeps_new_timestamp_even_when_the_body_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later identical write still carries the source's recency into search."""
    import dream_scale_bulk_measure as measure

    @asynccontextmanager
    async def transaction() -> AsyncIterator[None]:
        """Keep the import test outside the database.

        :returns: an inert transaction scope
        """
        yield

    old = SimpleNamespace(
        id=uuid4(),
        body="An unchanged fictional fact.",
        title="Fiction",
        tags=[],
        version=1,
        created_at=datetime.fromisoformat("2022-01-01T00:00:00"),
        updated_at=datetime.fromisoformat("2022-01-01T00:00:00"),
    )
    monkeypatch.setattr(measure, "transaction_scope", transaction)
    monkeypatch.setattr(measure, "arm", AsyncMock())
    monkeypatch.setattr(measure.engrams, "get_engram", AsyncMock(return_value=old))
    saved = AsyncMock(return_value=old)
    monkeypatch.setattr(measure.engrams, "save_engram", saved)
    monkeypatch.setattr(
        measure.Engram, "update", Mock(return_value=SimpleNamespace(where=AsyncMock()))
    )
    await measure.import_one(
        "fictional owner",
        "personal",
        {
            "path": "fiction.md",
            "body": old.body,
            "title": old.title,
            "tags": [],
            "created_at": "2022-01-01T00:00:00",
            "updated_at": "2022-02-01T00:00:00",
        },
    )
    saved.assert_awaited_once()
    assert saved.call_args.kwargs["expected_version"] == 1
    assert saved.call_args.args[3] == old.body
