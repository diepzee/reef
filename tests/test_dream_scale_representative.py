"""Guard exact person edits, chronology and revision-shape measurement."""

import copy
from pathlib import Path
from unittest.mock import AsyncMock

import dream_scale as scale
import dream_scale_representative as representative
import pytest


def test_frozen_person_sequence_and_future_material() -> None:
    """Every supplied section is dated, and exact edits replay before actor turns."""
    world, fingerprint = representative.inputs()
    assert len(fingerprint) == 64
    assert len(world["events"]) == 56
    kinds = [e["kind"] for e in world["events"]]
    assert kinds.count("import") == 14
    assert kinds[-8:] == ["assistant"] * 8
    for event in world["events"]:
        if "section" in event:
            assert representative.material(event).startswith(event["section"] + "\n")
        if event["kind"] == "assistant":
            assert "expected_version" not in event["message"]
            assert "fact_ids" not in event["message"]


def test_person_replacement_refuses_ambiguous_or_missing_text() -> None:
    """An intervening change cannot silently redirect an explicit correction."""
    event = {"kind": "replace", "old": "old", "new": "new"}
    assert representative.edit("one old value", event) == "one new value"
    for body in ("already new", "old and old"):
        with pytest.raises(scale.PilotError):
            representative.edit(body, event)
    with pytest.raises(scale.PilotError):
        representative.material({"material": "../../outside.md"})


def test_shape_keeps_deletions_zero_changes_and_same_timestamp_order() -> None:
    """Version order, not equal clock values, determines signed change sizes."""
    live = {
        "personal/work.md": {"body": "x" * 6500, "version": 4},
        "personal/short.md": {"body": "short", "version": 1},
        "personal/meta/persona.md": {"body": "stub", "version": 1},
    }
    rows = [
        {
            "ref": "personal/work.md",
            "body": "x" * size,
            "version": version,
            "date": day,
            "channel": channel,
        }
        for version, size, day, channel in [
            (1, 7000, "2024-04-01T10:00:00", "person"),
            (2, 7200, "2024-04-01T10:02:00", "person"),
            (3, 7200, "2024-04-01T10:02:00", "assistant"),
            (4, 6500, "2024-04-22T10:00:00", "assistant"),
        ]
    ]
    rows += [
        {
            "ref": "personal/short.md",
            "body": "short",
            "version": 1,
            "date": "2024-04-01T10:00:00",
            "channel": "person",
        }
    ]
    metadata = {r: {"tags": [], "created_at": "2024-04-01T10:00:00"} for r in live}
    result = representative.shape(live, list(reversed(rows)), [], metadata)
    assert result["content_engrams"] == 2
    assert result["automatic_engrams"] == 1
    assert (result["additions"], result["removals"], result["same_length"]) == (1, 1, 1)
    assert result["changes"]["median"] == 0
    assert result["zero_gaps"] == 1
    assert result["at_least_14_days"] == 1
    assert result["long_revisions"]["median"] == 4
    assert result["short_revisions"]["median"] == 1
    broken = copy.deepcopy(live)
    broken["personal/work.md"]["version"] = 5
    with pytest.raises(scale.PilotError):
        representative.shape(broken, rows, [], metadata)


def test_distribution_does_not_hide_first_version_larger_than_final() -> None:
    """Ratios above one are possible when a kept document becomes shorter."""
    assert representative.distribution([0.3, 0.6, 0.9, 1.2])["max"] == 1.2
    assert representative.distribution([])["median"] is None


async def test_wrongly_recorded_fact_is_not_a_retrieval_miss(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keep the question while separating a missing recording from search failure."""
    import dream_scale_representative_runtime as runtime

    world = {
        "facts": [{"id": "recorded"}, {"id": "wrong_date"}],
        "questions": [{"id": "q", "fact_ids": ["recorded", "wrong_date"]}],
    }
    live = {"personal/a.md": {"body": "A supported fact.", "version": 2}}
    scale.write(
        tmp_path / "source-review.json",
        {
            "reviewed": True,
            "sources_hash": scale.digest(live),
        },
    )
    scale.write(
        tmp_path / "evidence.json",
        {
            "recorded": [
                {"ref": "personal/a.md", "version": 2, "quote": "A supported fact."}
            ],
            "wrong_date": [],
        },
    )
    raw = {
        "questions": [
            {
                "id": "q",
                **{
                    limit: {"facts_covered": ["recorded"], "all_facts": False}
                    for limit in ("5", "20")
                },
            }
        ]
    }
    monkeypatch.setattr(runtime.base, "measure", AsyncMock(return_value=raw))
    await runtime.measure("person", world, {"live": live}, tmp_path)
    result = scale.read(tmp_path / "measures.json")
    assert result["unrecorded_required_facts"] == ["wrong_date"]
    assert result["questions"][0]["5"]["all_recorded_facts"] is True
    assert result["questions"][0]["5"]["all_facts"] is None
    runtime.base.measure.assert_awaited_once()
