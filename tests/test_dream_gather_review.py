"""Independent topics, audited quotes, real row security and read boundaries."""

import json
from copy import deepcopy
from datetime import UTC, date, datetime
from io import BytesIO
from types import SimpleNamespace
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from conftest import _login, caller_for, save_as
from test_dream_gather import (
    FakeModel,
    add_topic,
    overview,
    run,
    seed_vectors,
    setup,
    switches,
)

from reef import dream_gather_job, gather_provenance, search, sections
from reef.access import arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.dream_gather import (
    MEMBER_OVERLAP,
    Candidate,
    build_request,
    candidates,
    coalesce,
    overlap,
    render,
)
from reef.dream_gather_job import run_space
from reef.dreams import DreamReader, DreamRefused, undo_actions
from reef.export import build_full_dump, build_json_export, build_markdown_archive
from reef.gather_provenance import STALE_NOTICE, machine, markings
from reef.methods import connector, find
from reef.models import Dream, Engram, EngramEmbedding, GatherProvenance, Revision
from reef.spaces import outside_model_settings

# Reuse the fake-only settings fixture without changing product defaults.
assert switches


@pytest.mark.parametrize("mode", ["invalid", "decline", "source_changed"])
async def test_topic_outcomes_are_independent(world, mode):
    """One rejected topic does not roll back or release another topic's claim."""
    caller, _ = await setup(world)
    await add_topic(caller, "Pinewood", (0, 1, 0))

    class FirstRejected(FakeModel):
        async def gather(self, request):
            """Break only the first proposal, after its source snapshot."""
            output = await super().gather(request)
            if self.usage.requests == 1:
                if mode == "invalid":
                    output["statements"][0]["evidence"][0]["quote"] = "short"
                elif mode == "decline":
                    output["statements"] = output["statements"][:2]
                else:
                    source = request["sources"][0]
                    await save_as(
                        caller, "personal", source["path"], source["body"] + " Updated."
                    )
            return output

    result = await run_space(caller.principal, "personal", model_factory=FirstRejected)
    assert result["status"] == "applied", result
    assert [t["outcome"] for t in result["topics"]] == [
        "declined" if mode == "decline" else "dropped",
        "written",
    ]
    async with transaction_scope():
        await arm(caller.principal)
        journal = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert len(journal.attempted_versions) == 2
        assert all(
            "completed:" + claim in journal.refusals
            for claim in journal.attempted_versions
        )
        assert await GatherProvenance.count() == 1
    if mode != "source_changed":
        calls = FakeModel.calls
        assert (await run(caller))["reason_code"] == "no_candidates"
        assert FakeModel.calls == calls


async def test_consent_withdrawn_after_request(world):
    """Withdrawal prevents the additional checker request and every write."""
    caller, _ = await setup(world)

    class Withdraws(FakeModel):
        async def gather(self, request):
            """Withdraw consent while the writer is planning."""
            output = await super().gather(request)
            async with transaction_scope():
                await outside_model_settings(caller.principal, "personal", False)
            return output

    result = await run_space(caller.principal, "personal", model_factory=Withdraws)
    assert result["status"] == "refused"
    assert result["reason_code"] == "model_consent_changed"
    async with transaction_scope():
        await arm(caller.principal)
        assert await GatherProvenance.count() == 0


async def test_undo_after_person_edit_and_deleted_topic_suppression(world):
    """Undo leaves a person's edit intact; deleted topics stay suppressed."""
    caller, sources = await setup(world)
    result = await run(caller)
    generated = await overview(caller)
    edited = await save_as(
        caller, "personal", generated.path, "My own account, with my own wording."
    )
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert any(a["outcome"] != "undone" for a in undone["actions"])
    async with transaction_scope():
        await arm(caller.principal)
        current = await Engram.objects().get(Engram.id == generated.id)
        assert (current.body, current.version) == (edited.body, edited.version)
        await Engram.delete().where(Engram.id == generated.id)
    await save_as(caller, "personal", sources[0].path, sources[0].body + " Changed.")
    async with transaction_scope():
        await arm(caller.principal)
        current = await Engram.objects().get(Engram.id == sources[0].id)
    await seed_vectors(caller, [current])
    calls = FakeModel.calls
    result = await run(caller)
    assert result["candidate_skips"]["suppressed_topic"] >= 1
    assert FakeModel.calls == calls


async def test_other_jobs_never_read_generated_history(world, monkeypatch):
    """The time reader excludes current and formerly generated engrams."""
    monkeypatch.setattr(get_settings().dream, "time", True)
    caller, sources = await setup(world)
    await run(caller)
    generated = await overview(caller)
    for edit in (False, True):
        if edit:
            await save_as(
                caller, "personal", generated.path, "A person's own edited overview."
            )
        async with transaction_scope():
            rows = await DreamReader(caller.principal, "personal").read()
        assert {r.id for r in rows} == {s.id for s in sources}


