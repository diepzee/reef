"""Fake-model checks for resumable long-engram comparisons."""

import copy
import json
import re
from pathlib import Path

import dream_headroom
import parts_corpus_size
import pytest
import recall_long


def test_review_fixtures_have_realistic_dense_heading_counts():
    """The measurement must keep long, densely structured fictional bodies."""
    scenarios = json.loads(
        (
            Path(__file__).parents[1] / "eval/dream/headroom/parts-review.json"
        ).read_text()
    )
    bodies = {
        len(item["body"]): item["body"]
        for scenario in scenarios
        if scenario["id"].startswith("dense-")
        for item in scenario["engrams"]
    }
    assert set(bodies) == {24000, 80000}
    for body in bodies.values():
        assert len(re.findall(r"^## ", body, re.MULTILINE)) == 18
        assert len(re.findall(r"^### ", body, re.MULTILINE)) == 50
        assert "- **Inventory:**" in body


async def test_corpus_size_replay_reports_only_aggregate_numbers(tmp_path):
    """The private runner keeps source-bearing deliveries out of its result."""
    source = tmp_path / "export.json"
    source.write_text(
        json.dumps(
            {
                "engrams": [
                    {
                        "path": "fictional.md",
                        "title": "Fictional title",
                        "tags": ["fictional"],
                        "body": "x" * 7500,
                        "version": 1,
                        "updated_at": "2026-12-14T00:00:00",
                    }
                ]
            }
        )
    )
    result = await parts_corpus_size.measure(source, tmp_path / "results")
    assert result["count"] == 1
    policies = result["policies"]
    assert policies["whole"]["body_chars"]["total"] == 7500
    assert policies["first"]["body_chars"]["total"] == 5500
    assert policies["middle"]["body_chars"]["total"] == 6000
    assert policies["last"]["body_chars"]["total"] == 5500
    assert policies["walk"]["body_chars"]["total"] == 8500
    assert policies["walk"]["opens"]["total"] == 2
    assert "fictional" not in json.dumps(result).lower()


def test_literal_coverage_requires_source_text_not_metadata():
    """An outline title or a different engram cannot satisfy evidence coverage."""
    evidence = [{"ref": "personal/a.md", "text": "The fee is 37 euro."}]
    assert recall_long.evidence_delivered(
        evidence, [{"ref": "personal/a.md#part=example", "body": "The fee is 37 euro."}]
    ) == [True]
    assert recall_long.evidence_delivered(
        evidence,
        [
            {
                "ref": "personal/a.md",
                "outline": "The fee is 37 euro.",
                "body": "Unrelated",
            },
            {"ref": "personal/b.md", "body": "The fee is 37 euro."},
        ],
    ) == [False]


async def test_journal_reuses_answers_and_refuses_changed_inputs(tmp_path):
    """Completed calls are reused; changed inputs never silently reuse a verdict."""
    count = 0

    async def fake(*args):
        nonlocal count
        count += 1
        return {"answer": "37"}

    calls = recall_long.Calls(call=fake)
    request = {"question": "Fee?"}
    assert await calls.invoke(tmp_path, "answer", request, {}) == {"answer": "37"}
    assert await calls.invoke(tmp_path, "answer", request, {}) == {"answer": "37"}
    assert count == 1
    with pytest.raises(dream_headroom.MeasurementStopped, match="different inputs"):
        await calls.invoke(tmp_path, "changed", request, {})


async def test_interrupted_call_requires_explicit_retry(tmp_path):
    """A possibly spent request is not silently sent again after interruption."""

    async def failed(*args):
        raise RuntimeError("fictional interruption")

    with pytest.raises(RuntimeError):
        await recall_long.Calls(call=failed).invoke(tmp_path, "x", {}, {})
    with pytest.raises(dream_headroom.MeasurementStopped, match="retry-incomplete"):
        await recall_long.Calls(call=failed).invoke(tmp_path, "x", {}, {})

    async def succeeded(*args):
        return {"answer": "done"}

    assert await recall_long.Calls(retry=True, call=succeeded).invoke(
        tmp_path, "x", {}, {}
    ) == {"answer": "done"}
    assert not (tmp_path / "pending.json").exists()


