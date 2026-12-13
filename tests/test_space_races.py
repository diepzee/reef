"""Two requests at the same moment must not leave a space in a wrong state.

Each test opens two database connections and holds one of them part-way
through its work. Nothing sleeps to get the timing right: the tests ask the
database which connection is waiting for which (``pg_blocking_pids``), or
commit the other connection at one exact point in the code.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable

import asyncpg
import pytest
import pytest_asyncio

from reef import account, spaces
from reef.access import Principal
from reef.account import delete_account_rows
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import save_engram
from reef.models import AccessKind, Space
from reef.spaces import SpaceError, create_space, delete_space
from reef.usage import record, refresh_activation


def principal_for(person) -> Principal:
    """Build the principal a signed-in person acts as.

    :param person: a seeded person
    :returns: their principal
    """
    return Principal(person_id=person.id, email=person.email)


@pytest_asyncio.fixture
async def other() -> AsyncIterator[asyncpg.Connection]:
    """Yield the second connection: the request that is held part-way.

    :returns: an open connection as the suite's role, closed on teardown
    """
    connection = await asyncpg.connect(get_settings().database.test_url)
    try:
        yield connection
    finally:
        await connection.close()


async def act_as(connection: asyncpg.Connection, person) -> None:
    """Arm a raw connection's open transaction as one person.

    :param connection: a connection inside a transaction
    :param person: who the transaction acts as
    """
    await connection.execute(
        "SELECT set_config('app.person_id', $1, true)", str(person.id)
    )


async def waits_for(
    observer: asyncpg.Connection, holder: int, pending: asyncio.Task
) -> bool:
    """Report whether the pending work came to wait for the holder's locks.

    :param observer: a connection that takes part in neither request
    :param holder: the backend process id of the request holding the locks
    :param pending: the other request, running as a task
    :returns: True once the database reports the wait; False if the task
        finished without ever waiting
    """
    async with asyncio.timeout(10):
        while not pending.done():
            if await observer.fetchval(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE $1 = ANY (pg_blocking_pids(pid))",
                holder,
            ):
                return True
            await asyncio.sleep(0.01)
    return False


async def in_transaction(work: Awaitable):
    """Run one request's work in its own transaction, as a route would.

    :param work: the coroutine to await inside the transaction
    :returns: what the work returns
    """
    async with transaction_scope():
        return await work


async def test_admission_waits_for_a_deletion_and_is_then_refused(
    household, graph, seed, other
) -> None:
    """An admission that meets a deletion under way is refused, without an error."""
    solo = await graph.shared_space("solo", household["wouter"])
    admitter = await asyncpg.connect(get_settings().database.test_url)
    try:
        async with admitter.transaction():
            await act_as(admitter, household["wouter"])
            async with other.transaction():
                await act_as(other, household["wouter"])
                # What delete_space does first.
                await other.execute(
                    "SELECT 1 FROM spaces WHERE id = $1 FOR UPDATE", solo.id
                )
                pending = asyncio.create_task(
                    admitter.fetchval(
                        "SELECT reef_admit_member($1, $2, 'solo', 'member')",
                        solo.id,
                        household["partner"].id,
                    )
                )
                assert await waits_for(seed, other.get_server_pid(), pending)
                await other.execute("DELETE FROM spaces WHERE id = $1", solo.id)
            assert await pending is None
    finally:
        await admitter.close()
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM memberships WHERE person_id = $1",
            household["partner"].id,
        )
        == 2
    )


async def test_deletion_counts_an_admission_that_is_under_way(
    household, graph, seed, other
) -> None:
    """A space is not deleted with a member whose admission had not committed."""
    solo = await graph.shared_space("solo", household["wouter"])
    owner = principal_for(household["wouter"])
    async with other.transaction():
        await act_as(other, household["wouter"])
        assert await other.fetchval(
            "SELECT reef_admit_member($1, $2, 'solo', 'member')",
            solo.id,
            household["partner"].id,
        )
        pending = asyncio.create_task(in_transaction(delete_space(owner, "solo")))
        assert await waits_for(seed, other.get_server_pid(), pending)
    with pytest.raises(SpaceError, match="still has 1 other member"):
        await pending
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM memberships WHERE space_id = $1", solo.id
        )
        == 2
    )


async def test_account_deletion_sees_a_space_handed_over_meanwhile(
    household, seed, other
) -> None:
    """A space handed to someone who is deleting their account survives them."""
    shared = household["shared"]
    async with other.transaction():
        await act_as(other, household["wouter"])
        assert await other.fetchval(
            "SELECT reef_transfer_space_ownership($1, $2)",
            shared.id,
            household["partner"].id,
        )
        pending = asyncio.create_task(
            in_transaction(delete_account_rows(principal_for(household["partner"])))
        )
        assert await waits_for(seed, other.get_server_pid(), pending)
    deletion = await pending
    assert deletion.transferred_spaces == ["household"]
    assert (
        await seed.fetchval(
            "SELECT owner_person_id FROM spaces WHERE id = $1", shared.id
        )
        == household["wouter"].id
    )


async def test_account_deletion_counts_an_admission_that_is_under_way(
    household, graph, seed, other
) -> None:
    """A sole owner's space is handed to a member admitted at that moment."""
    solo = await graph.shared_space("solo", household["wouter"])
    async with other.transaction():
        await act_as(other, household["wouter"])
        assert await other.fetchval(
            "SELECT reef_admit_member($1, $2, 'solo', 'member')",
            solo.id,
            household["partner"].id,
        )
        pending = asyncio.create_task(
            in_transaction(delete_account_rows(principal_for(household["wouter"])))
        )
        assert await waits_for(seed, other.get_server_pid(), pending)
    deletion = await pending
    assert sorted(deletion.transferred_spaces) == ["household", "solo"]
    assert (
        await seed.fetchval("SELECT owner_person_id FROM spaces WHERE id = $1", solo.id)
        == household["partner"].id
    )


