"""Regressions for the independent review of the dream foundation."""

import importlib
from datetime import datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from conftest import caller_for, save_as
from dream_helpers import apply
from test_dream_embedding import service  # noqa: F401
from test_dreams import actions_for, rewrite, setup_note, switches  # noqa: F401

from reef import dreams, worker
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dreams import DreamReader, PlannedAction, journal, missing_facts, undo_actions
from reef.engrams import get_engram
from reef.jobs import CHECK_DREAM, EMBED_ENGRAM
from reef.methods import find, maintain
from reef.models import Dream, EmbeddingSpend, EngramEmbedding, Job, Link, Revision


async def test_recorded_reader_required_and_space_bound(world):
    """Declared ids cannot stand in for reads or move private input into a team."""
    caller, note = await setup_note(world)
    plan = PlannedAction(
        "create", "personal", path="new", body="Summary", source_ids=(note.id,)
    )
    assert (await dreams.apply(caller.principal, [plan]))[
        "reason_code"
    ] == "recorded_reads_required"
    reader = DreamReader(caller.principal, "team")
    assert await reader.read([note.id]) == []
    assert (await dreams.apply(caller.principal, [plan], reader=reader))[
        "reason_code"
    ] == "recorded_reads_required"
    await reader.read()
    private = DreamReader(caller.principal, "personal")
    assert [row.id for row in await private.read()] == [note.id]
    result = await dreams.apply(
        caller.principal,
        [PlannedAction("create", "team", path="leak", body="Summary")],
        reader=private,
    )
    assert result["reason_code"] == "source_space"
    result = await dreams.apply(caller.principal, [plan], reader=private)
    assert result["status"] == "applied"
    assert (await actions_for(caller, result))[0].source_ids == [note.id]


async def test_dream_transaction_cannot_write_another_owned_space(world, probe):
    """The ordinary SQL role is restricted even when both spaces are owned."""
    caller, private = await setup_note(world)
    shared = await save_as(caller, "team", "shared", "Shared.")
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(world[0].id)
        )
        dream_id = await probe.fetchval(
            "INSERT INTO dreams(person_id) VALUES ($1) RETURNING id", world[0].id
        )
        await probe.execute(
            "SELECT set_config('app.dream_id', $1, true), set_config('app.dream_space_id', $2, true)",
            str(dream_id),
            str(private.space_id),
        )
        assert (
            await probe.fetchval(
                "SELECT count(*) FROM engrams WHERE id = $1", shared.id
            )
            == 0
        )
        assert (
            await probe.execute(
                "UPDATE engrams SET body = 'Outside' WHERE id = $1", shared.id
            )
            == "UPDATE 0"
        )
        assert (
            await probe.fetchval(
                "SELECT count(*) FROM engrams WHERE id = $1", private.id
            )
            == 1
        )


async def test_concurrent_member_link_is_not_journalled(world, probe, monkeypatch):
    """An independent connection commits a link between the dream's save and journal."""
    caller, note = await setup_note(world, "Shared 42.", "team")
    source = await save_as(caller, "team", "source", "Source.")
    target = await save_as(caller, "team", "target.md", "Target.")
    link_id = uuid4()
    original = dreams.save_engram

    async def concurrent_save(*args, **kwargs):
        """Commit a co-member's independent link after the actual save."""
        saved = await original(*args, **kwargs)
        async with probe.transaction():
            await probe.execute(
                "SELECT set_config('app.person_id', $1, true)", str(world[1].id)
            )
            await probe.execute(
                "INSERT INTO links(id, from_engram_id, to_engram_id, author_id, source, kind) VALUES ($1, $2, $3, $4, 'author', 'about')",
                link_id,
                source.id,
                target.id,
                world[1].id,
            )
        return saved

    monkeypatch.setattr(dreams, "save_engram", concurrent_save)
    result = await apply(
        caller.principal, [rewrite(note, "Shared 42. Updated.", "team")]
    )
    assert result["status"] == "applied"
    assert [a.kind for a in await actions_for(caller, result)] == ["rewrite"]
    await undo_actions(caller.principal, UUID(result["dream"]))
    async with transaction_scope():
        await arm(caller.principal)
        assert (await Link.objects().get(Link.id == link_id)).status == "active"


async def test_hidden_cross_space_retirement_is_refused(world, graph):
    """A save cannot silently retire an edge outside the dream's one space."""
    alice, bob, _ = world
    other = await graph.shared_space("other", bob, alice)
    caller = caller_for(alice)
    target = await save_as(caller, other.slug, "target.md", "Target.")
    note = await save_as(caller, "team", "source", "Value 42. [[other:target.md]]")
    result = await apply(
        caller.principal, [rewrite(note, "Value 42. other:target.md", "team")]
    )
    assert result["reason_code"] == "link_scope"
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Link.objects().get(Link.to_engram_id == target.id)
        ).status == "active"
        assert (await get_engram(caller.principal, "team", note.path)).version == 1


