"""Made-up dreams exercise every primitive, guard, undo and visibility boundary."""

from datetime import datetime, timedelta
from uuid import UUID

import pytest
from conftest import _login, caller_for, save_as
from dream_helpers import apply

from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dreams import (
    DreamReader,
    DreamRefused,
    PlannedAction,
    journal,
    late_check,
    missing_facts,
    undo_actions,
)
from reef.engrams import get_engram
from reef.methods import MethodError, find, maintain, staged
from reef.models import Dream, DreamAction, Link, Revision, utc_now


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    """Enable only the checked apply path and a local confirmation secret."""
    monkeypatch.setattr(get_settings().dream, "enabled", True)
    monkeypatch.setattr(get_settings().web, "session_secret", "d" * 64)


@pytest.mark.parametrize(
    ("old", "new", "missing"),
    [
        (
            "Jan komt op 12 januari 2026 met code AB-42.",
            "Jan was gepland op 12 januari 2026 met code AB-42.",
            set(),
        ),
        (
            "Alice comes on 12 January 2026 with code ZX-19.",
            "Alice was scheduled on 12 January 2026 with code ZX-19.",
            set(),
        ),
        ("De premie is 179 euro.", "De premie is 196 euro.", {"179"}),
        ("The advance is 179.50 euro.", "The advance is euro.", {"179.50"}),
        ("Bel elise bij Acme.", "Bel bij Acme.", {"elise"}),
        ("Call Alice at ACME on 12/01/2026.", "Call Alice at ACME.", {"12/01/2026"}),
        ("Code RUG-26", "Code RUG-260", {"rug-26"}),
        ("Temperature -5 degrees.", "Temperature 5 degrees.", {"-5"}),
        ("Rate .5 percent.", "Rate 5 percent.", {".5"}),
        ("Korting 20%.", "Korting 20.", {"20%"}),
        ("Will comes on Monday.", "Monday.", {"will"}),
        ("José komt op 12 maart.", "Jose\u0301 was gepland op 12 maart.", set()),
    ],
)
def test_facts_in_both_languages(old, new, missing):
    """Preserve complete values, names and codes across grammatical rewrites."""
    assert missing_facts(old, new) == missing


async def setup_note(world, body="Jan komt op 12 januari 2026.", space="personal"):
    """Create an ordinary revision outside any dream.

    :param world: the shared topology fixture
    :param body: the note text
    :param space: the caller's space alias
    :returns: caller and saved engram
    """
    caller = caller_for(world[0])
    return caller, await save_as(caller, space, "appointment", body)


def rewrite(
    engram, body="Jan was gepland op 12 januari 2026.", space="personal", **kwargs
):
    """Build a version-bound rewrite for a saved engram.

    :param engram: the state read during planning
    :param body: its proposed replacement
    :param space: its space alias
    :param kwargs: extra plan fields
    :returns: an immutable plan
    """
    return PlannedAction(
        "rewrite",
        space,
        engram_id=engram.id,
        expected_version=engram.version,
        body=body,
        **kwargs,
    )


async def actions_for(caller, dream):
    """Read visible journal rows in the caller's transaction.

    :param caller: the reader
    :param dream: the apply result
    :returns: ordered action objects
    """
    async with transaction_scope():
        await arm(caller.principal)
        return (
            await DreamAction.objects()
            .where(DreamAction.dream_id == UUID(dream["dream"]))
            .order_by(DreamAction.position)
        )


async def test_off_does_nothing(world, monkeypatch):
    """An off switch leaves both memory and journal untouched."""
    caller, note = await setup_note(world)
    monkeypatch.setattr(get_settings().dream, "enabled", False)
    assert await apply(caller.principal, [rewrite(note)]) == {"status": "disabled"}
    async with transaction_scope():
        assert await journal(caller.principal) == []
        assert (await get_engram(caller.principal, "personal", note.path)).version == 1