async def test_real_provenance_rls_and_shared_skip(world):
    """A shared membership never grants access to the owner's private proof."""
    caller, _ = await setup(world)
    await run(caller)
    generated = await overview(caller)
    other = caller_for(world[1])
    # Both people already belong to team; the check uses ids, not own-space aliases.
    async with transaction_scope():
        await arm(other.principal)
        assert not await GatherProvenance.exists().where(
            GatherProvenance.engram_id == generated.id
        )
        assert not await Engram.exists().where(Engram.id == generated.id)
    with pytest.raises(Exception, match="row-level security"):
        async with transaction_scope():
            await arm(other.principal)
            await GatherProvenance(
                engram_id=uuid4(),
                version=1,
                revision_id=uuid4(),
                space_id=generated.space_id,
                topic="foreign",
                evidence={},
            ).save()
    async with transaction_scope():
        await outside_model_settings(caller.principal, "team", True)
    result = await run_space(caller.principal, "team", model_factory=FakeModel)
    assert result["candidate_skips"]["shared_space"] == 1
    assert FakeModel.calls == 1


async def test_missing_revision_is_counted(world):
    """Imported text without a revision is skipped, never dereferenced as None."""
    caller, sources = await setup(world)
    async with transaction_scope():
        await arm(caller.principal)
        await Revision.delete().where(Revision.engram_id == sources[0].id)
    result = await run(caller)
    assert result["candidate_skips"]["missing_revision"] == 1
    assert result["status"] == "applied" and FakeModel.calls == 0


def proposal():
    """Return three independent fictional source quotes and their proposal."""
    rows = [
        SimpleNamespace(
            id=uuid4(),
            version=1,
            path=f"source-{i}.md",
            title="Unrelated title",
            body=f"The fictional garden has exactly {i + 20} numbered beds.",
        )
        for i in range(3)
    ]
    output = {
        "gather": True,
        "title": "Garden",
        "statements": [
            {"text": r.body, "evidence": [{"source": r.path, "quote": r.body}]}
            for r in rows
        ],
    }
    return rows, output


@pytest.mark.parametrize(
    "damage,code",
    [
        ("quote", "gather_quote"),
        ("control", "gather_output"),
        ("markup", "gather_output"),
        ("length", "gather_output"),
        ("url", "gather_url"),
    ],
)
def test_output_boundaries(damage, code):
    """Short quotes, hidden controls, markup, huge claims and new URLs fail."""
    rows, output = proposal()
    first = output["statements"][0]
    if damage == "quote":
        first["evidence"][0]["quote"] = "garden"
    else:
        first["text"] = {
            "control": "A hidden\u200bcontrol",
            "markup": "An [invented] link",
            "length": "x" * 501,
            "url": "Read https://invented.example/claim",
        }[damage]
    with pytest.raises(DreamRefused, match=code):
        render(output, rows)


def test_whitespace_quotes_total_cap_and_request_content():
    """Whitespace normalisation is allowed; metadata is never source content."""
    rows, output = proposal()
    output["statements"][0]["evidence"][0]["quote"] = rows[0].body.replace(" ", "  \n")
    assert render(output, rows)
    request = build_request(Candidate("opaque", tuple(rows)), date(2027, 1, 1))
    assert all(set(s) == {"path", "title", "body"} for s in request["sources"])
    large = deepcopy(output)
    large["statements"] = [deepcopy(output["statements"][i % 3]) for i in range(20)]
    for item in large["statements"]:
        item["text"] = "A" * 490
    with pytest.raises(DreamRefused, match="gather_output_size"):
        render(large, rows)


async def test_audit_and_freshness_without_body_reads(world, monkeypatch):
    """Every stored statement has exact quote/version evidence; reads need no bodies."""
    caller, sources = await setup(world)
    await run(caller)
    generated = await overview(caller)
    proof = machine(generated)
    assert len(proof["statements"]) == 3
    assert all(
        e["source_version"] == 1 and len(e["quote"]) >= 20
        for s in proof["statements"]
        for e in s["evidence"]
    )
    recorded = []
    original = DB.run_querystring

    async def record(engine, querystring, in_pool=True):
        """Capture SQL without changing the product read."""
        sql, _ = querystring.compile_string(engine_type=DB.engine_type)
        recorded.append(sql)
        return await original(querystring, in_pool=in_pool)

    monkeypatch.setattr(type(DB), "run_querystring", record)
    async with transaction_scope():
        await arm(caller.principal)
        marked = await markings([generated], {generated.space_id: "personal"})
    assert not marked[generated.id]["out_of_date"]
    assert not any('"body"' in sql for sql in recorded)
    assert {e["source_id"] for s in proof["statements"] for e in s["evidence"]} == {
        str(s.id) for s in sources
    }


