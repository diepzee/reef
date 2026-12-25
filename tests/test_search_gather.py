"""One search, unchanged ordinary results, bounded eligible overview extras."""

from uuid import UUID, uuid4

import pytest
from conftest import caller_for, save_as
from test_search_lift import matches, reranker, service

from reef import embedding, links, search, usage
from reef.access import arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.models import Engram, GatherProvenance, Link

assert matches and reranker and service


async def mark(me, row, sources):
    """Store a fictional generated version to isolate read-path behaviour."""
    async with transaction_scope():
        await arm(me)
        await GatherProvenance(
            engram_id=row.id,
            version=row.version,
            revision_id=uuid4(),
            space_id=row.space_id,
            topic="fixture",
            evidence={
                "version": row.version,
                "date": "2027-01-01",
                "sources": [{"id": str(s.id), "version": s.version} for s in sources],
            },
        ).save()


@pytest.mark.parametrize("lifts", [False, True])
@pytest.mark.parametrize("route", ["words", "hybrid", "rerank"])
async def test_ordinary_recall_exact_with_one_embedding_and_rerank(
    matches, household, service, reranker, monkeypatch, route, lifts
):
    """Generated candidates cannot displace baseline hits at any ranking stage."""
    me, rows = matches
    monkeypatch.setattr(get_settings().search, "priming", lifts)
    monkeypatch.setattr(get_settings().search, "spreading", lifts)
    options = {
        "space": "personal",
        "limit": 5,
        "passages": True,
        "recall": True,
        "log": True,
        "semantic": route != "words",
        "rerank": route == "rerank",
        "earlier": [[rows[5].id]],
    }
    before = await search.search_engrams(me, "car", **options)
    generated = await save_as(
        caller_for(household["wouter"]),
        "personal",
        "overview.md",
        "car " * 650 + "grain0",
        title="car",
    )
    await mark(me, generated, rows[:3])
    async with transaction_scope():
        await embedding.embed_engram(me, generated.id, service)
    calls = []
    original = reranker.score

    async def counted(query, documents):
        """Count the one batch without changing independent document scores."""
        calls.append(len(documents))
        return await original(query, documents)

    monkeypatch.setattr(reranker, "score", counted)
    sql_statements = []
    execute = DB.run_querystring

    async def record(engine, querystring, in_pool=True):
        """Count the full recall statement budget including identity checks."""
        sql, _ = querystring.compile_string(engine_type=DB.engine_type)
        sql_statements.append(sql)
        return await execute(querystring, in_pool=in_pool)

    monkeypatch.setattr(type(DB), "run_querystring", record)
    embedded = service.calls
    after = await search.search_engrams(me, "car", **options)
    print(
        f"gather recall {route} lifts={lifts}: {len(sql_statements)} statements, {service.calls - embedded} embeddings, {len(calls)} reranks"
    )
    assert [h for h in after if not h.get("dreaming")] == before
    extra = [h for h in after if h.get("dreaming")]
    assert len(extra) == 1
    assert len(extra[0]["passage"]) <= 1500
    assert extra[0]["passage_is_partial"]
    assert service.calls - embedded <= 1
    assert len(calls) == (1 if route == "rerank" else 0)
    scoped = await search.search_engrams(me, "car", space="household", recall=True)
    assert not any(h.get("dreaming") for h in scoped)


async def test_extra_requires_a_place_in_normal_first_five(matches, household):
    """An existing current overview alone is not a reason to append it."""
    me, rows = matches
    generated = await save_as(
        caller_for(household["wouter"]),
        "personal",
        "overview.md",
        "An unrelated account about a fictional orchard.",
    )
    await mark(me, generated, rows[:3])
    hits = await search.search_engrams(
        me, "car", "personal", recall=True, semantic=False, rerank=False
    )
    assert not any(h.get("dreaming") for h in hits)