async def test_number_loss_rolls_back_whole_batch(world):
    """A refused rewrite also removes earlier changes and their journals."""
    caller, note = await setup_note(world)
    result = await apply(
        caller.principal,
        [
            PlannedAction("create", "personal", path="new", body="Other"),
            rewrite(note, "Jan was gepland in januari 2026."),
        ],
    )
    assert result["reason_code"] == "facts_lost"
    assert result["status"] == "refused"
    assert await actions_for(caller, result) == []
    async with transaction_scope():
        assert await get_engram(caller.principal, "personal", "new") is None
        assert (
            await get_engram(caller.principal, "personal", note.path)
        ).body == note.body
        assert await Revision.count().where(Revision.engram_id == note.id) == 1
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).reason_code == "facts_lost"


async def test_tags_that_cannot_be_stored_refuse_the_plan(world):
    """With a reason of their own, as for any other plan that is not usable."""
    caller, _ = await setup_note(world)
    plan = PlannedAction("create", "personal", path="new", body="x", tags=["y" * 99])
    result = await apply(caller.principal, [plan])
    assert (result["status"], result["reason_code"]) == ("refused", "invalid_tags")


async def test_restore_exact_revision_and_channel(world):
    """Undo copies body, title, tags and path while retaining both revisions."""
    caller, note = await setup_note(world)
    result = await apply(
        caller.principal, [rewrite(note, title="Updated appointment", tags=["main"])]
    )
    assert result["status"] == "applied"
    actions = await actions_for(caller, result)
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Revision.objects().get(Revision.id == actions[0].revision_after)
        ).channel == "dream"
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert undone["actions"][0]["outcome"] == "undone"
    async with transaction_scope():
        restored = await get_engram(caller.principal, "personal", note.path)
        assert (restored.body, restored.title, restored.tags, restored.path) == (
            note.body,
            note.title,
            note.tags,
            note.path,
        )
        assert restored.version == 3
        assert await Revision.count().where(Revision.engram_id == note.id) == 3


async def test_later_edit_wins_apply_and_undo(world):
    """A stale plan is skipped; a later ordinary write is never undone."""
    caller, note = await setup_note(world)
    newer = await save_as(caller, "personal", note.path, note.body + " Later.")
    skipped = await apply(caller.principal, [rewrite(note)])
    assert skipped["skipped"] == 1
    assert await actions_for(caller, skipped) == []
    accepted = await apply(caller.principal, [rewrite(newer, newer.body + " Again.")])
    await save_as(
        caller, "personal", note.path, "A person's later edit.", channel="person"
    )
    result = await undo_actions(caller.principal, UUID(accepted["dream"]))
    assert result["actions"][0]["outcome"] == "later_change"
    assert (await actions_for(caller, accepted))[0].undo_note == "later_change"


async def test_merge_keeps_moved_fact_and_undo_dependency(world):
    """The old fact can move only to a same-space engram that replaces it."""
    caller, old = await setup_note(world, "Advance 179 euro.")
    target = await save_as(caller, "personal", "merged", "Advance 196 euro.")
    result = await apply(
        caller.principal,
        [
            rewrite(target, "Advance 179 euro. Advance 196 euro."),
            rewrite(old, "Advance changed.", merged_into=target.id),
            PlannedAction(
                "link",
                "personal",
                engram_id=target.id,
                expected_version=target.version + 1,
                target_id=old.id,
                link_kind="supersedes",
            ),
        ],
    )
    assert result["status"] == "applied"
    actions = await actions_for(caller, result)
    blocked = await undo_actions(caller.principal, UUID(result["dream"]), actions[0].id)
    assert blocked["actions"][0]["outcome"] == "merge_still_uses_this"
    undone = await undo_actions(caller.principal, UUID(result["dream"]))
    assert all(a["outcome"] == "undone" for a in undone["actions"])


