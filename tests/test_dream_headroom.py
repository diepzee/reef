"""Fictional checks for the stage 0 protocol; never call outside models."""

import copy
import json
from types import SimpleNamespace

import dream_headroom as headroom
import dream_openai
import pytest


@pytest.mark.parametrize(
    "dsn",
    [
        "",
        "postgresql://localhost/reef",
        "postgresql://localhost:5433/reef_test",
        "postgresql://elsewhere:5433/reef_dream_a",
        "postgresql://localhost:5432/reef_dream_a",
        "postgresql://localhost:5433/reef_dream_other",
        "postgresql://localhost:5433/reef_dream_a?host=elsewhere",
    ],
)
def test_database_guard(dsn):
    """Reject unsafe destinations before importing the product database."""
    with pytest.raises(ValueError):
        headroom.isolated_database(dsn)


def test_dedup_fixed_rule_refills_and_keeps_numbers():
    """Copies collapse; a short changed value and empty passages remain."""
    passages = [
        "Fee is 37 euro",
        "FEE IS 37 EURO!",
        "Fee is 38 euro",
        "",
        "",
        "A sixth distinct passage",
    ]
    hits = [{"ref": str(i), "passage": text} for i, text in enumerate(passages)]
    assert headroom.deduplicate(hits) == [hits[i] for i in (0, 2, 3, 4, 5)]
    words = [f"token{i}" for i in range(20)]
    long = [{"passage": " ".join(words)}, {"passage": " ".join(words[:-1])}]
    assert headroom.deduplicate(long) == long[:1]


@pytest.fixture
def scenarios():
    """Supply twenty made-up scenarios, unrelated to the blind fixture."""
    return [
        {
            "id": f"fiction-{i}",
            "kind": "stale_copy",
            "language": "en",
            "space": "personal",
            "engrams": [
                {
                    "path": f"sample-{i}.md",
                    "title": "Sample",
                    "body": "The fee is 37 euro.",
                    "written": "2026-10-12",
                    "author": "owner",
                }
            ],
            "relations": [],
            "question": "What is the fee?",
            "today": "2026-12-13",
            "must_include": ["The fee is 37 euro."],
            "must_not_include": ["The fee is 38 euro."],
            "right_engrams": [f"sample-{i}.md"],
            "why": "A fictional test.",
        }
        for i in range(20)
    ]


def test_validate_preserves_scenarios(scenarios):
    """Broken inputs are reported rather than silently fixed or dropped."""
    original = copy.deepcopy(scenarios)
    assert headroom.validate(scenarios, {}) == []
    assert scenarios == original
    scenarios[2]["right_engrams"] = ["absent.md"]
    assert headroom.validate(scenarios, {}) == [
        "fiction-2: right engram does not exist"
    ]
    scenarios[2] = original[2]
    scenarios[1]["engrams"][0]["path"] = scenarios[0]["engrams"][0]["path"]
    assert "collides" in headroom.validate(scenarios, {})[0]


class FakeHook:
    """Supply exact fabricated verdicts and remember model-bound input."""

    _object = staticmethod(dream_openai._object)

    def __init__(self):
        self.calls = []

    async def _call(self, instruction, request, schema):
        self.calls.append(request)
        return {
            "answers": [
                {
                    "id": a["id"],
                    "criteria": [
                        {
                            "id": c["id"],
                            "satisfied": c["kind"] == "must_not_include"
                            or a["answer"] == "The fee is 37 euro.",
                            "reason": "Fake verdict.",
                        }
                        for c in request["criteria"]
                    ],
                }
                for a in request["answers"]
            ]
        }

    async def answer(self, request):
        self.calls.append(request)
        return "The fee is 37 euro."


async def test_calibration_and_per_fact_validation(scenarios, tmp_path):
    """Exactly ten answers of each class are checked and artifacts persist."""
    hook = FakeHook()
    check = await headroom.calibrate(scenarios, tmp_path, hook=hook)
    assert check == {
        "correct_passed": 10,
        "wrong_failed": 10,
        "vague_failed": 10,
        "passed": True,
    }
    assert len(hook.calls) == 10
    assert len(list((tmp_path / "calibration").glob("*/output.json"))) == 10

    async def broken(*args):
        return {"answers": [{"id": "1", "criteria": []}]}

    hook._call = broken
    with pytest.raises(ValueError, match="every fact"):
        await headroom.judge(
            scenarios[0],
            [{"id": "1", "answer": "anything"}],
            tmp_path / "broken",
            hook=hook,
        )


async def test_conditions_repeat_and_save_every_input(scenarios, tmp_path):
    """Fifteen answer calls per question keep labels out of the answer context."""
    scenario = scenarios[0]
    hit = {
        "kind": "engram",
        "space": "personal",
        "engram": "sample-0.md",
        "ref": "personal/sample-0.md",
        "passage": "The fee is 37 euro.",
    }
    contexts = {scenario["id"]: {condition: [hit] for condition in headroom.CONDITIONS}}
    hook = FakeHook()
    result = await headroom.answer_conditions([scenario], contexts, tmp_path, hook=hook)
    assert len(hook.calls) == 16
    assert {key: result[0][key] for key in headroom.CONDITIONS} == dict.fromkeys(
        headroom.CONDITIONS, 3
    )
    assert result[0]["headroom"] is False
    assert result[0]["right_in_first_five"] == {"personal/sample-0.md": True}
    inputs = list((tmp_path / "questions").glob("*/*/*/input.json"))
    assert len(inputs) == 15
    assert all(
        set(json.loads(path.read_text())) == {"question", "today", "passages"}
        for path in inputs
    )