async def test_account_deletion_chooses_again_when_the_successor_vanishes(
    household, graph, seed, monkeypatch
) -> None:
    """A successor whose person row vanishes before the transfer is passed over.

    This does not run two account deletions. The successor is deleted through
    the seeding connection, committed, at the one point between choosing them
    and the transfer. It shows the second choice, not how a deletion that is
    still under way behaves: the transfer waits for that one, and fails on
    the foreign key if it commits.
    """
    third = await graph.person("third@example.test", "Third")
    await graph.add_membership(third, household["shared"], "member")
    transfer = Space.raw

    def vanish_first(sql: str, *args):
        """Delete the chosen successor's account just before the first transfer.

        :param sql: the statement the code under test runs
        :param args: its arguments
        :returns: the query, unchanged
        """
        query = transfer(sql, *args)
        if "reef_transfer_space_ownership" not in sql:
            return query

        async def run() -> list[dict]:
            """Commit the other deletion, then run the transfer.

            :returns: the transfer's result
            """
            monkeypatch.setattr(account.Space, "raw", transfer)
            await seed.execute("DELETE FROM spaces WHERE owner_person_id = $1", args[1])
            await seed.execute("DELETE FROM persons WHERE id = $1", args[1])
            return await query

        return run()

    monkeypatch.setattr(account.Space, "raw", vanish_first)
    deletion = await in_transaction(
        delete_account_rows(principal_for(household["wouter"]))
    )
    assert deletion.transferred_spaces == ["household"]
    owner = await seed.fetchval(
        "SELECT owner_person_id FROM spaces WHERE id = $1", household["shared"].id
    )
    assert owner in {household["partner"].id, third.id}
    assert await seed.fetchval("SELECT count(*) FROM persons") == 1


async def test_account_deletion_does_not_wait_for_a_space_it_does_not_own(
    household, seed, other, monkeypatch
) -> None:
    """A deletion and a hand-over to the same person do not wait for each other.

    The owner's transfer holds the space and waits for the person row the
    deletion holds. The deletion must not ask for that space: it is not the
    person's own. If it did, each would wait for the other until Postgres
    aborted one.
    """
    partner = principal_for(household["partner"])
    held, release = asyncio.Event(), asyncio.Event()
    holder: list[int] = []
    read_aliases = account.alias_map

    async def pause(principal: Principal) -> dict:
        """Stop the deletion once it holds the person row and has read its spaces.

        :param principal: the person being deleted
        :returns: their aliases
        """
        holder.append((await Space.raw("SELECT pg_backend_pid() AS pid"))[0]["pid"])
        held.set()
        await release.wait()
        return await read_aliases(principal)

    monkeypatch.setattr(account, "alias_map", pause)
    deleting = asyncio.create_task(in_transaction(delete_account_rows(partner)))
    await held.wait()
    transaction = other.transaction()
    await transaction.start()
    await act_as(other, household["wouter"])
    handing_over = asyncio.create_task(
        other.fetchval(
            "SELECT reef_transfer_space_ownership($1, $2)",
            household["shared"].id,
            partner.person_id,
        )
    )
    assert await waits_for(seed, holder[0], handing_over)
    release.set()
    async with asyncio.timeout(10):
        deletion = await deleting
    assert deletion.transferred_spaces == []
    # The person is gone, so the hand-over fails; nothing of it is kept.
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await handing_over
    await transaction.rollback()
    assert (
        await seed.fetchval(
            "SELECT owner_person_id FROM spaces WHERE id = $1", household["shared"].id
        )
        == household["wouter"].id
    )
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM memberships WHERE space_id = $1",
            household["shared"].id,
        )
        == 1
    )