async def test_same_space_sources_only_and_owner_only(world):
    """Readable private evidence may not feed a shared engram."""
    caller, private = await setup_note(world)
    await save_as(caller, "team", "evidence", "Shared.")
    result = await apply(
        caller.principal,
        [
            PlannedAction(
                "create",
                "team",
                path="leak",
                body="A summary.",
                source_ids=(private.id,),
            )
        ],
    )
    assert result["reason_code"] == "source_space"
    bob = caller_for(world[1])
    with pytest.raises(DreamRefused, match="space_not_owned"):
        await DreamReader(bob.principal, "team").read()


async def test_caps_and_automatic_links(world, monkeypatch):
    """Count both content and inferred links; cold-start caps count rewrites."""
    caller, note = await setup_note(world)
    monkeypatch.setattr(get_settings().dream, "small_cap", 0)
    assert (await apply(caller.principal, [rewrite(note)]))[
        "reason_code"
    ] == "small_cap"
    monkeypatch.setattr(get_settings().dream, "max_actions", 1)
    result = await apply(
        caller.principal,
        [PlannedAction("create", "personal", path="topic", body=f"[[{note.path}]]")],
    )
    assert result["reason_code"] == "action_cap"


async def test_made_up_dream_all_kinds_and_reverse_undo(world):
    """A test-only dream covers creating, rewriting, linking and unlinking."""
    caller, note = await setup_note(world)
    target = await save_as(caller, "personal", "target", "Target.")
    source = await save_as(caller, "personal", "source", f"[[{target.path}]]")
    async with transaction_scope():
        await arm(caller.principal)
        old_link = await Link.objects().get(Link.from_engram_id == source.id)
    result = await apply(
        caller.principal,
        [
            PlannedAction("create", "personal", path="new", body="New topic."),
            rewrite(note),
            PlannedAction(
                "link",
                "personal",
                engram_id=note.id,
                expected_version=2,
                target_id=target.id,
                link_kind="about",
            ),
            PlannedAction(
                "unlink",
                "personal",
                engram_id=source.id,
                expected_version=source.version,
                link_id=old_link.id,
                link_version=old_link.version,
            ),
        ],
    )
    assert result["status"] == "applied"
    actions = await actions_for(caller, result)
    assert {a.kind for a in actions} == {"create", "rewrite", "link", "unlink"}
    result = await undo_actions(caller.principal, UUID(result["dream"]))
    assert [a["action"] for a in result["actions"]] == [
        str(a.id) for a in reversed(actions)
    ]
    assert all(a["outcome"] == "undone" for a in result["actions"])
    async with transaction_scope():
        assert await get_engram(caller.principal, "personal", "new") is None
        assert (await Link.objects().get(Link.id == old_link.id)).status == "active"


async def test_shared_visibility_and_writer_undo(world, graph):
    """A member sees and undoes only their own space's part of a dream."""
    caller, note = await setup_note(world)
    shared = await save_as(caller, "team", "shared", "Shared value 42.")
    await apply(caller.principal, [rewrite(note)])
    result = await apply(
        caller.principal, [rewrite(shared, "Shared value 42. Updated.", "team")]
    )
    bob = caller_for(world[1])
    async with transaction_scope():
        groups = await journal(bob.principal)
        assert len(groups) == 1
        assert set(groups[0]["spaces"]) == {"team"}
        assert len(groups[0]["actions"]) == 1
        assert await Dream.count() == 0
        assert await DreamAction.count() == 1
    result = await undo_actions(bob.principal, UUID(result["dream"]))
    assert len(result["actions"]) == 1
    assert result["actions"][0]["outcome"] == "undone"
    async with transaction_scope():
        assert (await get_engram(caller.principal, "personal", note.path)).version == 2