async def test_all_stale_text_paths(world, api):
    """Assistant paths withhold stale claims; human exports and web show a notice."""
    caller, sources = await setup(world)
    await run(caller)
    generated = await overview(caller)
    await save_as(
        caller, "personal", sources[0].path, "Marigold has a budget of 880 euro."
    )
    ref = f"personal/{generated.path}"
    historical = await find.open(
        caller, reason="history", refs=[ref], as_of=datetime.now(UTC).isoformat()
    )
    assert "650 euro" in historical[0]["body"]
    assert "not current evidence" in historical[0]["notice"]
    recent = await find.catch_up(caller, reason="check")
    assert generated.path not in json.dumps(recent, default=str)
    for result in (
        await find.open(caller, reason="check", refs=[ref]),
        await connector.fetch(caller, reason="check", id=f"engram:{ref}"),
        await find.brief(caller, reason="check", topic="Marigold", space="personal"),
        await find.load_index(caller, reason="check"),
    ):
        text = json.dumps(result, default=str)
        assert "650 euro" not in text
        assert "out_of_date" in text or "out of date" in text
    async with transaction_scope():
        exported = (await build_json_export(caller.principal, "personal")).decode()
    assert (
        "650 euro" in exported
        and "out_of_date" in exported
        and STALE_NOTICE in exported
    )
    for exporter in (build_markdown_archive, build_full_dump):
        async with transaction_scope():
            archive = await exporter(caller.principal)
        with ZipFile(BytesIO(archive)) as zipped:
            entries = [
                zipped.read(n).decode()
                for n in zipped.namelist()
                if n.endswith(".md") and generated.path in n
            ]
        assert entries and all("out of date" in e and "650 euro" in e for e in entries)
    _login(api, world[0])
    response = await api.get(f"/api/engrams/personal/{generated.path}")
    assert response.status_code == 200, response.text
    assert response.json()["dreaming"]["out_of_date"]


def test_coalescing_reaches_a_fixed_point():
    """Unions cannot leave a pair that the same overlap rule would merge again."""
    ids = [uuid4() for _ in range(9)]
    result = coalesce([set(ids[:5]), set(ids[1:6]), set(ids[2:7]), set(ids[3:8])])
    assert all(
        overlap(a, b) < MEMBER_OVERLAP
        for i, a in enumerate(result)
        for b in result[i + 1 :]
    )


@pytest.mark.parametrize(
    "path", ["open", "brief", "catch_up", "fetch", "index", "export"]
)
async def test_empty_provenance_cost_is_one_probe_at_most(world, monkeypatch, path):
    """Ordinary read paths retain their statements apart from one existence check."""
    caller, sources = await setup(world)
    captured = []
    original = DB.run_querystring

    async def record(engine, querystring, in_pool=True):
        """Record only statement structure for a local fixture."""
        sql, _ = querystring.compile_string(engine_type=DB.engine_type)
        captured.append(sql)
        return await original(querystring, in_pool=in_pool)

    async def read():
        """Exercise the normal public entry point and transaction boundary."""
        if path == "open":
            return await find.open(
                caller, reason="check", refs=[f"personal/{s.path}" for s in sources]
            )
        if path == "brief":
            return await find.brief(
                caller, reason="check", topic="Marigold", space="personal"
            )
        if path == "catch_up":
            return await find.catch_up(caller, reason="check")
        if path == "fetch":
            return await connector.fetch(
                caller, reason="check", id=f"engram:personal/{sources[0].path}"
            )
        if path == "index":
            return await find.load_index(caller, reason="check")
        async with transaction_scope():
            return await build_json_export(caller.principal, "personal")

    monkeypatch.setattr(type(DB), "run_querystring", record)
    await read()
    first = list(captured)
    captured.clear()

    async def absent(spaces):
        """Skip only the probe, modelling main's absence of provenance."""
        return False

    monkeypatch.setattr(gather_provenance, "exists", absent)
    monkeypatch.setattr(search, "gather_exists", absent)
    await read()
    probes = [s for s in first if "SELECT EXISTS (SELECT 1 FROM gather_provenance" in s]
    assert len(probes) <= 1
    assert [s for s in first if s not in probes] == captured


@pytest.mark.parametrize("value", [None, [], {}, 42])
def test_invalid_source_shape_is_a_topic_refusal(value):
    """Malformed structured output drops one topic instead of failing the run."""
    rows, output = proposal()
    output["statements"][0]["evidence"][0]["source"] = value
    with pytest.raises(DreamRefused, match="gather_source"):
        render(output, rows)


