"""Fictional gather cases: source safety, fresh reads, ownership and exact undo."""

from datetime import date
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from conftest import caller_for, save_as

from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_gather import candidates, metadata, render
from reef.dream_gather_job import run_space
from reef.dream_model import Usage
from reef.dreams import DreamRefused, undo_actions
from reef.engrams import get_engram
from reef.methods import find
from reef.models import Dream, Engram, Link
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
                    "evidence": [{"source": s["id"], "quote": s["body"].strip()}],
                }
                for s in request["sources"]
            ],
        }


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    """Enable only the fake gather path; keep semantic services disabled."""
    for key in ("enabled", "gather", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    FakeModel.calls = 0
    FakeModel.failure = False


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
    return caller, rows


async def overview(caller):
    """Read the generated engram under row security."""
    async with transaction_scope():
        await arm(caller.principal)
        rows = await Engram.objects()
        return next(r for r in rows if metadata(r.dream_provenance))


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
    assert (await run(caller))["status"] == "applied"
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
        assert not metadata(current.dream_provenance)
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


def test_general_candidates_and_mixed_authors():
    """One bilingual rule accepts title anchors, never partitions mixed authors."""
    rows = [
        SimpleNamespace(
            id=uuid4(),
            path=f"p{i}.md",
            title="Berkendal",
            body=f"Berkendal detail {i}.",
        )
        for i in range(3)
    ]
    author = uuid4()
    authors = {r.id: author for r in rows}
    found, _ = candidates(rows, authors, set())
    assert len(found) == 1
    authors[rows[0].id] = uuid4()
    found, skipped = candidates(rows, authors, set())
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
                "evidence": [{"source": str(rows[0].id), "quote": "invented"}],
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


async def test_failed_batch_releases_unwritten_attempts(world):
    """A later service failure must not permanently consume earlier proposals."""
    caller, _ = await setup(world)
    for i, body in enumerate(
        (
            "Pinewood costs 120 euro.",
            "Pinewood meets on Friday.",
            "Pinewood is at the harbour.",
        )
    ):
        await save_as(caller, "personal", f"pinewood-{i}.md", body, title="Pinewood")

    class FailsSecond(FakeModel):
        async def gather(self, request):
            output = await super().gather(request)
            if self.usage.requests == 2:
                raise RuntimeError("fictional second request failure")
            return output

    result = await run_space(caller.principal, "personal", model_factory=FailsSecond)
    assert result["status"] == "refused"
    assert FakeModel.calls == 2
    async with transaction_scope():
        await arm(caller.principal)
        failed = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert failed.attempted_versions == []
    FakeModel.calls = 0
    assert (await run(caller))["status"] == "applied"
    assert FakeModel.calls == 2


async def test_capped_sweep_is_unchanged_on_second_dream(world):
    """H8 includes capped batches: unchanged inputs cannot drain a hidden backlog."""
    caller, _ = await setup(world)
    for topic in ("Pinewood", "Brookfield"):
        for i, fact in enumerate(
            ("costs 120 euro", "meets on Friday", "is at the harbour")
        ):
            await save_as(
                caller,
                "personal",
                f"{topic.lower()}-{i}.md",
                f"{topic} {fact}.",
                title=topic,
            )
    assert (await run(caller))["status"] == "applied"
    assert FakeModel.calls == 2  # Two creates and six source links fit the cap of ten.
    result = await run(caller)
    assert result["status"] == "applied"
    assert result["candidate_skips"]["unchanged_sources"] == 1
    assert FakeModel.calls == 2