@pytest.mark.parametrize("waiting", [False, True])
async def test_links_before_their_source_rewrite_are_refused(world, waiting):
    """Reverse undo cannot restore a source before undoing one of its earlier links."""
    caller, note = await setup_note(
        world, "Source [[target.md]]" if waiting else "Source."
    )
    if waiting:
        plans = [
            PlannedAction("create", "personal", path="target.md", body="Target."),
            rewrite(note, note.body + " Updated."),
        ]
    else:
        target = await save_as(caller, "personal", "target.md", "Target.")
        async with transaction_scope():
            await arm(caller.principal)
            link = Link(
                from_engram_id=note.id,
                to_engram_id=target.id,
                source="author",
                author_id=caller.principal.person_id,
            )
            await link.save()
        plans = [
            PlannedAction(
                "unlink",
                "personal",
                engram_id=note.id,
                expected_version=1,
                link_id=link.id,
                link_version=link.version,
            ),
            rewrite(note, note.body + " Updated."),
        ]
    result = await apply(caller.principal, plans)
    assert result["reason_code"] == "action_order"
    assert await actions_for(caller, result) == []


async def test_content_only_apply_never_takes_typed_graph_lock(world, monkeypatch):
    """Unrelated content dreams do not serialize on the global relation lock."""
    caller, note = await setup_note(world)
    lock = AsyncMock(side_effect=AssertionError("unnecessary typed graph lock"))
    monkeypatch.setattr(dreams, "lock_typed_links", lock)
    assert (await apply(caller.principal, [rewrite(note)]))["status"] == "applied"
    lock.assert_not_awaited()


async def test_disabled_embedding_hook_has_no_queries(monkeypatch):
    """Disabled dreaming costs no identity, journal or embedding SQL."""
    monkeypatch.setattr(get_settings().dream, "enabled", False)
    query = AsyncMock(side_effect=AssertionError("unexpected query"))
    monkeypatch.setattr(dreams, "arm", query)
    monkeypatch.setattr(dreams.DreamAction, "select", query)
    await dreams.after_embedding(None, uuid4(), "test")
    query.assert_not_called()


@pytest.mark.usefixtures("service")
async def test_late_check_failure_does_not_rollback_embedding(world, monkeypatch):
    """A failed check retries on its own; completed vectors and jobs stay committed."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    check = AsyncMock(side_effect=RuntimeError("test late check failure"))
    monkeypatch.setattr(dreams, "late_check", check)
    await worker.drain("review-test")
    assert check.await_count >= 1
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await EngramEmbedding.count().where(EngramEmbedding.engram_id == note.id)
            > 0
        )
        assert await EmbeddingSpend.count().where(EmbeddingSpend.pieces > 0) > 0
        assert not await Job.exists().where(
            Job.kind == EMBED_ENGRAM, Job.status != "done"
        )
        assert await Job.exists().where(Job.kind == CHECK_DREAM, Job.status == "queued")
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).status == "applied"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("budget 500, deadline 3 May", "budget 3, deadline 500 May"),
        ("budget 500, deadline 3 mei", "budget 3, deadline 500 mei"),
        ("deadline 3 May, meeting 4 June", "deadline 3 June, meeting 4 May"),
        ("deadline 3 mei, overleg 4 juni", "deadline 3 juni, overleg 4 mei"),
        ("planned 3 May", "3 May"),
        ("scheduled visit", "visit"),
        ("gepland bezoek", "bezoek"),
        ("afgesproken bezoek", "bezoek"),
        ("not agreed", "agreed"),
        ("niet afgesproken", "afgesproken"),
    ],
)
def test_facts_keep_labels_planning_and_negation(old, new):
    """The same token bag cannot disguise moved values or lost commitments."""
    assert missing_facts(old, new)


async def test_merge_cannot_borrow_unwritten_destination_text(world):
    """Unrelated existing destination text is not evidence that the dream moved a fact."""
    caller, note = await setup_note(world, "Budget 500.")
    target = await save_as(caller, "personal", "target", "Budget 500.")
    result = await apply(
        caller.principal,
        [
            rewrite(note, "Budget.", merged_into=target.id),
            PlannedAction(
                "link",
                "personal",
                engram_id=target.id,
                expected_version=1,
                target_id=note.id,
                link_kind="supersedes",
            ),
        ],
    )
    assert result["reason_code"] == "merge_missing"


async def test_rewrite_must_preserve_tags(world):
    """Tags carry facts even when every body token survives."""
    caller = caller_for(world[0])
    note = await save_as(caller, "personal", "tagged", "Body.", tags=["AB-42"])
    result = await apply(caller.principal, [rewrite(note, "Body. Updated.", tags=[])])
    assert result["reason_code"] == "facts_lost"


async def test_journal_filters_and_pages_in_sql(world, monkeypatch):
    """Old rows are excluded by SQL and bounded groups can be read in order."""
    caller, _note = await setup_note(world)
    now = datetime.now().astimezone().replace(tzinfo=None)
    ids = []
    async with transaction_scope():
        await arm(caller.principal)
        for age in range(5):
            dream = Dream(person_id=world[0].id, started_at=now - timedelta(days=age))
            await dream.save()
            ids.append(str(dream.id))
        page = await journal(caller.principal, since=now - timedelta(days=3), limit=2)
        next_page = await journal(
            caller.principal, since=now - timedelta(days=3), limit=2, offset=2
        )
        assert [d["dream"] for d in page] == ids[:2]
        assert [d["dream"] for d in next_page] == ids[2:3]
    capture = AsyncMock(return_value=[])
    monkeypatch.setattr(dreams, "journal", capture)
    await find.catch_up(caller, "Page", dream_offset=50)
    assert capture.call_args.kwargs["offset"] == 50
    assert capture.call_args.kwargs["since"] is not None


@pytest.mark.parametrize("channel", ["assistant", "system"])
async def test_undo_uses_caller_channel(world, seed, channel):
    """Assistant confirmation and automatic late rollback retain their true writer."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    if channel == "assistant":
        preview = await maintain.undo(caller, "Undo", dream=result["dream"])
        await maintain.undo(
            caller, "Undo", dream=result["dream"], confirm=preview["token"]
        )
    else:
        await seed.execute(
            "UPDATE dreams SET small_cap = 0 WHERE id = $1", UUID(result["dream"])
        )
        await dreams.late_check(caller.principal, UUID(result["dream"]))
    async with transaction_scope():
        await arm(caller.principal)
        restored = (
            await Revision.objects()
            .where(Revision.engram_id == note.id)
            .order_by(Revision.created_at, Revision.id, ascending=False)
            .first()
        )
        assert restored.channel == channel


