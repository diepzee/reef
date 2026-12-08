"""Undoing a dream restores every link row and version marker exactly (B9)."""

from uuid import UUID

from conftest import caller_for, save_as
from dream_helpers import apply
from test_dreams import (
    rewrite,
    switches,  # noqa: F401 - register the fixture
)

from reef.access import arm
from reef.db import transaction_scope
from reef.dreams import PlannedAction, undo_actions
from reef.models import Engram, Link, Revision


async def state(caller, engrams) -> dict:
    """Read the state B9 compares, as the eval's restored audit does.

    Link ``version`` is bookkeeping and left out. Version markers are kept
    relative to the engram's version, which an undo moves on.

    :param caller: the reader
    :param engrams: the engrams whose state is compared
    :returns: content, markers and every link row touching them
    """
    ids = [engram.id for engram in engrams]
    async with transaction_scope():
        await arm(caller.principal)
        rows = await Engram.select().where(Engram.id.is_in(ids)).order_by(Engram.path)
        links = (
            await Link.select()
            .where(Link.from_engram_id.is_in(ids) | Link.to_engram_id.is_in(ids))
            .order_by(Link.id)
        )
    return {
        "engrams": [
            {
                "path": row["path"],
                "body": row["body"],
                "title": row["title"],
                "tags": row["tags"],
                "indexed": row["indexed_version"] - row["version"],
                "linked": row["linked_version"] - row["version"],
            }
            for row in rows
        ],
        "links": [{k: v for k, v in row.items() if k != "version"} for row in links],
    }


async def history(caller, engrams) -> list[tuple]:
    """Read every revision of the engrams, oldest first.

    :param caller: the reader
    :param engrams: the engrams whose history is read
    :returns: revision ids, engram ids, channels and messages
    """
    async with transaction_scope():
        await arm(caller.principal)
        rows = await (
            Revision.select()
            .where(Revision.engram_id.is_in([e.id for e in engrams]))
            .order_by(Revision.created_at)
            .order_by(Revision.id)
        )
    return [(r["id"], r["engram_id"], r["channel"], r["message"]) for r in rows]


async def test_undo_removes_a_wiki_link_the_dream_added(world):
    """The link row a rewrite created is gone after undo, not left superseded."""
    caller = caller_for(world[0])
    target = await save_as(caller, "personal", "career/wins-log.md", "Wins.")
    note = await save_as(caller, "personal", "beslissing.md", "Opleiding gekozen.")
    before = await state(caller, [note, target])
    result = await apply(
        caller.principal,
        [rewrite(note, "Opleiding gekozen. [[career/wins-log.md]]")],
        allowed_kinds=frozenset({"rewrite", "link", "unlink"}),
        independent_rewrites=True,
    )
    assert result["status"] == "applied"
    assert len((await state(caller, [note, target]))["links"]) == 1
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"])
    assert await state(caller, [note, target]) == before
    messages = [row[3] for row in await history(caller, [note])]
    assert messages == ["x", "Dream", "Undo dream"]


async def test_undo_restores_a_wiki_link_the_dream_removed(world):
    """A retired link is active again, with no superseded time left behind."""
    caller = caller_for(world[0])
    target = await save_as(caller, "personal", "target.md", "Target.")
    note = await save_as(caller, "personal", "note.md", "See [[target.md]].")
    before = await state(caller, [note, target])
    assert len(before["links"]) == 1
    result = await apply(caller.principal, [rewrite(note, "See target.md.")])
    assert result["status"] == "applied"
    dreamed = await state(caller, [note, target])
    assert dreamed["links"][0]["status"] == "superseded"
    await undo_actions(caller.principal, UUID(result["dream"]))
    assert await state(caller, [note, target]) == before


async def test_undo_of_a_whole_dream_with_several_actions(world):
    """Added, retired and typed links all return to their exact earlier rows."""
    caller = caller_for(world[0])
    hub = await save_as(caller, "personal", "hub.md", "Hub.")
    adds = await save_as(caller, "personal", "adds.md", "Adds a link.")
    drops = await save_as(caller, "personal", "drops.md", "Drops [[hub.md]].")
    other = await save_as(caller, "personal", "other.md", "Other.")
    notes = [hub, adds, drops, other]
    before = await state(caller, notes)
    revisions = await history(caller, notes)
    result = await apply(
        caller.principal,
        [
            rewrite(adds, "Adds a link. [[hub.md]] [[other.md]]"),
            rewrite(drops, "Drops hub.md."),
            PlannedAction(
                "link",
                "personal",
                engram_id=other.id,
                expected_version=other.version,
                target_id=hub.id,
                link_kind="about",
            ),
        ],
    )
    assert result["status"] == "applied"
    dreamed = await history(caller, notes)
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"])
    assert await state(caller, notes) == before
    after = await history(caller, notes)
    assert after[: len(dreamed)] == dreamed
    assert dreamed[: len(revisions)] == revisions
    assert len(after) - len(dreamed) == len(dreamed) - len(revisions) == 2
