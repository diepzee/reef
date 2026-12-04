"""Boundary cases: cold-start pairs, hidden links and independent human edits."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from conftest import caller_for, save_as
from dream_helpers import apply
from test_dreams import (
    actions_for,
    rewrite,
    setup_note,
    switches,  # noqa: F401 - register the fixture in this module
)

from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dreams import PlannedAction, late_check, undo_actions
from reef.engrams import get_engram
from reef.methods import MethodError, maintain
from reef.models import Dream, EngramAccess, Link, LinkKind, SearchLog
from reef.relations import Relations


@pytest.mark.parametrize("count", [199, 200])
async def test_small_cap_boundary(world, monkeypatch, count):
    """Two hundred distinct pairs lift the small cap; repeated reads do not."""
    caller, note = await setup_note(world)
    monkeypatch.setattr(get_settings().dream, "small_cap", 0)
    now = datetime.now().astimezone().replace(tzinfo=None)
    async with transaction_scope():
        await arm(caller.principal)
        await SearchLog.insert(
            *[
                SearchLog(
                    person_id=caller.principal.person_id,
                    query="test",
                    engram_ids=[note.id],
                    session_id="test",
                    searched_at=now,
                )
                for _ in range(count)
            ]
        )
        await EngramAccess.insert(
            *[
                EngramAccess(
                    person_id=caller.principal.person_id,
                    engram_id=note.id,
                    session_id="test",
                    accessed_at=now + timedelta(seconds=1),
                )
                for _ in range(2)
            ]
        )
    result = await apply(caller.principal, [rewrite(note)])
    assert result["status"] == ("applied" if count == 200 else "refused")
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).search_use_pairs == count


async def test_hidden_later_link_prevents_creation_undo(world):
    """Removing a shared creation cannot erase somebody else's private backlink."""
    alice = caller_for(world[0])
    await save_as(alice, "team", "evidence.md", "Evidence.")
    result = await apply(
        alice.principal, [PlannedAction("create", "team", path="new.md", body="New.")]
    )
    assert result["status"] == "applied"
    bob = caller_for(world[1])
    await save_as(bob, "personal", "private.md", "[[team:new.md]]")
    undone = await undo_actions(alice.principal, UUID(result["dream"]))
    assert undone["actions"][0]["outcome"] == "later_change"
    async with transaction_scope():
        assert await get_engram(alice.principal, "team", "new.md") is not None


async def test_creation_resolves_only_same_space_waiting_links(world):
    """A shared creation cannot add an unjournalled link in the personal space."""
    alice = caller_for(world[0])
    await save_as(alice, "personal", "private.md", "[[team:new.md]]")
    await save_as(alice, "team", "waiting.md", "[[new.md]]")
    result = await apply(
        alice.principal, [PlannedAction("create", "team", path="new.md", body="New.")]
    )
    assert result["status"] == "applied"
    assert len(await actions_for(alice, result)) == 2
    async with transaction_scope():
        await arm(alice.principal)
        assert await Link.count() == 1
    undone = await undo_actions(alice.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"])


async def test_person_can_retire_dream_link(world):
    """Ordinary relation writes replace dream links and advance their versions."""
    caller, source = await setup_note(world)
    target = await save_as(caller, "personal", "target.md", "Target.")
    result = await apply(
        caller.principal,
        [
            PlannedAction(
                "link",
                "personal",
                engram_id=source.id,
                expected_version=1,
                target_id=target.id,
                link_kind="about",
            )
        ],
    )
    assert result["status"] == "applied"
    await save_as(
        caller,
        "personal",
        source.path,
        source.body,
        relations=Relations({LinkKind.ABOUT: []}),
        channel="person",
    )
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert undone["actions"][0]["outcome"] == "later_change"


async def test_late_failure_keeps_person_edit(world, seed):
    """Automatic rollback uses the same later-edit guard as requested undo."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    await save_as(caller, "personal", note.path, "A later change.", channel="person")
    await seed.execute(
        "UPDATE dreams SET small_cap = 0 WHERE id = $1", UUID(result["dream"])
    )
    late = await late_check(caller.principal, UUID(result["dream"]))
    assert late["reason_code"] == "small_cap"
    assert late["actions"][0]["outcome"] == "later_change"


async def test_per_action_confirmation(world):
    """A token for one action cannot be used for a different action or whole dream."""
    caller, note = await setup_note(world)
    result = await apply(
        caller.principal,
        [
            rewrite(note),
            PlannedAction("create", "personal", path="new.md", body="New."),
        ],
    )
    actions = await actions_for(caller, result)
    preview = await maintain.undo(
        caller, "Undo", dream=result["dream"], action=str(actions[0].id)
    )
    with pytest.raises(MethodError, match="confirmation"):
        await maintain.undo(
            caller, "Undo", dream=result["dream"], confirm=preview["token"]
        )
    undone = await maintain.undo(
        caller,
        "Undo",
        dream=result["dream"],
        action=str(actions[0].id),
        confirm=preview["token"],
    )
    assert undone["actions"][0]["outcome"] == "undone"
    with pytest.raises(MethodError, match="confirmation"):
        await maintain.undo(
            caller,
            "Undo",
            dream=result["dream"],
            action=str(actions[0].id),
            confirm=preview["token"],
        )


async def test_merge_into_planned_creation(world):
    """Plans can reference created engrams by ids assigned before the transaction."""
    caller, note = await setup_note(world, "Advance 179 euro.")
    merged = uuid4()
    result = await apply(
        caller.principal,
        [
            PlannedAction(
                "create",
                "personal",
                engram_id=merged,
                path="merged.md",
                body="Advance 179 euro.",
                source_ids=(note.id,),
            ),
            rewrite(note, "Advance changed.", merged_into=merged),
            PlannedAction(
                "link",
                "personal",
                engram_id=merged,
                expected_version=1,
                target_id=note.id,
                link_kind="supersedes",
            ),
        ],
    )
    assert result["status"] == "applied"
    result = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in result["actions"])


async def test_person_reaffirming_link_prevents_undo(world):
    """A person's later source revision protects even a link kept unchanged."""
    caller, source = await setup_note(world)
    target = await save_as(caller, "personal", "target.md", "Target.")
    result = await apply(
        caller.principal,
        [
            PlannedAction(
                "link",
                "personal",
                engram_id=source.id,
                expected_version=1,
                target_id=target.id,
                link_kind="about",
            )
        ],
    )
    await save_as(
        caller, "personal", source.path, source.body + " Updated.", channel="person"
    )
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert undone["actions"][0]["outcome"] == "later_change"
