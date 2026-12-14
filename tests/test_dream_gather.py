"""Fictional gather cases: source safety, fresh reads, ownership and exact undo."""

from datetime import date
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from conftest import caller_for, save_as

from reef import sections
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_gather import candidates, render
from reef.dream_gather_job import run_space
from reef.dream_model import Usage
from reef.dreams import DreamRefused, undo_actions
from reef.engrams import get_engram
from reef.gather_provenance import attach, machine
from reef.methods import find
from reef.models import Dream, Engram, EngramEmbedding, GatherProvenance, Link
from reef.search import recall_hits, search_engrams
from reef.spaces import outside_model_settings


class FakeModel:
    """Quote each supplied source as one statement without outside calls."""

    calls = 0
    failure = False

    def __init__(self, settings, *, persist):
        """Keep the shared reservation callback."""
        self.persist = persist
        self.usage = Usage()

    async def gather(self, request):
        """Return sourced statements, or a forced service failure."""
        FakeModel.calls += 1
        self.usage.requests += 1
        await self.persist(self.usage)
        if FakeModel.failure:
            raise RuntimeError("fictional service failure")
        return {
            "differences": "Distinct facts about one fictional project.",
            "gather": True,
            "title": "Marigold overview",
            "statements": [
                {
                    "text": s["body"].strip(),
                    "evidence": [{"source": s["path"], "quote": s["body"].strip()}],
                }
                for s in request["sources"]
            ],
        }

    async def check_gather(self, request):
        """Accept fake claims without any outside request."""
        self.usage.requests += 1
        await self.persist(self.usage)
        return {
            "verdicts": [
                {"id": item["id"], "verdict": "supported"} for item in request["items"]
            ]
        }


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    """Enable only the fake gather path; keep semantic services disabled."""
    for key in ("enabled", "gather", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    FakeModel.calls = 0
    FakeModel.failure = False


async def seed_vectors(caller, rows, vector=(1, 0, 0)):
    """Store deterministic fake section vectors, never call an embedding model."""
    async with transaction_scope():
        await arm(caller.principal)
        for row in rows:
            await EngramEmbedding.delete().where(EngramEmbedding.engram_id == row.id)
            for piece in sections.split(row.title, row.description, row.body):
                await EngramEmbedding(
                    engram_id=row.id,
                    section_anchor=piece.anchor,
                    model_id=get_settings().embedding.model,
                    dims=len(vector),
                    content_hash=piece.content_hash,
                    embedding=str(list(vector)),
                ).save()


async def setup(world):
    """Create three complementary facts by one author in a consented space."""
    caller = caller_for(world[0])
    rows = [
        await save_as(caller, "personal", f"marigold-{i}.md", body, title="Marigold")
        for i, body in enumerate(
            [
                "Marigold has a budget of 650 euro.",
                "Marigold meets at the old station.",
                "Marigold starts on 18 March 2027.",
            ]
        )
    ]
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)
    await seed_vectors(caller, rows)
    return caller, rows


async def overview(caller):
    """Read the generated engram under row security."""
    async with transaction_scope():
        await arm(caller.principal)
        rows = await Engram.objects()
        await attach(rows)
        return next(r for r in rows if machine(r))


async def run(caller):
    """Run the fake planner at a fixed date."""
    return await run_space(
        caller.principal, "personal", today=date(2027, 1, 1), model_factory=FakeModel
    )


async def test_create_idempotent_and_exact_undo(world):
    """H1/H7/H8/H9: preserve sources and baseline ranking, repeat and undo."""
    caller, sources = await setup(world)
    before = await search_engrams(caller.principal, "Marigold", semantic=False)
    result = await run(caller)
    assert result["status"] == "applied", result
    generated = await overview(caller)
    async with transaction_scope():
        await arm(caller.principal)
        for original in sources:
            current = await Engram.objects().get(Engram.id == original.id)
            assert (current.body, current.version) == (original.body, original.version)
        assert (
            await Link.count().where(
                Link.from_engram_id == generated.id, Link.kind == "references"
            )
            == 3
        )
        assert not await Link.exists().where(Link.kind == "supersedes")
    calls = FakeModel.calls
    assert (await run(caller))["reason_code"] == "no_candidates"
    assert FakeModel.calls == calls
    hits = await recall_hits(caller.principal, "Marigold", "personal", 5)
    assert [h["path"] for h in hits if not h.get("dreaming")] == [
        h["path"] for h in before
    ]
    assert len([h for h in hits if h.get("dreaming")]) <= 1
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"]), undone
    assert await search_engrams(caller.principal, "Marigold", semantic=False) == before
    async with transaction_scope():
        await arm(caller.principal)
        assert not await Link.exists().where(Link.from_engram_id == generated.id)