async def test_open_only_named_refs_and_include_decision_cost(tmp_path):
    """The planner sees no full text or labels; only its selected body is supplied."""
    seen = []

    async def fake(instruction, request, schema):
        seen.append(copy.deepcopy(request))
        return (
            {"sufficient": False, "open_refs": ["personal/a.md", "other/private.md"]}
            if len(seen) == 1
            else {"answer": "37 euro"}
        )

    scenario = {
        "question": "Fee?",
        "today": "2026-12-13",
        "must_include": ["HIDDEN_LABEL"],
    }
    hits = [
        {
            "kind": "engram",
            "ref": "personal/a.md",
            "passage": "Excerpt",
            "passage_is_partial": True,
        },
        {
            "kind": "engram",
            "ref": "personal/b.md",
            "passage": "Unselected",
            "passage_is_partial": True,
        },
    ]
    full = [
        {"ref": "personal/a.md", "body": "FULL_SELECTED_BODY" * 2000},
        {"ref": "personal/b.md", "body": "UNSELECTED_FULL_BODY"},
    ]
    result, metrics = await recall_long.answer_one(
        scenario, "V2", 1, hits, full, tmp_path, recall_long.Calls(call=fake)
    )
    assert result == "37 euro"
    assert "FULL_SELECTED_BODY" not in str(seen[0])
    assert "UNSELECTED_FULL_BODY" not in str(seen)
    assert "HIDDEN_LABEL" not in str(seen)
    assert seen[1]["passages"][0]["passage"] == full[0]["body"]
    assert metrics["total_input_chars"] > metrics["answer_prompt_chars"]
    assert metrics["opened_refs"] == ["personal/a.md"]
    assert (
        recall_long.read(tmp_path / "1/opened.json")["refused"][0]["check"]
        == "not_an_eligible_partial_result"
    )


async def test_open_budget_and_sufficient_answer_do_not_expand(tmp_path):
    """Oversized bodies and a sufficient decision keep the original passages."""
    for sufficient in (False, True):

        async def fake(instruction, request, schema, sufficient=sufficient):
            return (
                {"sufficient": sufficient, "open_refs": ["personal/a.md"]}
                if "sufficient" in schema["properties"]
                else {"answer": "Unknown"}
            )

        hits = [
            {
                "kind": "engram",
                "ref": "personal/a.md",
                "passage": "Small",
                "passage_is_partial": True,
            }
        ]
        _, metrics = await recall_long.answer_one(
            {"question": "Fee?", "today": "2026-12-13"},
            "V2",
            1,
            hits,
            [{"ref": "personal/a.md", "body": "x" * 80001}],
            tmp_path / str(sufficient),
            recall_long.Calls(call=fake),
        )
        assert metrics["opened_body_chars"] == 0
        assert metrics["opened_refs"] == []


def test_long_calibration_values_are_neighbours():
    """Each wrong value belongs to a different item in the same long source."""
    cases = recall_long.long_calibration()
    assert len(cases) == 6
    for scenario, body, correct, wrong in cases:
        assert len(body) > 6000
        assert correct in body and wrong not in body
        assert scenario["must_include"] == [correct]
        assert scenario["must_not_include"] == [wrong]


async def test_fresh_load_resumes_after_world_import(tmp_path, monkeypatch):
    """The blind path resumes one identity after an interrupted world load."""
    from types import SimpleNamespace

    import world
    import world_load
    import world_schema
    from test_embedding import FakeEmbedder

    from reef import embedding
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.engrams import get_engram

    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().embedding, "url", "http://fake")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    exported, _ = world.export_world(
        world_schema.load_world(recall_long.ROOT / "eval/world")
    )
    scenario = {
        "id": "fictional-long",
        "space": "personal",
        "engrams": [
            {
                "path": "test/rowing-prices.md",
                "title": "Rowing prices",
                "body": "The rowing fee is 37 euro.\n" * 300,
                "written": "2026-12-01",
                "author": "owner",
            }
        ],
    }
    args = SimpleNamespace(output=tmp_path, reuse_memory=None)
    original_load = world_load.load_export

    async def interrupted(*args, **kwargs):
        await original_load(*args, **kwargs)
        raise RuntimeError("Stopped after loading the world")

    monkeypatch.setattr(world_load, "load_export", interrupted)
    with pytest.raises(RuntimeError, match="Stopped after"):
        await recall_long.load_memory(args, exported, [scenario])
    fixture = recall_long.read(tmp_path / "memory/fixture.json")
    monkeypatch.setattr(world_load, "load_export", original_load)
    owner, targets = await recall_long.load_memory(args, exported, [scenario])
    assert str(owner.person_id) == fixture["owner"]
    assert targets == {}
    async with transaction_scope():
        engram = await get_engram(owner, "personal", "test/rowing-prices.md")
        assert engram.body == scenario["engrams"][0]["body"]
        assert engram.created_at.date().isoformat() == "2026-12-01"
    assert await recall_long.load_memory(args, exported, [scenario]) == (owner, {})


def test_before_strips_only_new_fields_without_mutation():
    """The eval baseline retains the product passage, ranking and file shape."""
    hits = [
        {
            "ref": "personal/a.md",
            "passage": "Excerpt",
            "engram_chars": 9000,
            "passage_is_partial": True,
            "read_more": {"tool": "open"},
        },
        {"ref": "gezin/file/report", "passage": "Page", "page": 2},
    ]
    original = copy.deepcopy(hits)
    assert recall_long.before_fields(hits) == [
        {"ref": "personal/a.md", "passage": "Excerpt"},
        hits[1],
    ]
    assert hits == original
