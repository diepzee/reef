"""Bounded recall payloads, privacy and ranking checks on fictional engrams."""

import copy
from uuid import uuid4

import pytest

from reef import recall_variants as variants
from reef import sections
from reef.indexfields import summary


def fixture_body(size=40000):
    """Build distinct general sections without using evaluation questions.

    :param size: approximate fictional body size
    :returns: body with many relevant sections
    """
    return "\n\n".join(
        f"## Route {i}\n\n" + f"Route {i} costs {i + 11} euro. " * 70 for i in range(30)
    )[:size]


def payloads(bodies):
    """Make ordered authorized rows for the pure shaping check.

    :param bodies: synthetic bodies
    :returns: payloads, source rows and body rows
    """
    ids = [uuid4() for _ in bodies]
    return (
        [
            {
                "kind": "page",
                "space": "personal",
                "path": f"item-{i}.md",
                "passage": body[:1500],
            }
            for i, body in enumerate(bodies)
        ],
        [{"id": identifier} for identifier in ids],
        [
            {"id": identifier, "title": "Routes", "description": "", "body": body}
            for identifier, body in zip(ids, bodies, strict=True)
        ],
    )


@pytest.mark.parametrize("size", [6000, 20000, 40000])
@pytest.mark.parametrize("choice", ["V1", "V2", "V3"])
def test_long_payloads_are_bounded_and_files_unchanged(size, choice):
    """Even huge bodies stay partial in recall; files retain their passage."""
    hits, rows, texts = payloads([fixture_body(size) for _ in range(5)])
    file_hit = {
        "kind": "file",
        "space": "personal",
        "key": "manual",
        "page": 2,
        "passage": "A stored page.",
    }
    hits.append(copy.deepcopy(file_hit))
    rows.append({"id": uuid4()})
    original = copy.deepcopy(hits)
    with variants.evaluation_variant(choice):
        result = variants.enrich(hits, rows, texts, {}, "Route costs")
    assert result[-1] == file_hit
    assert [h["passage"] for h in result] == [h["passage"] for h in original]
    extras = [p for h in result for p in h.get("additional_passages", [])]
    assert sum(map(len, extras)) <= 7500
    assert all(len(p) <= 1500 for p in extras)
    assert all(len(h.get("additional_passages", [])) <= 2 for h in result)
    assert all(
        text["body"] not in h["passage"] for h, text in zip(result, texts, strict=False)
    )
    if choice in {"V2", "V3"}:
        assert all(
            h["passage_is_partial"] and h["engram_chars"] == size for h in result[:-1]
        )
        assert result[0]["read_more"] == {
            "tool": "open",
            "arguments": {"refs": ["personal/item-0.md"]},
        }
    else:
        assert "read_more" not in result[0]


def test_fifty_results_leave_no_room_for_extras():
    """The absolute budget includes every original passage and every file."""
    hits, rows, texts = payloads([fixture_body(6000)] * 50)
    with variants.evaluation_variant("V1"):
        result = variants.enrich(hits, rows, texts, {}, "Route")
    assert sum(len(h["passage"]) for h in result) == 75000
    assert all("additional_passages" not in h for h in result)


def test_short_and_baseline_keep_one_passage():
    """The default payload is unchanged and short bodies get no extra sections."""
    for choice in ("before", "V1", "V2", "V3"):
        hits, rows, texts = payloads(["## Price\n\nThe fee is 37 euro."])
        original = copy.deepcopy(hits)
        with variants.evaluation_variant(choice):
            result = variants.enrich(hits, rows, texts, {}, "fee")
        assert "additional_passages" not in result[0]
        if choice in {"before", "V1"}:
            assert result == original
        else:
            assert result[0]["passage_is_partial"] is False
            assert "read_more" not in result[0]
    assert variants.variant.get() == "before"


def test_existing_semantic_anchor_order_and_containment():
    """Existing anchors drive selection; already supplied text is skipped."""
    body = fixture_body(10000)
    pieces = [
        p for p in sections.split("Routes", summary(body), body) if p.anchor is not None
    ]
    hits, rows, texts = payloads([body])
    hits[0]["passage"] = pieces[0].text[:1500]
    nearest = {
        rows[0]["id"]: [None, pieces[0].anchor, pieces[2].anchor, pieces[1].anchor]
    }
    with variants.evaluation_variant("V1"):
        result = variants.enrich(hits, rows, texts, nearest, "unmatched words")
    assert result[0]["additional_passages"] == [
        pieces[2].text[:1500],
        pieces[1].text[:1500],
    ]


async def test_all_variants_keep_offline_benchmark_ranking():
    """Compare exact recall refs on every committed offline benchmark question."""
    from pathlib import Path

    import dream_headroom
    import evalkit

    from reef.methods import Caller
    from reef.methods.find import recall

    fixture = evalkit.EvalSet.from_json(
        (Path(__file__).parent / "fixtures/longmemeval_slice.json").read_text()
    )
    owner, _ = await dream_headroom.new_memory()
    await evalkit.seed_engrams(owner, fixture.pages)
    caller = Caller(owner, "system", "variant-test")
    for question in fixture.questions:
        results = []
        for choice in ("before", "V1", "V2", "V3"):
            with variants.evaluation_variant(choice):
                results.append(
                    await recall(caller, "Ranking regression check", question.text)
                )
        assert all(
            [h["ref"] for h in result] == [h["ref"] for h in results[0]]
            for result in results
        )
    print("24 offline questions: identical ranked refs in before/V1/V2/V3")


async def test_variant_passages_respect_space_and_reader(monkeypatch):
    """Extra sections and open hints never escape the searched readable space."""
    import dream_headroom
    from test_embedding import FakeEmbedder

    from reef import embedding
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.engrams import save_engram
    from reef.methods import Caller
    from reef.methods.find import recall

    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().embedding, "url", "http://fake")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    owner, _ = await dream_headroom.new_memory()
    other, _ = await dream_headroom.new_memory()
    async with transaction_scope():
        await save_engram(
            owner,
            "personal",
            "routes.md",
            fixture_body(40000),
            title="Personal routes",
            message="fixture",
        )
        await save_engram(
            owner,
            "gezin",
            "routes.md",
            fixture_body(20000)
            .replace("Route", "Journey")
            .replace("costs", "takes")
            .replace("euro", "minutes"),
            title="Shared journeys",
            message="fixture",
        )
        await save_engram(
            other,
            "personal",
            "routes.md",
            "NEVER_VISIBLE_TO_OWNER\n" + fixture_body(6000),
            title="Other routes",
            message="fixture",
        )
    await dream_headroom.embed_memory(owner)
    await dream_headroom.embed_memory(other)
    rankings = []
    for choice in ("before", "V1", "V2", "V3"):
        with variants.evaluation_variant(choice):
            hits = await recall(
                Caller(owner, "system", "variant-test"),
                "Read routes",
                "Route costs",
                space="gezin",
            )
        assert hits
        assert all(hit["space"] == "gezin" for hit in hits)
        assert "NEVER_VISIBLE_TO_OWNER" not in str(hits)
        rankings.append([hit["ref"] for hit in hits])
    assert all(r == rankings[0] for r in rankings)