async def test_source_change_withheld_then_renewed(world):
    """H6: a source edit is stale on the next read, without any background job."""
    caller, sources = await setup(world)
    assert (await run(caller))["status"] == "applied"
    generated = await overview(caller)
    await save_as(
        caller, "personal", sources[0].path, "Marigold has a budget of 880 euro."
    )
    opened = await find.open(
        caller, reason="check", refs=[f"personal/{generated.path}"]
    )
    assert opened[0]["dreaming"]["out_of_date"]
    assert "650" not in opened[0]["body"]
    hits = await recall_hits(caller.principal, "Marigold", "personal", 5)
    assert not any(h.get("dreaming") for h in hits)
    renewed = await run(caller)
    assert renewed["status"] == "applied", renewed
    current = await overview(caller)
    assert current.id == generated.id
    assert current.path == generated.path
    assert "880" in current.body and "650" not in current.body
    undone = await undo_actions(caller.principal, UUID(renewed["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"]), undone
    assert (await overview(caller)).body == generated.body


async def test_human_edit_takes_ownership(world):
    """H10: ordinary editing clears the claim and permanently blocks renewal."""
    caller, sources = await setup(world)
    await run(caller)
    generated = await overview(caller)
    await save_as(caller, "personal", generated.path, "My own account of Marigold.")
    await save_as(caller, "personal", sources[0].path, "Marigold now costs 880 euro.")
    calls = FakeModel.calls
    result = await run(caller)
    assert result["status"] == "applied"
    assert FakeModel.calls == calls
    async with transaction_scope():
        current = await get_engram(caller.principal, "personal", generated.path)
        await attach([current])
        assert not machine(current)
        assert current.body == "My own account of Marigold."


async def test_failure_is_a_failed_journal(world):
    """H11: a forced service failure cannot be reported as a successful dream."""
    caller, _ = await setup(world)
    FakeModel.failure = True
    result = await run(caller)
    assert result["status"] == "refused"
    assert result["reason_code"] == "planner_failed"
    async with transaction_scope():
        await arm(caller.principal)
        journal = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert journal.status == "refused"


async def test_body_paragraph_candidates_and_mixed_authors(world):
    """Section neighbours find body-only mentions, with no title vocabulary rule."""
    caller, rows = await setup(world)
    rows = [
        await save_as(
            caller,
            "personal",
            row.path,
            "# Routine record\n\nUnrelated housekeeping details.\n\n## Miscellaneous\n\n"
            + row.body,
            title=f"Routine {number}",
        )
        for number, row in enumerate(rows)
    ]
    await seed_vectors(caller, rows)
    assert all("Marigold" not in row.title for row in rows)
    author = caller.principal.person_id
    async with transaction_scope():
        await arm(caller.principal)
        found, _ = await candidates(rows, {r.id: author for r in rows}, set())
        assert len(found) == 1
        authors = {r.id: author for r in rows}
        authors[rows[0].id] = uuid4()
        found, skipped = await candidates(rows, authors, set())
        assert not found and skipped["multiple_authors"] == 1


def test_citations_are_not_trusted():
    """Unknown sources and invented quotes fail before any write."""
    rows = [
        SimpleNamespace(id=uuid4(), path=f"p{i}.md", body=f"Fact {i}.")
        for i in range(3)
    ]
    output = {
        "gather": True,
        "title": "Overview",
        "statements": [
            {
                "text": "A claim",
                "evidence": [{"source": rows[0].path, "quote": "invented"}],
            }
        ],
    }
    with pytest.raises(DreamRefused, match="gather_quote"):
        render(output, rows)


async def test_removed_source_stays_stale_with_fewer_than_three(world):
    """Fewer than three sources neither renews nor removes the existing overview."""
    caller, sources = await setup(world)
    await run(caller)
    generated = await overview(caller)
    async with transaction_scope():
        await arm(caller.principal)
        await Engram.delete().where(Engram.id == sources[0].id)
    calls = FakeModel.calls
    result = await run(caller)
    assert result["candidate_skips"]["renewal_too_few_sources"] == 1
    assert FakeModel.calls == calls
    opened = await find.open(
        caller, reason="check", refs=[f"personal/{generated.path}"]
    )
    assert opened[0]["dreaming"]["out_of_date"]
    assert len(opened[0]["dreaming"]["sources"]) == 2
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Engram.objects().get(Engram.id == generated.id)
        ).body == generated.body


async def test_other_person_cannot_read_or_gather(world):
    """RLS hides both generated text and its source references from another person."""
    caller, _ = await setup(world)
    await run(caller)
    generated = await overview(caller)
    other = caller_for(world[1])
    opened = await find.open(other, reason="check", refs=[f"personal/{generated.path}"])
    assert opened[0]["error"] == "not_found"
    assert not await recall_hits(other.principal, "Marigold", "personal", 5)


async def test_no_overview_baseline_and_stale_order(world):
    """H7: no-overview results stay exact; stale overviews follow their sources."""
    caller, sources = await setup(world)
    plain = await search_engrams(
        caller.principal, "Marigold", "personal", 5, passages=True
    )
    assert await recall_hits(caller.principal, "Marigold", "personal", 5) == plain
    await run(caller)
    generated = await overview(caller)
    await save_as(
        caller, "personal", sources[0].path, "Marigold has a budget of 880 euro."
    )
    hits = await search_engrams(
        caller.principal, "Marigold", "personal", 10, passages=True
    )
    positions = {h["path"]: i for i, h in enumerate(hits)}
    assert all(positions[s.path] < positions[generated.path] for s in sources)
    assert all("650" not in h["passage"] for h in hits)


