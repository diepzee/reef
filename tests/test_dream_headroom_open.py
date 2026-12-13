"""Check open/ten controls with fictional content and fake model hooks."""

import copy
import json
import sys

import dream_headroom as headroom
import dream_headroom_open as opening
import dream_openai
import pytest
from test_dream_headroom import FakeHook


def test_refusal_cannot_write_into_original_run(tmp_path, monkeypatch):
    """Even a failed extension leaves all original artifacts untouched."""
    baseline = tmp_path / "baseline"
    baseline.mkdir()
    (baseline / "summary.json").write_text('{"complete": true}')
    original = opening.manifest(baseline)

    async def refused(args):
        raise headroom.MeasurementStopped("Refused extension.")

    monkeypatch.setattr(opening, "run_extension", refused)
    monkeypatch.setattr(
        sys,
        "argv",
        ["headroom", "--extend", str(baseline), "--output", str(baseline / "nested")],
    )
    with pytest.raises(SystemExit, match="Stopped"):
        headroom.main()
    assert opening.manifest(baseline) == original


async def test_characters_match_actual_hook(monkeypatch):
    """Count the actual prompt, including Unicode, metadata and instructions."""
    request = {
        "question": "Hoeveel?",
        "today": "2026-12-13",
        "passages": [{"passage": "€37\nDeux."}],
    }
    prompts = []

    async def call(instruction, data, schema):
        prompts.append(dream_openai._prompt(instruction, data))
        return {"answer": "37"}

    monkeypatch.setattr(dream_openai, "_call", call)
    await dream_openai.answer(request)
    assert opening.prompt_characters(request) == len(prompts[0])


async def test_extension_only_answers_new_conditions(tmp_path):
    """Three new conditions make nine calls and never rewrite old results."""
    scenario = {
        "id": "fiction",
        "space": "personal",
        "question": "Fee?",
        "today": "2026-12-13",
        "right_engrams": ["sample-0.md"],
        "must_include": ["The fee is 37 euro."],
        "must_not_include": [],
    }
    hit = {
        "kind": "engram",
        "space": "personal",
        "engram": "sample-0.md",
        "ref": "personal/sample-0.md",
        "passage": "The fee is 37 euro.",
    }
    contexts = {
        scenario["id"]: {c: [hit] for c in ("before", "oracle", *opening.CONDITIONS)}
    }
    hook = FakeHook()
    result = await headroom.answer_conditions(
        [scenario], contexts, tmp_path, hook=hook, conditions=opening.CONDITIONS
    )
    assert len(hook.calls) == 10
    assert all(result[0][key] == 3 for key in opening.CONDITIONS)
    assert "headroom" not in result[0]
    assert len(list(tmp_path.glob("questions/*/*/*/input.json"))) == 9
    assert not list(tmp_path.glob("questions/*/before"))
    assert not list(tmp_path.glob("questions/*/oracle"))


async def test_open_keeps_order_metadata_and_file_passage(tmp_path, monkeypatch):
    """Only a selected engram's passage is replaced, even when it is long."""
    from reef.methods import find

    full = "Aquarium opening hours.\n" * 400
    hits = [
        {"kind": "engram", "ref": "personal/a.md", "passage": "cut", "score": 2},
        {"kind": "file", "ref": "personal/file/example", "passage": "file passage"},
    ]
    original = copy.deepcopy(hits)

    async def product_open(caller, reason, refs):
        assert refs == ["personal/a.md"]
        return [{"ref": refs[0], "body": full}]

    monkeypatch.setattr(find, "open", product_open)
    result = await opening.opened(None, hits, tmp_path / "opened.json")
    assert hits == original
    assert result == [dict(hits[0], passage=full), hits[1]]

    async def unavailable(*args):
        return [{"ref": "personal/a.md", "error": "not_found"}]

    monkeypatch.setattr(find, "open", unavailable)
    with pytest.raises(headroom.MeasurementStopped, match="could not be opened"):
        await opening.opened(None, hits, tmp_path / "unavailable.json")


async def test_product_recall_ten_and_graph_rollback(tmp_path, monkeypatch):
    """Real recall/open use original links; temporary changes never persist."""
    from test_embedding import FakeEmbedder

    from reef import embedding
    from reef.access import arm
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.engrams import save_engram
    from reef.links import Resolver, sync_typed_links
    from reef.methods import Caller
    from reef.methods.find import recall
    from reef.models import LinkKind
    from reef.relations import Relations

    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().embedding, "url", "http://fake")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    owner, _ = await headroom.new_memory()
    records = []
    async with transaction_scope():
        for i in range(12):
            records.append(
                await save_engram(
                    owner,
                    "personal",
                    f"aquarium-{i}.md",
                    f"Aquarium ticket costs {i + 20} euro.\n" * 120,
                    title=f"Aquarium ticket {i}",
                    message="fixture",
                )
            )
    await headroom.embed_memory(owner)
    caller = Caller(owner, "system", "headroom")
    question = "How much is the aquarium ticket?"
    before = await recall(caller, "fixture", question)
    ten = await recall(caller, "fixture", question, limit=10)
    assert len(before) == 5
    assert len(ten) == 10
    async with transaction_scope():
        await arm(owner)
        resolver = await Resolver.for_person(owner)
        await sync_typed_links(
            resolver,
            records[0].id,
            records[0].space_id,
            Relations({LinkKind.SUPERSEDES: (records[1].path,)}),
        )
    snapshot = await opening.memory_snapshot(owner)
    baseline = {"fiction": {"before": before, "oracle": []}}
    scenarios = [{"id": "fiction", "question": question}]
    result = await opening.collect_open(
        scenarios, owner, baseline, {str(records[0].id): []}, tmp_path
    )
    assert result["fiction"]["control_d"] == ten
    for condition, source in (("control_c", before), ("control_e", ten)):
        expanded = result["fiction"][condition]
        assert [h["ref"] for h in expanded] == [h["ref"] for h in source]
        by_path = {e.path: e.body for e in records}
        assert any(len(h["passage"]) > 1500 for h in expanded)
        for hit in expanded:
            if hit["engram"] in by_path:
                assert hit["passage"] == by_path[hit["engram"]]
    assert await opening.memory_snapshot(owner) == snapshot
    assert json.loads((tmp_path / "memory-verification.json").read_text())["unchanged"]

    baseline["fiction"]["before"] = []
    with pytest.raises(headroom.MeasurementStopped, match="differs from the original"):
        await opening.collect_open(
            scenarios, owner, baseline, {str(records[0].id): []}, tmp_path / "mismatch"
        )
    assert await opening.memory_snapshot(owner) == snapshot