async def test_member_undo_updates_owner_status_before_late_check(world):
    """A late gate cannot mark a fully undone shared dream checked."""
    caller, note = await setup_note(world, "Shared.", "team")
    result = await apply(caller.principal, [rewrite(note, "Shared. Updated.", "team")])
    await undo_actions(caller_for(world[1]).principal, UUID(result["dream"]))
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).status == "undone"
    assert (await dreams.late_check(caller.principal, UUID(result["dream"])))[
        "status"
    ] == "undone"


def test_migration_limits_locks_and_keeps_link_constraints():
    """The migration bounds its wait without churning unchanged constraints."""
    module = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_04t10_00_00_000000"
    )
    assert module.STATEMENTS[0] == "SET LOCAL lock_timeout = '5s'"
    assert not any(
        "ALTER TABLE links DROP CONSTRAINT" in sql
        or "ALTER TABLE links ADD CONSTRAINT" in sql
        for sql in module.STATEMENTS
    )
    assert any("dream_actions_engram_id" in sql for sql in module.STATEMENTS)


async def test_unchanged_merge_text_cannot_supply_a_lost_fact(world):
    """Re-saving a destination does not turn its unrelated old text into a moved fact."""
    caller, note = await setup_note(world, "Budget 500.")
    target = await save_as(caller, "personal", "target", "Budget 500.\nUnrelated.")
    result = await apply(
        caller.principal,
        [
            rewrite(target, target.body + "\nUpdated."),
            rewrite(note, "Budget.", merged_into=target.id),
            PlannedAction(
                "link",
                "personal",
                engram_id=target.id,
                expected_version=2,
                target_id=note.id,
                link_kind="supersedes",
            ),
        ],
    )
    assert result["reason_code"] == "facts_lost"


async def test_retired_wiki_link_is_journalled_and_restored(world):
    """The bounded retirement result records the exact edge and earlier version."""
    caller, note = await setup_note(world, "Source [[target.md]]")
    await save_as(caller, "personal", "target.md", "Target.")
    result = await apply(caller.principal, [rewrite(note, "Source target.md")])
    assert result["status"] == "applied"
    actions = await actions_for(caller, result)
    assert [a.kind for a in actions] == ["rewrite", "unlink"]
    assert actions[1].version_before == 1
    assert actions[1].version_after == 2
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"])
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Link.objects().get(Link.id == actions[1].link_id)
        ).status == "active"