async def add_topic(caller, topic, vector):
    """Add another disjoint fictional vector group for independent-topic tests."""
    rows = [
        await save_as(
            caller,
            "personal",
            f"{topic.lower()}-{i}.md",
            f"{topic} {fact}.",
            title=topic,
        )
        for i, fact in enumerate(
            (
                "costs a total of 120 euro",
                "meets every Friday at noon",
                "is located near the harbour",
            )
        )
    ]
    await seed_vectors(caller, rows, vector)
    return rows


async def test_service_failure_preserves_earlier_topic_and_claim(world):
    """A service failure fails the run but never rolls back another topic."""
    caller, _ = await setup(world)
    await add_topic(caller, "Pinewood", (0, 1, 0))

    class FailsSecond(FakeModel):
        async def gather(self, request):
            """Fail after the first independent topic was committed."""
            output = await super().gather(request)
            if FakeModel.calls == 2:
                raise RuntimeError("fictional second request failure")
            return output

    result = await run_space(caller.principal, "personal", model_factory=FailsSecond)
    assert result["status"] == "refused" and result["exception_class"] == "RuntimeError"
    assert FakeModel.calls == 2
    async with transaction_scope():
        await arm(caller.principal)
        failed = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert len(failed.attempted_versions) == 1
        assert await GatherProvenance.count() == 1
    FakeModel.calls = 0
    assert (await run(caller))["status"] == "applied"
    assert FakeModel.calls == 1


async def test_capped_topics_stay_eligible(world, monkeypatch):
    """Only topics actually judged are claimed; capped topics run next time."""
    caller, _ = await setup(world)
    await add_topic(caller, "Pinewood", (0, 1, 0))
    await add_topic(caller, "Brookfield", (0, 0, 1))
    monkeypatch.setattr(get_settings().dream, "gather_small_cap", 8)
    assert (await run(caller))["status"] == "applied"
    assert FakeModel.calls == 2
    result = await run(caller)
    assert result["status"] == "applied"
    assert FakeModel.calls == 3
    assert (await run(caller))["reason_code"] == "no_candidates"
    assert FakeModel.calls == 3


async def test_strengthened_claim_with_matching_quote_is_not_written(world):
    """The independent check can reject a syntactically valid quoted claim."""
    caller, _ = await setup(world)

    class Strengthened(FakeModel):
        async def gather(self, request):
            output = await super().gather(request)
            output["statements"][0]["text"] += " This amount is guaranteed."
            return output

        async def check_gather(self, request):
            assert set(request) == {"items"}
            assert all(set(i) == {"id", "text", "quotes"} for i in request["items"])
            checked = await super().check_gather(request)
            checked["verdicts"][1]["verdict"] = "adds_something"
            return checked

    result = await run_space(caller.principal, "personal", model_factory=Strengthened)
    assert result["candidate_skips"]["declined"] == 1
    assert result["topics"][0]["reason_code"] == "gather_faithfulness"
    assert result["candidate_skips"]["statements_dropped:faithfulness"] == 3
    async with transaction_scope():
        await arm(caller.principal)
        assert await GatherProvenance.count() == 0
        assert await Engram.count() == 3


async def test_faithful_claims_are_checked_and_retained(world):
    """Supported text and its exact quotations are bound in provenance."""
    caller, _ = await setup(world)
    result = await run(caller)
    assert result["candidate_skips"]["written"] == 1
    generated = await overview(caller)
    checked = machine(generated)["faithfulness"]
    assert len(checked) == 4
    assert all(r["verdict"] == "supported" for r in checked)
    assert all(r["text"] in generated.body for r in checked[1:])


async def test_failed_faithfulness_service_writes_nothing(world):
    """A check failure is a failed run, never permission to trust the writer."""
    caller, _ = await setup(world)

    class FailedCheck(FakeModel):
        async def check_gather(self, request):
            raise TimeoutError("fictional checker failure")

    result = await run_space(caller.principal, "personal", model_factory=FailedCheck)
    assert result["status"] == "refused"
    assert result["exception_class"] == "TimeoutError"
    async with transaction_scope():
        await arm(caller.principal)
        assert await GatherProvenance.count() == 0
        assert await Engram.count() == 3
        header = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert not header.attempted_versions


@pytest.mark.parametrize(
    "checked", [{}, {"verdicts": []}, {"verdicts": [{"id": 0, "verdict": "yes"}]}]
)
def test_incomplete_faithfulness_verdicts_fail_closed(checked):
    """A missing or invalid classification cannot approve a proposal."""
    from reef.dream_gather_faithfulness import retain

    with pytest.raises(DreamRefused, match="gather_faithfulness"):
        retain(
            {"title": "Example", "statements": [{"text": "A fact", "evidence": []}]},
            checked,
        )
