"""What a person used lately, as Home shows it."""

from uuid import UUID

from conftest import _login, caller_for, save_as, store_as

from reef import usage
from reef.db import transaction_scope
from reef.methods.artifacts import keep_artifact
from reef.models import AccessKind


async def use(person, kind: str, item: UUID, times: int = 1) -> None:
    """Use one thing as its reader does.

    :param person: who
    :param kind: ``engram``, ``file`` or ``artifact``
    :param item: its id
    :param times: how often
    """
    async with transaction_scope():
        for _ in range(times):
            await usage.record(
                caller_for(person).principal, item, AccessKind.READ, kind=kind
            )


async def used(api, person) -> list[dict]:
    """Ask for the row on Home.

    :param api: the web client
    :param person: who is signed in
    :returns: its items
    """
    _login(api, person)
    answer = await api.get("/api/used-lately")
    assert answer.status_code == 200
    return answer.json()["items"]


async def test_all_three_kinds_come_in_one_order(api, world, seed):
    """Most used first, whatever the kind, each with what its link needs."""
    alice, _, _ = world
    engram = await save_as(caller_for(alice), "team", "tram.md", "x", title="Trams")
    file = await store_as(
        caller_for(alice), "team", "times.pdf", b"x", "application/pdf", "Times"
    )
    kept = await keep_artifact(
        caller_for(alice),
        "",
        "team",
        kind="html",
        title="Chart",
        description="A chart",
        source="<p>one</p>",
    )
    await seed.execute("DELETE FROM engram_access")
    await use(alice, "artifact", UUID(kept["artifact"]), 3)
    await use(alice, "file", file.id, 2)
    await use(alice, "engram", engram.id)
    assert await used(api, alice) == [
        {
            "kind": "artifact",
            "space": "team",
            "id": kept["artifact"],
            "title": "Chart",
            "artifact_kind": "html",
        },
        {
            "kind": "file",
            "space": "team",
            "key": file.object_key,
            "filename": "times.pdf",
            "mime": "application/pdf",
        },
        {"kind": "engram", "space": "team", "path": "tram.md", "title": "Trams"},
    ]


async def test_old_use_gives_way_to_new_use(api, world, seed):
    """More uses long ago count for less than one today."""
    alice, _, _ = world
    old = await save_as(caller_for(alice), "team", "old.md", "x")
    new = await save_as(caller_for(alice), "team", "new.md", "x")
    await seed.execute("DELETE FROM engram_access")
    await use(alice, "engram", old.id, 5)
    await seed.execute(
        "UPDATE engram_access SET accessed_at = accessed_at - interval '90 days'"
    )
    await use(alice, "engram", new.id)
    assert [item["path"] for item in await used(api, alice)] == ["new.md", "old.md"]


async def test_the_row_is_private_and_short(api, world):
    """Six at most; another member of the space sees only their own use."""
    alice, bob, _ = world
    for number in range(8):
        await save_as(caller_for(alice), "team", f"{number}.md", "x")
    assert len(await used(api, alice)) == 6
    assert await used(api, bob) == []


async def test_reefs_own_engrams_stay_out(api, world, seed):
    """An assistant reads the persona in every conversation."""
    alice, _, _ = world
    persona = await save_as(
        caller_for(alice), "personal", "meta/x.md", "x", allow_protected=True
    )
    await seed.execute("DELETE FROM engram_access")
    await use(alice, "engram", persona.id, 5)
    assert await used(api, alice) == []


async def test_what_is_out_of_reach_leaves_the_row(api, world, seed):
    """Leaving a space takes its things out, and so does deleting one."""
    alice, bob, team = world
    engram = await save_as(caller_for(alice), "team", "tram.md", "x")
    await use(bob, "engram", engram.id)
    assert len(await used(api, bob)) == 1
    await seed.execute(
        "DELETE FROM memberships WHERE person_id = $1 AND space_id = $2",
        bob.id,
        team.id,
    )
    assert await used(api, bob) == []


async def test_it_needs_a_sign_in(api, world):
    """Like everything else about a person."""
    assert (await api.get("/api/used-lately")).status_code == 401