@pytest.mark.parametrize("spreading", [False, True])
async def test_no_overview_statement_boundary(matches, monkeypatch, spreading):
    """A false probe adds exactly one statement; the neighbourhood stays original."""
    me, _ = matches
    monkeypatch.setattr(get_settings().search, "spreading", spreading)
    monkeypatch.setattr(get_settings().search, "priming", spreading)
    captured = []
    original = DB.run_querystring

    async def record(engine, querystring, in_pool=True):
        """Capture SQL without credentials or result content."""
        sql, args = querystring.compile_string(engine_type=DB.engine_type)
        captured.append((sql, args))
        return await original(querystring, in_pool=in_pool)

    monkeypatch.setattr(type(DB), "run_querystring", record)
    await search.search_engrams(me, "car", "personal", semantic=False, rerank=False)
    with_probe = list(captured)
    captured.clear()

    async def absent(spaces):
        """Model main's lack of a gather probe while retaining its pipeline."""
        return False

    monkeypatch.setattr(search, "gather_exists", absent)
    await search.search_engrams(me, "car", "personal", semantic=False, rerank=False)
    probes = [
        s
        for s in with_probe
        if "SELECT EXISTS (SELECT 1 FROM gather_provenance" in s[0]
    ]
    assert len(probes) == 1
    assert [s for s in with_probe if s not in probes] == captured
    neighbourhood = [s for s in captured if "WITH seeds AS" in s[0]]
    assert len(neighbourhood) == int(spreading)
    if spreading:
        assert neighbourhood[0][0] == links._NEIGHBOURHOOD_SQL.replace("{}", "$1")


async def test_other_readable_space_generated_edges_cannot_fill_cap(
    matches, household, monkeypatch
):
    """An overview elsewhere cannot consume the searched space's edge budget."""
    me, rows = matches
    monkeypatch.setattr(get_settings().search, "spreading", True)
    async with transaction_scope():
        await arm(me)
        await Link(
            id=UUID(int=2**128 - 1),
            from_engram_id=rows[0].id,
            to_engram_id=rows[5].id,
            kind="references",
            source="author",
            author_id=me.person_id,
        ).save()
    options = {
        "space": "personal",
        "semantic": False,
        "rerank": False,
        "log": True,
        "passages": True,
        "recall": True,
    }
    baseline = await search.search_engrams(me, "car", **options)
    generated = await save_as(
        caller_for(household["wouter"]),
        "household",
        "overview.md",
        "An account unrelated to the search.",
    )
    await mark(me, generated, [])
    async with transaction_scope():
        await arm(me)
        fillers = [
            Engram(
                space_id=generated.space_id,
                path=f"filler-{i}.md",
                title="Filler",
                body="Other material",
            )
            for i in range(2001)
        ]
        await Engram.insert(*fillers)
        edges = [
            Link(
                id=UUID(int=i + 1),
                from_engram_id=rows[0].id if i == 0 else generated.id,
                to_engram_id=generated.id if i == 0 else r.id,
                kind="references",
                source="author",
                author_id=me.person_id,
            )
            for i, r in enumerate([rows[0], *fillers])
        ]
        await Link.insert(*edges)
        # Prove this fixture exceeds the unfiltered cap and loses the ordinary edge.
        unfiltered, _ = await links.neighbourhood([rows[0].id])
        filtered, _ = await links.neighbourhood([rows[0].id], exclude_generated=True)
        assert rows[5].id not in unfiltered.get(rows[0].id, [])
        assert rows[5].id in filtered[rows[0].id]
    assert await search.search_engrams(me, "car", **options) == baseline


@pytest.mark.parametrize("activation", [False, True])
async def test_activation_lift_survives_paired_overview_search(
    matches, household, monkeypatch, activation
):
    """Both populations retain main's activation switch and the caller override."""
    me, rows = matches
    monkeypatch.setattr(get_settings().search, "activation", True)
    monkeypatch.setattr(get_settings().search, "priming", True)
    monkeypatch.setattr(get_settings().search, "spreading", False)
    calls = []

    async def activated(principal, ids, kind="engram"):
        calls.append(ids)
        return {rows[5].id: 1.0} if kind == "engram" else {}

    monkeypatch.setattr(usage, "current_activations", activated)
    options = {
        "space": "personal",
        "limit": 5,
        "recall": True,
        "semantic": False,
        "rerank": False,
        "activation": activation,
        "earlier": [],
    }
    before = await search.search_engrams(me, "car", **options)
    assert bool(calls) is activation
    generated = await save_as(
        caller_for(household["wouter"]),
        "personal",
        "overview.md",
        "car " * 650,
        title="car",
    )
    await mark(me, generated, rows[:3])
    calls.clear()
    after = await search.search_engrams(me, "car", **options)
    assert [h for h in after if not h.get("dreaming")] == before
    assert bool(calls) is activation