async def test_account_deletion_fails_when_an_owned_space_cannot_be_locked(
    household, graph, seed
) -> None:
    """An owned space that cannot be locked stops the deletion; nothing changes.

    Row security lets only a full member lock a space. An owner who is a
    viewer cannot happen through the application, so it is seeded here.
    Going on without the lock would delete the space with the person.
    """
    await graph.set_role(household["wouter"], household["shared"], "viewer")
    before = {
        table: await seed.fetch(f"SELECT * FROM {table} ORDER BY id")
        for table in ("persons", "spaces", "memberships")
    }
    with pytest.raises(SpaceError, match="could not lock 'household'"):
        await in_transaction(delete_account_rows(principal_for(household["wouter"])))
    for table, rows in before.items():
        assert await seed.fetch(f"SELECT * FROM {table} ORDER BY id") == rows


async def test_removal_keeps_an_invitee_admitted_elsewhere_meanwhile(
    household, graph, seed, other
) -> None:
    """Removing an unused invitation does not erase a person someone else admits."""
    invitee = await graph.person("invitee@example.test", "Invitee")
    await graph.add_membership(invitee, household["shared"], "member")
    second = await graph.shared_space("second", household["partner"])
    remover = await asyncpg.connect(get_settings().database.test_url)
    try:
        async with remover.transaction():
            await act_as(remover, household["wouter"])
            async with other.transaction():
                await act_as(other, household["partner"])
                assert await other.fetchval(
                    "SELECT reef_admit_member($1, $2, 'second', 'member')",
                    second.id,
                    invitee.id,
                )
                pending = asyncio.create_task(
                    remover.fetchrow(
                        "SELECT * FROM reef_remove_member($1, $2)",
                        household["shared"].id,
                        invitee.id,
                    )
                )
                assert await waits_for(seed, other.get_server_pid(), pending)
            assert tuple(await pending) == (True, False)
    finally:
        await remover.close()
    assert [
        row["space_id"]
        for row in await seed.fetch(
            "SELECT space_id FROM memberships WHERE person_id = $1", invitee.id
        )
    ] == [second.id]


async def test_a_second_request_for_the_same_name_creates_no_twin(
    household, seed, other, monkeypatch
) -> None:
    """Two requests for one new space leave one space, not a suffixed twin."""
    owner = household["wouter"]
    transaction = other.transaction()
    await transaction.start()
    await act_as(other, owner)
    space_id = await other.fetchval(
        "INSERT INTO spaces (id, slug, kind, owner_person_id) "
        "VALUES (gen_random_uuid(), 'garden', 'shared', $1) RETURNING id",
        owner.id,
    )
    assert await other.fetchval(
        "SELECT reef_admit_member($1, $2, 'garden', 'member')", space_id, owner.id
    )
    check = spaces._alias_taken

    async def commit_after_check(person_id, alias) -> bool:
        """Let the first request commit just after the second has checked.

        :param person_id: whose names are checked
        :param alias: the name asked for
        :returns: what the check found
        """
        taken = await check(person_id, alias)
        await transaction.commit()
        return taken

    monkeypatch.setattr(spaces, "_alias_taken", commit_after_check)
    with pytest.raises(SpaceError, match="already have a space called 'garden'"):
        await in_transaction(create_space(principal_for(owner), "garden"))
    assert [
        row["alias"]
        for row in await seed.fetch(
            "SELECT alias FROM memberships WHERE person_id = $1 "
            "AND alias LIKE 'garden%'",
            owner.id,
        )
    ] == ["garden"]
    assert await seed.fetchval("SELECT count(*) FROM spaces WHERE slug = 'garden'") == 1


async def hidden_usage(seed: asyncpg.Connection, person, space) -> dict[str, int]:
    """Count one person's stored usage rows about one space's engrams.

    :param seed: the connection that row security does not bind
    :param person: whose rows
    :param space: the space the engrams are in
    :returns: the number of rows per usage table
    """
    return {
        table: await seed.fetchval(
            f"SELECT count(*) FROM {table} u JOIN engrams e ON e.id = u.engram_id "
            "WHERE u.person_id = $1 AND e.space_id = $2",
            person.id,
            space.id,
        )
        for table in ("engram_access", "engram_heat")
    }


@pytest_asyncio.fixture
async def shared_engram(household):
    """Give the shared space one engram, written by its owner.

    :param household: two members and their spaces
    :returns: the engram
    """
    return await in_transaction(
        save_engram(
            principal_for(household["wouter"]), "household", "a.md", "a", message=""
        )
    )