async def test_calibration_failure_report(scenarios, tmp_path):
    """A permissive fake judge cannot pass calibration."""

    async def permissive(instruction, request, schema):
        return {
            "answers": [
                {
                    "id": a["id"],
                    "criteria": [
                        {"id": c["id"], "satisfied": True, "reason": "Always yes"}
                        for c in request["criteria"]
                    ],
                }
                for a in request["answers"]
            ]
        }

    hook = SimpleNamespace(_object=dream_openai._object, _call=permissive)
    check = await headroom.calibrate(scenarios, tmp_path, hook=hook)
    assert not check["passed"]
    assert check["wrong_failed"] == check["vague_failed"] == 0


async def test_real_recall_and_link_only_control(tmp_path, monkeypatch):
    """The controls exercise recall and leave complete engram rows unchanged."""
    from test_embedding import FakeEmbedder

    from reef import embedding
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.engrams import save_engram

    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().embedding, "url", "http://fake")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    owner, _ = await headroom.new_memory()
    async with transaction_scope():
        for path, body in (
            ("old.md", "The aquarium ticket price is 27 euro."),
            ("new.md", "The aquarium ticket price is 31 euro."),
        ):
            await save_engram(
                owner,
                "personal",
                path,
                body,
                title="Aquarium ticket",
                message="fixture",
            )
    await headroom.embed_memory(owner)
    scenario = {
        "id": "fiction",
        "kind": "stale_copy",
        "space": "personal",
        "question": "What is the aquarium ticket price?",
        "right_engrams": ["new.md"],
        "relations": [
            {"a": "old.md", "b": "new.md", "relation": "old_new", "newer": "b"}
        ],
    }
    result = await headroom.collect([scenario], owner, tmp_path)
    assert set(result["fiction"]) == set(headroom.CONDITIONS)
    assert result["fiction"]["before"]
    controlled = result["fiction"]["control_b"]
    new = next(i for i, hit in enumerate(controlled) if hit["engram"] == "new.md")
    old = next(i for i, hit in enumerate(controlled) if hit["engram"] == "old.md")
    assert new < old
    assert controlled[old]["replaced_by"]
    assert (
        result["fiction"]["oracle"][0]["passage"]
        == "The aquarium ticket price is 31 euro."
    )


async def test_query_embedding_fallback_stops_measurement(tmp_path, monkeypatch):
    """A service failure cannot be reported as a product-semantic result."""
    from reef import embedding

    async def unavailable(text):
        return None

    monkeypatch.setattr(embedding, "embed_question", unavailable)
    owner, _ = await headroom.new_memory()
    with pytest.raises(RuntimeError, match="query embedding failed"):
        await headroom.collect(
            [{"id": "fiction", "question": "How much is the aquarium ticket?"}],
            owner,
            tmp_path,
        )
    assert embedding.embed_question is unavailable


def test_scattered_status_links_are_separate():
    """Only the extra variant links a scattered status change."""
    pair = {"relation": "old_new"}
    assert headroom.link_eligible(pair, "stale_copy", False)
    assert not headroom.link_eligible(pair, "scattered", False)
    assert headroom.link_eligible(pair, "scattered", True)
    assert not headroom.link_eligible(pair, "crowding", True)
    assert headroom.link_eligible({"relation": "duplicate"}, "crowding", False)
    assert not headroom.link_eligible({"relation": "related"}, "scattered", True)


async def test_reuse_requires_unchanged_world(tmp_path):
    """An A1-only memory can be reused, but extra content stops the reuse."""
    from reef.db import transaction_scope
    from reef.engrams import save_engram

    owner, member = await headroom.new_memory()
    async with transaction_scope():
        await save_engram(
            owner, "personal", "sample.md", "A fact.", title="Sample", message="fixture"
        )
    exported = {
        "digest": "fiction",
        "spaces": [
            {
                "alias": "personal",
                "engrams": [
                    {
                        "path": "sample.md",
                        "title": "Sample",
                        "body": "A fact.",
                        "tags": [],
                    }
                ],
            }
        ],
    }
    headroom.write(tmp_path / "protocol.json", {"world_digest": "fiction"})
    headroom.write(
        tmp_path / "fixture.json",
        {
            "owner": str(owner.person_id),
            "email": owner.email,
            "member": str(member.person_id),
        },
    )
    assert await headroom.reuse_world(tmp_path, exported) == (owner, member)
    async with transaction_scope():
        await save_engram(
            owner, "personal", "extra.md", "Another fact.", message="fixture"
        )
    with pytest.raises(headroom.MeasurementStopped, match="changed or additional"):
        await headroom.reuse_world(tmp_path, exported)
