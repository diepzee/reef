"""The shared row of every engram, file and artifact, kept by the database.

See :mod:`reef.item_schema`. Every test compares ``items`` with the three
tables it covers, so a way of adding or deleting that forgets it fails here.
"""

from uuid import uuid4

import asyncpg
import pytest
from conftest import MemoryStore, caller_for
from test_artifact_storage import arm_raw, seed_artifact, seed_engram

from reef.account import delete_account_rows
from reef.artifacts import delete_artifact, save_artifact
from reef.attachments import add_attachment, delete_attachment
from reef.db import transaction_scope
from reef.engrams import delete_engram, save_engram
from reef.spaces import delete_space

THINGS = """
    SELECT id, space_id, 'engram' AS kind FROM engrams
    UNION ALL SELECT id, space_id, 'file' FROM attachments
    UNION ALL SELECT id, space_id, 'artifact' FROM artifacts
"""


async def rows(connection: asyncpg.Connection, query: str) -> set[tuple]:
    """Read ids, spaces and kinds.

    :param connection: the connection, whose rights decide what is seen
    :param query: a query for ``id``, ``space_id`` and ``kind``
    :returns: the rows
    """
    return {
        (row["id"], row["space_id"], row["kind"])
        for row in await connection.fetch(query)
    }


async def agree(connection: asyncpg.Connection) -> set[tuple]:
    """Check that the items are exactly the things, as this connection sees both.

    :param connection: the connection
    :returns: the items
    """
    items = await rows(connection, "SELECT id, space_id, kind FROM items")
    assert items == await rows(connection, THINGS)
    return items


async def seed_file(seed: asyncpg.Connection, space):
    """Store a file's row past the policies.

    :param seed: a connection that bypasses the policies
    :param space: the space that holds it
    :returns: its id
    """
    file_id = uuid4()
    await seed.execute(
        "INSERT INTO attachments (id, space_id, object_key, mime, byte_size, description) "
        "VALUES ($1, $2, $3, 'text/plain', 1, 'A note')",
        file_id,
        space.id,
        f"attachments/{file_id}",
    )
    return file_id


async def seed_all(seed: asyncpg.Connection, space) -> dict:
    """Store one of each kind in a space.

    :param seed: a connection that bypasses the policies
    :param space: the space
    :returns: the ids by kind
    """
    made = await seed_artifact(seed, space)
    return {
        "artifact": made["artifact"],
        "engram": made["engram"],
        "file": await seed_file(seed, space),
    }


async def test_saving_and_deleting_through_the_app_keeps_the_items(household, seed):
    """Each kind gets an item when it is saved and loses it when it goes."""
    person, store = caller_for(household["wouter"]).principal, MemoryStore()
    async with transaction_scope():
        await save_engram(person, "household", "bins.md", "Out on Monday.", message="x")
        artifact = await save_artifact(
            person,
            "household",
            title="Bins",
            kind="markdown",
            source="# Bins",
            description="When the bins go out",
            message="Kept",
            channel="assistant",
        )
    file = await add_attachment(
        person, "household", b"hello", "text/plain", description="A note", store=store
    )
    assert {kind for _, _, kind in await agree(seed)} == {"engram", "file", "artifact"}
    async with transaction_scope():
        await delete_engram(person, "household", "bins.md")
        await delete_artifact(person, "household", str(artifact.id))
    await delete_attachment(person, "household", file.object_key, store)
    assert await agree(seed) == set()


async def test_a_thing_that_moves_takes_its_item_along(household, seed):
    """The item follows to the other space."""
    ids = await seed_all(seed, household["w_personal"])
    for table in ("engrams", "attachments", "artifacts"):
        await seed.execute(f"UPDATE {table} SET space_id = $1", household["shared"].id)
    assert {(key, space) for key, space, _ in await agree(seed)} == {
        (key, household["shared"].id) for key in ids.values()
    }


async def test_deleting_a_space_or_an_account_leaves_no_item(household, graph, seed):
    """Neither leaves the item of something that is gone."""
    cabin = await graph.shared_space("cabin", household["wouter"])
    for space in (cabin, household["w_personal"], household["p_personal"]):
        await seed_all(seed, space)
    person = caller_for(household["wouter"]).principal
    async with transaction_scope():
        await delete_space(person, "cabin")
    left = {space for _, space, _ in await agree(seed)}
    assert left == {household["w_personal"].id, household["p_personal"].id}
    async with transaction_scope():
        await delete_account_rows(person)
    assert {space for _, space, _ in await agree(seed)} == {household["p_personal"].id}


async def test_a_person_sees_the_items_of_what_they_see(household, graph, seed, probe):
    """With production's rights: both spaces of one person, never another's."""
    viewer = await graph.person("viewer@example.test", "Viewer")
    await seed.execute(
        "INSERT INTO memberships (person_id, space_id, role, alias) "
        "VALUES ($1, $2, 'viewer', 'household')",
        viewer.id,
        household["shared"].id,
    )
    for name in ("shared", "w_personal", "p_personal"):
        await seed_all(seed, household[name])
    assert await agree(probe) == set()
    for person, spaces in (
        ("wouter", {"shared", "w_personal"}),
        ("partner", {"shared", "p_personal"}),
        (None, {"shared"}),
    ):
        async with probe.transaction():
            await arm_raw(probe, household[person] if person else viewer)
            seen = await agree(probe)
        assert {space for _, space, _ in seen} == {household[s].id for s in spaces}


async def test_a_dream_sees_no_items_of_engrams_outside_its_space(
    household, seed, probe
):
    """The limit on what a dream may see holds for the items too."""
    await seed_all(seed, household["shared"])
    await seed_all(seed, household["w_personal"])
    async with probe.transaction():
        await arm_raw(probe, household["wouter"])
        await probe.execute(
            "SELECT set_config('app.dream_id', $1, true), "
            "set_config('app.dream_space_id', $2, true)",
            str(uuid4()),
            str(household["w_personal"].id),
        )
        seen = await agree(probe)
    assert {space for _, space, kind in seen if kind == "engram"} == {
        household["w_personal"].id
    }


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO items (id, space_id, kind) SELECT gen_random_uuid(), space_id, kind FROM items LIMIT 1",
        "UPDATE items SET kind = 'file'",
        "DELETE FROM items",
    ],
)
async def test_nobody_writes_an_item_by_hand(household, seed, probe, statement):
    """Only the database's own triggers do, whatever rights a person has."""
    await seed_engram(seed, household["w_personal"], "a.md")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with probe.transaction():
            await arm_raw(probe, household["wouter"])
            await probe.execute(statement)
    await agree(seed)


async def test_a_write_that_reaches_nothing_changes_no_item(
    household, graph, seed, probe
):
    """A policy that hides a row from a write raises nothing, so the
    transaction commits. The items must not have moved or gone."""
    viewer = await graph.person("viewer@example.test", "Viewer")
    await seed.execute(
        "INSERT INTO memberships (person_id, space_id, role, alias) "
        "VALUES ($1, $2, 'viewer', 'household')",
        viewer.id,
        household["shared"].id,
    )
    await seed_all(seed, household["shared"])
    await seed_all(seed, household["p_personal"])
    before = await agree(seed)
    async with probe.transaction():
        await arm_raw(probe, viewer)
        for table in ("engrams", "attachments", "artifacts"):
            for statement in (
                f"UPDATE {table} SET space_id = space_id",
                f"DELETE FROM {table}",
            ):
                assert (await probe.execute(statement)).endswith(" 0")
    assert await agree(seed) == before