async def test_removal_waits_for_a_use_being_recorded(
    household, shared_engram, seed, other
) -> None:
    """A use not committed yet is erased by the removal that meets it."""
    partner = principal_for(household["partner"])
    recorded, release = asyncio.Event(), asyncio.Event()
    holder: list[int] = []

    async def use() -> None:
        """Record one use and keep the transaction open until released."""
        async with transaction_scope():
            await record(partner, shared_engram.id, AccessKind.READ)
            holder.append((await Space.raw("SELECT pg_backend_pid() AS pid"))[0]["pid"])
            recorded.set()
            await release.wait()

    using = asyncio.create_task(use())
    await recorded.wait()
    async with other.transaction():
        await act_as(other, household["wouter"])
        pending = asyncio.create_task(
            other.fetchrow(
                "SELECT * FROM reef_remove_member($1, $2)",
                household["shared"].id,
                partner.person_id,
            )
        )
        waited = await waits_for(seed, holder[0], pending)
        release.set()
        await using
        assert tuple(await pending) == (True, False)
    assert waited, "the removal did not wait for the use being recorded"
    assert await hidden_usage(seed, household["partner"], household["shared"]) == {
        "engram_access": 0,
        "engram_heat": 0,
    }


async def test_a_use_is_not_recorded_while_its_author_is_being_removed(
    household, shared_engram, seed, other
) -> None:
    """A use that meets a removal under way writes nothing, and does not wait."""
    partner = principal_for(household["partner"])
    async with other.transaction():
        await act_as(other, household["wouter"])
        assert tuple(
            await other.fetchrow(
                "SELECT * FROM reef_remove_member($1, $2)",
                household["shared"].id,
                partner.person_id,
            )
        ) == (True, False)
        async with asyncio.timeout(10):
            await in_transaction(record(partner, shared_engram.id, AccessKind.READ))
    assert await hidden_usage(seed, household["partner"], household["shared"]) == {
        "engram_access": 0,
        "engram_heat": 0,
    }


async def test_a_use_is_recorded_again_once_a_removal_is_rolled_back(
    household, shared_engram, seed, other
) -> None:
    """A removal that did not happen leaves nothing behind that stops recording."""
    partner = principal_for(household["partner"])
    transaction = other.transaction()
    await transaction.start()
    await act_as(other, household["wouter"])
    await other.fetchrow(
        "SELECT * FROM reef_remove_member($1, $2)",
        household["shared"].id,
        partner.person_id,
    )
    await transaction.rollback()
    await in_transaction(record(partner, shared_engram.id, AccessKind.READ))
    assert await hidden_usage(seed, household["partner"], household["shared"]) == {
        "engram_access": 1,
        "engram_heat": 0,
    }


async def test_activation_refresh_waits_for_a_removal(
    household, shared_engram, seed, other
) -> None:
    """An activation computed during a removal is not left behind, hidden."""
    partner = principal_for(household["partner"])
    await in_transaction(record(partner, shared_engram.id, AccessKind.READ))
    async with other.transaction():
        await act_as(other, household["wouter"])
        assert tuple(
            await other.fetchrow(
                "SELECT * FROM reef_remove_member($1, $2)",
                household["shared"].id,
                partner.person_id,
            )
        ) == (True, False)
        pending = asyncio.create_task(in_transaction(refresh_activation(partner)))
        waited = await waits_for(seed, other.get_server_pid(), pending)
    await pending
    assert waited, "the refresh did not wait for the removal"
    assert await hidden_usage(seed, household["partner"], household["shared"]) == {
        "engram_access": 0,
        "engram_heat": 0,
    }


async def test_the_app_role_may_take_every_lock(
    household, shared_engram, graph, probe
) -> None:
    """The locks need rights the constrained role really has, for each role.

    The suite's own role owns the tables, so it would lock them whatever the
    grants say. A viewer is used for the membership lock, because a viewer's
    reads are recorded too.
    """
    await graph.set_role(household["partner"], household["shared"], "viewer")
    async with probe.transaction():
        await act_as(probe, household["wouter"])
        assert await probe.fetchval(
            "SELECT 1 FROM persons WHERE id = $1 FOR UPDATE", household["wouter"].id
        )
        assert (
            await probe.fetchval(
                "SELECT owner_person_id FROM spaces WHERE id = $1 FOR UPDATE",
                household["shared"].id,
            )
            == household["wouter"].id
        )
    async with probe.transaction():
        await act_as(probe, household["partner"])
        assert (
            await probe.fetchval(
                "SELECT count(*) FROM (SELECT 1 FROM memberships m JOIN engrams e "
                "ON e.space_id = m.space_id WHERE e.id = $1 AND m.person_id = $2 "
                "FOR KEY SHARE OF m SKIP LOCKED) AS member",
                shared_engram.id,
                household["partner"].id,
            )
            == 1
        )
        assert (
            len(
                await probe.fetch(
                    "SELECT 1 FROM memberships WHERE person_id = $1 FOR KEY SHARE",
                    household["partner"].id,
                )
            )
            == 2
        )
