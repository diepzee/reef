"""Independent undo preserves wiki consistency and acyclic replacements."""

from uuid import UUID

from conftest import save_as
from dream_helpers import apply
from test_dreams import (
    actions_for,
    rewrite,
    setup_note,
    switches,  # noqa: F401 - register the fixture
)

from reef.access import arm
from reef.db import transaction_scope
from reef.dreams import PlannedAction, undo_actions
from reef.models import Link, LinkKind
from reef.relations import Relations


async def test_single_rewrite_requires_its_wiki_links_undone_first(world):
    """Independent undo cannot leave inferred links out of step with the body."""
    caller, note = await setup_note(world)
    target = await save_as(caller, "personal", "target.md", "Target.")
    result = await apply(
        caller.principal, [rewrite(note, note.body + f" [[{target.path}]]")]
    )
    actions = await actions_for(caller, result)
    assert len(actions) == 2
    partial = await undo_actions(caller.principal, UUID(result["dream"]), actions[0].id)
    assert partial["actions"][0]["outcome"] == "links_still_use_this"
    whole = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in whole["actions"])


async def test_restoring_replacement_cannot_create_cycle(world):
    """A later inverse replacement wins over undoing an earlier retirement."""
    caller, source = await setup_note(world)
    target = await save_as(caller, "personal", "target.md", "Target.")
    await save_as(
        caller,
        "personal",
        source.path,
        source.body,
        relations=Relations({LinkKind.SUPERSEDES: [target.path]}),
        channel="person",
    )
    async with transaction_scope():
        await arm(caller.principal)
        link = await Link.objects().get(Link.from_engram_id == source.id)
    result = await apply(
        caller.principal,
        [
            PlannedAction(
                "unlink",
                "personal",
                engram_id=source.id,
                expected_version=2,
                link_id=link.id,
                link_version=link.version,
            )
        ],
    )
    assert result["status"] == "applied"
    await save_as(
        caller,
        "personal",
        target.path,
        target.body,
        relations=Relations({LinkKind.SUPERSEDES: [source.path]}),
        channel="person",
    )
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert undone["actions"][0]["outcome"] == "later_change"
