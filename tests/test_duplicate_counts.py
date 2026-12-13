"""Counts use stored vectors and respect space and person boundaries."""

import json
import math
import sys
from pathlib import Path

import pytest
from conftest import caller_for

from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import save_engram
from reef.models import EngramEmbedding

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import duplicate_counts


async def store(
    principal,
    path,
    *,
    space="personal",
    title="A title",
    body="A body",
    vector=None,
    model=None,
):
    """Store a fictional engram and optional pre-existing whole vector.

    :returns: the created engram
    """
    await arm(principal)
    engram = await save_engram(
        principal, space, path, body, title=title, message="fixture"
    )
    if vector is not None:
        await EngramEmbedding.raw(
            "INSERT INTO engram_embeddings "
            "(id, engram_id, model_id, dims, content_hash, embedding) "
            "VALUES (gen_random_uuid(), {}, {}, {}, 'fixture', {}::vector)",
            engram.id,
            model or get_settings().embedding.model,
            len(vector),
            json.dumps(vector),
        )
    return engram


@pytest.mark.parametrize(
    "similarity,band",
    [
        (0.97, "at_least_095"),
        (0.925, "090_to_095"),
        (0.875, "085_to_090"),
        (0.825, "080_to_085"),
        (0.2, "below_080"),
    ],
)
async def test_exact_cosine_bands_and_normalization(household, similarity, band):
    """Every engram counts once; title and body categories do not conflate."""
    principal = caller_for(household["wouter"]).principal
    async with transaction_scope():
        await store(
            principal, "a.md", title=" TITLE   A ", body="One  two", vector=[1, 0]
        )
        await store(
            principal,
            "b.md",
            title="title a",
            body="One\ntwo",
            vector=[similarity, math.sqrt(1 - similarity**2)],
        )
        result = await duplicate_counts.count(principal)
    assert result["engrams"] == 2
    for kind in ("all", "same_title", "exact_body"):
        assert result["personal"][kind][band] == 2
        assert result["personal"][kind]["pairs"] == 1
        assert result["personal"][kind]["missing_vectors"] == 0
        assert (
            sum(result["personal"][kind][key] for key in duplicate_counts._BANDS) == 2
        )


async def test_missing_vectors_singletons_and_other_spaces(household):
    """A different space or private owner cannot supply a nearest neighbour."""
    owner = caller_for(household["wouter"]).principal
    member = caller_for(household["partner"]).principal
    async with transaction_scope():
        await store(owner, "a.md", vector=[1, 0])
        await store(owner, "missing.md")
        await store(owner, "wrong-model.md", vector=[1, 0], model="another-model")
        await store(owner, "shared.md", space="household", vector=[1, 0])
        await store(member, "private.md", vector=[1, 0])
        counts = await duplicate_counts.count(owner)
    assert counts["engrams"] == 4
    assert counts["spaces"] == 2
    assert counts["personal"]["all"]["no_comparable_neighbour"] == 3
    assert counts["personal"]["all"]["missing_vectors"] == 2
    assert counts["shared"]["all"]["no_comparable_neighbour"] == 1
    assert counts["personal"]["exact_body"]["pairs"] == 3


async def test_zero_vector_is_not_high_similarity(household):
    """Undefined cosine must not sort above every finite similarity."""
    principal = caller_for(household["wouter"]).principal
    async with transaction_scope():
        await store(principal, "zero.md", vector=[0, 0])
        await store(principal, "other.md", vector=[1, 0])
        counts = await duplicate_counts.count(principal)
    for kind in ("all", "same_title", "exact_body"):
        assert counts["personal"][kind]["no_comparable_neighbour"] == 2
        assert counts["personal"][kind]["at_least_095"] == 0
        assert counts["personal"][kind]["missing_vectors"] == 0


async def test_lengths_headings_and_numeric_output(household):
    """Strict length cutoffs, fenced headings and trailing newlines are counted."""
    principal = caller_for(household["wouter"]).principal
    async with transaction_scope():
        for size in (1500, 1501, 6000, 6001, 20000, 20001):
            await store(principal, f"length-{size}.md", body="x" * size)
        await store(
            principal,
            "headings.md",
            body="\n".join(f"## Part {n}\ntext" for n in range(5)),
        )
        await store(
            principal, "code.md", body="```\n" + "## Not a heading\n" * 5 + "```\n"
        )
        await store(principal, "lines80.md", body="line\n" * 80)
        await store(principal, "lines81.md", body="line\n" * 81)
        await store(principal, "lines81-cr.md", body="line\r" * 81)
        await store(principal, "lines81-crlf.md", body="line\r\n" * 81)
    counts = json.loads(await duplicate_counts.run(["--email", principal.email]))
    personal = counts["personal"]
    assert [
        personal[key]
        for key in (
            "over_1500_chars",
            "over_6000_chars",
            "over_20000_chars",
            "over_80_lines",
            "at_least_5_h2",
        )
    ] == [5, 3, 1, 3, 1]

    def numeric(value):
        assert isinstance(value, dict)
        for child in value.values():
            if isinstance(child, dict):
                numeric(child)
            else:
                assert type(child) is int

    numeric(counts)