async def test_default_cap_allows_ten_sources(world):
    """The unchanged default gather budget can create a ten-source overview."""
    caller, original = await setup(world)
    extra = [
        await save_as(
            caller,
            "personal",
            f"extra-{i}.md",
            f"Marigold has a numbered storage cabinet {i}.",
            title="Supplies",
        )
        for i in range(7)
    ]
    await seed_vectors(caller, extra)
    result = await run(caller)
    assert result["candidate_skips"]["written"] == 1, result
    proof = machine(await overview(caller))
    assert len(proof["sources"]) == len(original + extra) == 10
    calls = FakeModel.calls
    assert (await run(caller))["reason_code"] == "no_candidates"
    assert FakeModel.calls == calls


async def test_over_budget_topic_does_not_stop_smaller_topic(world, monkeypatch):
    """A first over-budget group stays eligible while a later affordable one runs."""
    caller, small = await setup(world)
    large = await add_topic(caller, "Pinewood", (0, 1, 0))
    large += [
        await save_as(
            caller,
            "personal",
            f"pine-extra-{i}.md",
            f"Pinewood has a numbered storage cabinet {i}.",
        )
        for i in range(7)
    ]

    async def fixed(*args):
        """Fix ordering only to exercise the loop's cap branch."""
        return [Candidate("large", tuple(large)), Candidate("small", tuple(small))], {}

    monkeypatch.setattr(dream_gather_job, "candidates", fixed)
    monkeypatch.setattr(get_settings().dream, "gather_small_cap", 4)
    result = await run(caller)
    assert result["candidate_skips"]["action_or_request_cap"] == 1
    assert result["candidate_skips"]["written"] == 1
    async with transaction_scope():
        await arm(caller.principal)
        journal = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert len(journal.attempted_versions) == 1
        assert "small" in journal.attempted_versions[0]


async def test_no_work_has_no_header(world):
    """A consenting empty space does not accumulate empty dream journals."""
    caller = caller_for(world[0])
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)
    assert (await run(caller))["reason_code"] == "no_candidates"
    async with transaction_scope():
        await arm(caller.principal)
        assert await Dream.count() == 0


async def test_stale_plain_search_never_inserts_unmatched_sources(world):
    """A stale summary can move only inside the already-matching result list."""
    caller, sources = await setup(world)
    await run(caller)
    generated = await overview(caller)
    await save_as(caller, "personal", sources[0].path, sources[0].body + " Updated.")
    hits = await search.search_engrams(
        caller.principal, "overview", "personal", semantic=False, rerank=False
    )
    assert [h["path"] for h in hits] == [generated.path]
    assert hits[0]["dreaming"]["out_of_date"]


@pytest.mark.parametrize(
    "address", ["example.test", "www.example.test", "https://example.test/a"]
)
def test_scheme_less_addresses_also_need_quoted_support(address):
    """An omitted scheme does not bypass the quoted-address restriction."""
    rows, output = proposal()
    output["statements"][0]["text"] = "Read " + address
    with pytest.raises(DreamRefused, match="gather_url"):
        render(output, rows)


async def test_two_paragraph_topics_in_one_engram_do_not_become_one_group(world):
    """Section seeds remain distinct even when they belong to the same engram."""
    caller = caller_for(world[0])
    central = await save_as(
        caller,
        "personal",
        "mixed.md",
        "## First\n\n"
        + "First context. " * 200
        + "\n\n## Second\n\n"
        + "Second context. " * 200,
        title="Miscellaneous",
    )
    left = [
        await save_as(
            caller,
            "personal",
            f"left-{i}.md",
            "First context has another relevant fact.",
        )
        for i in range(2)
    ]
    right = [
        await save_as(
            caller,
            "personal",
            f"right-{i}.md",
            "Second context has another relevant fact.",
        )
        for i in range(2)
    ]
    await seed_vectors(caller, left, (1, 0, 0))
    await seed_vectors(caller, right, (0, 1, 0))
    async with transaction_scope():
        await arm(caller.principal)
        pieces = sections.split(central.title, central.description, central.body)
        assert len(pieces) > 2
        for piece in pieces:
            vector = (
                (0, 1, 0) if piece.anchor and "second" in piece.anchor else (1, 0, 0)
            )
            await EngramEmbedding(
                engram_id=central.id,
                section_anchor=piece.anchor,
                model_id=get_settings().embedding.model,
                dims=3,
                content_hash=piece.content_hash,
                embedding=str(list(vector)),
            ).save()
        rows = [central, *left, *right]
        found, _ = await candidates(
            rows, {r.id: caller.principal.person_id for r in rows}, set()
        )
    assert {frozenset(s.id for s in g.sources) for g in found} == {
        frozenset(r.id for r in [central, *left]),
        frozenset(r.id for r in [central, *right]),
    }