async def test_assistant_needs_two_calls_refuses_foreign_stale_and_reused_tokens(world):
    """Consent belongs to one person, exact action state and one successful call."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    staged_result = await maintain.undo(caller, "Undo it", dream=result["dream"])
    assert "token" in staged_result
    async with transaction_scope():
        assert (await get_engram(caller.principal, "personal", note.path)).version == 2
    with pytest.raises(MethodError, match="confirmation"):
        await maintain.undo(
            caller_for(world[1]),
            "Undo",
            dream=result["dream"],
            confirm=staged_result["token"],
        )
    await save_as(caller, "personal", note.path, "Later edit")
    with pytest.raises(MethodError, match="confirmation"):
        await maintain.undo(
            caller, "Undo", dream=result["dream"], confirm=staged_result["token"]
        )
    staged_result = await maintain.undo(caller, "Undo", dream=result["dream"])
    confirmed = await maintain.undo(
        caller, "Undo", dream=result["dream"], confirm=staged_result["token"]
    )
    assert confirmed["actions"][0]["outcome"] == "later_change"
    with pytest.raises(MethodError, match="already"):
        await maintain.undo(
            caller, "Undo", dream=result["dream"], confirm=staged_result["token"]
        )


async def test_expired_confirmation(world):
    """Even unchanged content cannot revive expired consent."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    expired = staged.stage(caller, "undo_dream", {"dream": result["dream"]}, now=1)[
        "token"
    ]
    with pytest.raises(MethodError, match="confirmation"):
        await maintain.undo(caller, "Undo", dream=result["dream"], confirm=expired)


async def test_late_check_undo_on_structural_failure(world, seed):
    """A structural failure discovered after embedding uses guarded undo."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    assert (await late_check(caller.principal, UUID(result["dream"])))[
        "status"
    ] == "checked"
    await seed.execute(
        "UPDATE dreams SET small_cap = 0 WHERE id = $1", UUID(result["dream"])
    )
    late = await late_check(caller.principal, UUID(result["dream"]))
    assert late["reason_code"] == "small_cap"
    assert late["actions"][0]["outcome"] == "undone"


async def test_catch_up_counts_without_text(world):
    """Dream activity includes only per-space counts and how to undo."""
    caller, note = await setup_note(world)
    since = datetime.now().astimezone()
    await apply(caller.principal, [rewrite(note)])
    result = await find.catch_up(caller, "What changed", since=since.isoformat())
    assert result["events"] == []
    assert result["dreams"][0]["spaces"] == {"personal": {"rewrite": 1}}
    assert "Jan" not in str(result) and "appointment" not in str(result)
    assert "undo" in result["dreams"][0]
    assert "dreams" not in await find.catch_up(
        caller, "Future", since=(utc_now() + timedelta(days=1)).isoformat()
    )


async def test_web_journal_and_viewer_cannot_undo(api, world, graph):
    """The web routes enforce membership, write rights and CSRF."""
    caller, note = await setup_note(world, "Shared 42", "team")
    result = await apply(
        caller.principal, [rewrite(note, "Shared 42. Updated.", "team")]
    )
    _login(api, world[1])
    response = await api.get("/api/dreams")
    assert response.status_code == 200
    assert response.json()["dreams"][0]["can_undo"]
    assert (
        await api.post("/api/dreams/undo", json={"dream": result["dream"]})
    ).status_code == 403
    await graph.set_role(world[1], world[2], "viewer")
    response = await api.post(
        "/api/dreams/undo",
        json={"dream": result["dream"]},
        headers={"X-Reef-Csrf": "1"},
    )
    assert response.status_code == 404
    assert not (await api.get("/api/dreams")).json()["dreams"][0]["can_undo"]


async def test_unarmed_and_foreign_action_rows_hidden(probe, world):
    """Ordinary-role SQL cannot see the journal without the correct membership."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    assert result["status"] == "applied"
    assert await probe.fetch("SELECT * FROM dreams") == []
    assert await probe.fetch("SELECT * FROM dream_actions") == []
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(world[1].id)
        )
        assert await probe.fetch("SELECT * FROM dream_actions") == []
