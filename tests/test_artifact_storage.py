"""Artifacts in storage: who may touch them, versions, deletion and export.

An artifact is something an assistant made, such as a page or a chart. It is
kept beside engrams and never becomes one: see
``docs/specs/2026-12-23-artifacts-design.md``.
"""

from uuid import UUID, uuid4

import asyncpg
import pytest
from test_migration_chain import build_by_migrating, drop_database

from reef.config import get_settings

ARTIFACT_TABLES = ("artifacts", "artifact_versions", "artifact_sources")


async def seed_artifact(seed: asyncpg.Connection, space, author=None) -> dict:
    """Store an artifact with one version, one engram and one source.

    Written past the policies, so a test about access does not depend on the
    code that saves artifacts.

    :param seed: a connection that bypasses the policies
    :param space: the space that holds it
    :param author: who made the version
    :returns: the ids, keyed ``artifact``, ``version``, ``engram`` and ``source``
    """
    ids = {name: uuid4() for name in ("artifact", "version", "engram", "source")}
    await seed.execute(
        "INSERT INTO artifacts (id, space_id, title, kind, description, version) "
        "VALUES ($1, $2, 'Budget chart', 'html', 'Spending per month', 1)",
        ids["artifact"],
        space.id,
    )
    await seed.execute(
        "INSERT INTO artifact_versions "
        "(id, artifact_id, number, title, description, source, message, author_id, channel) "
        "VALUES ($1, $2, 1, 'Budget chart', 'Spending per month', '<p>1</p>', "
        "'Kept', $3, 'assistant')",
        ids["version"],
        ids["artifact"],
        author.id if author else None,
    )
    ids["engram"] = await seed_engram(seed, space, "budget.md")
    await seed.execute(
        "INSERT INTO artifact_sources (id, artifact_version_id, engram_id, engram_version) "
        "VALUES ($1, $2, $3, 1)",
        ids["source"],
        ids["version"],
        ids["engram"],
    )
    return ids


async def seed_engram(seed: asyncpg.Connection, space, path: str) -> UUID:
    """Store an engram past the policies.

    :param seed: a connection that bypasses the policies
    :param space: the space that holds it
    :param path: its path
    :returns: its id
    """
    engram_id = uuid4()
    await seed.execute(
        "INSERT INTO engrams (id, space_id, path, title, tags, body, version) "
        "VALUES ($1, $2, $3, 'Budget', '{}', 'Rent is 900.', 1)",
        engram_id,
        space.id,
        path,
    )
    return engram_id


async def arm_raw(connection: asyncpg.Connection, person) -> None:
    """Name the person a raw connection acts for, until its transaction ends.

    :param connection: an open connection, inside a transaction
    :param person: the person
    """
    await connection.execute(
        "SELECT set_config('app.person_id', $1, true)", str(person.id)
    )


async def visible(connection: asyncpg.Connection, ids: dict) -> list[int]:
    """Count the rows a connection sees of one artifact, asking by id.

    :param connection: the connection
    :param ids: what :func:`seed_artifact` returned
    :returns: the counts for the artifact, its version and its source
    """
    return [
        await connection.fetchval(f"SELECT count(*) FROM {table} WHERE id = $1", key)
        for table, key in zip(
            ARTIFACT_TABLES, (ids["artifact"], ids["version"], ids["source"])
        )
    ]


async def totals(connection: asyncpg.Connection) -> list[int]:
    """Count every row a connection sees in the three tables.

    :param connection: the connection
    :returns: one count per table
    """
    return [
        await connection.fetchval(f"SELECT count(*) FROM {table}")
        for table in ARTIFACT_TABLES
    ]


async def test_a_member_reads_and_an_outsider_does_not(probe, seed, world, graph):
    """Membership of the space decides, also when the id is known."""
    _, bob, team = world
    outsider = await graph.person("eve@x.com", "Eve")
    await graph.personal_space(outsider)
    ids = await seed_artifact(seed, team)
    async with probe.transaction():
        await arm_raw(probe, bob)
        assert await visible(probe, ids) == [1, 1, 1]
    async with probe.transaction():
        await arm_raw(probe, outsider)
        assert await visible(probe, ids) == [0, 0, 0]
        assert await totals(probe) == [0, 0, 0]


async def test_an_unarmed_connection_sees_nothing(probe, seed, world):
    """A connection that forgot to say who it is for gets no rows."""
    _, _, team = world
    ids = await seed_artifact(seed, team)
    assert await visible(probe, ids) == [0, 0, 0]


async def test_a_viewer_reads_and_cannot_write(probe, seed, world, graph):
    """A viewer sees all three tables and can change none of them."""
    _, bob, team = world
    ids = await seed_artifact(seed, team)
    other = await seed_engram(seed, team, "other.md")
    await graph.set_role(bob, team, "viewer")
    inserts = (
        (
            (
                "INSERT INTO artifacts (id, space_id, title, kind, description, version) "
                "VALUES ($1, $2, 't', 'html', 'd', 1)"
            ),
            (uuid4(), team.id),
        ),
        (
            (
                "INSERT INTO artifact_versions "
                "(id, artifact_id, number, title, description, source, message) "
                "VALUES ($1, $2, 2, 't', 'd', 's', 'm')"
            ),
            (uuid4(), ids["artifact"]),
        ),
        (
            (
                "INSERT INTO artifact_sources "
                "(id, artifact_version_id, engram_id, engram_version) "
                "VALUES ($1, $2, $3, 1)"
            ),
            (uuid4(), ids["version"], other),
        ),
    )
    for statement, values in inserts:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await arm_raw(probe, bob)
                await probe.execute(statement, *values)
    async with probe.transaction():
        await arm_raw(probe, bob)
        assert await visible(probe, ids) == [1, 1, 1]
        assert await probe.execute("UPDATE artifacts SET title = 'x'") == "UPDATE 0"
        for table in reversed(ARTIFACT_TABLES):
            assert await probe.execute(f"DELETE FROM {table}") == "DELETE 0"
    assert await totals(seed) == [1, 1, 1]


async def test_a_member_writes_all_three(probe, seed, world):
    """The refusals above are about the role, not about the statements."""
    _, bob, team = world
    ids = await seed_artifact(seed, team)
    other = await seed_engram(seed, team, "other.md")
    async with probe.transaction():
        await arm_raw(probe, bob)
        await probe.execute("UPDATE artifacts SET version = 2")
        version = uuid4()
        await probe.execute(
            "INSERT INTO artifact_versions "
            "(id, artifact_id, number, title, description, source, message) "
            "VALUES ($1, $2, 2, 't', 'd', 's', 'm')",
            version,
            ids["artifact"],
        )
        await probe.execute(
            "INSERT INTO artifact_sources "
            "(id, artifact_version_id, engram_id, engram_version) VALUES ($1, $2, $3, 1)",
            uuid4(),
            version,
            other,
        )
        assert await totals(probe) == [1, 2, 2]


async def test_a_source_from_another_space_is_refused(probe, seed, world):
    """Even when the person may write in both spaces."""
    alice, _, team = world
    ids = await seed_artifact(seed, team)
    personal = await seed.fetchrow(
        "SELECT id FROM spaces WHERE owner_person_id = $1 AND kind = 'personal'",
        alice.id,
    )
    elsewhere = await seed_engram(seed, _Space(personal["id"]), "secret.md")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with probe.transaction():
            await arm_raw(probe, alice)
            await probe.execute(
                "INSERT INTO artifact_sources "
                "(id, artifact_version_id, engram_id, engram_version) "
                "VALUES ($1, $2, $3, 1)",
                uuid4(),
                ids["version"],
                elsewhere,
            )


class _Space:
    """A space known only by its id."""

    def __init__(self, space_id: UUID) -> None:
        """Hold the id.

        :param space_id: the space's id
        """
        self.id = space_id


@pytest.mark.parametrize("table", ["artifact_versions", "artifact_sources"])
async def test_a_stored_version_cannot_be_changed(probe, seed, world, table):
    """The app role has no right to update history at all."""
    alice, _, team = world
    await seed_artifact(seed, team)
    column = "source" if table == "artifact_versions" else "engram_version"
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with probe.transaction():
            await arm_raw(probe, alice)
            await probe.execute(f"UPDATE {table} SET {column} = {column}")


async def test_deleting_the_engram_keeps_the_artifact(probe, seed, world):
    """The source row stays and forgets which engram it was."""
    alice, _, team = world
    ids = await seed_artifact(seed, team)
    async with probe.transaction():
        await arm_raw(probe, alice)
        await probe.execute("DELETE FROM engrams WHERE id = $1", ids["engram"])
    row = await seed.fetchrow(
        "SELECT engram_id, engram_version FROM artifact_sources WHERE id = $1",
        ids["source"],
    )
    assert tuple(row) == (None, 1)
    assert await totals(seed) == [1, 1, 1]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE artifacts SET kind = 'react'",
        "UPDATE artifacts SET version = 0",
        "UPDATE artifact_versions SET number = 0",
        (
            "INSERT INTO artifact_versions "
            "(id, artifact_id, number, title, description, source, message) "
            "SELECT gen_random_uuid(), artifact_id, number, 't', 'd', 's', 'm' "
            "FROM artifact_versions"
        ),
        (
            "INSERT INTO artifact_sources "
            "(id, artifact_version_id, engram_id, engram_version) "
            "SELECT gen_random_uuid(), artifact_version_id, engram_id, 2 "
            "FROM artifact_sources"
        ),
    ],
)
async def test_the_database_holds_the_shape(seed, world, statement):
    """Unknown kinds, version zero and doubles are refused below the code."""
    _, _, team = world
    await seed_artifact(seed, team)
    with pytest.raises(asyncpg.IntegrityConstraintViolationError):
        await seed.execute(statement)


async def _details(dsn: str) -> dict[str, set]:
    """Describe what the chain test does not compare for the three tables.

    :param dsn: which database to describe
    :returns: constraints, indexes, generated columns and rights, as sets
    """
    connection = await asyncpg.connect(dsn)
    tables = list(ARTIFACT_TABLES)
    try:
        return {
            "constraints": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
                    "FROM pg_constraint WHERE conrelid::regclass::text = ANY($1) "
                    # Postgres 18 lists NOT NULL here too; the chain test compares those.
                    "AND contype <> 'n'",
                    tables,
                )
            },
            "indexes": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename = ANY($1)",
                    tables,
                )
            },
            "generated": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT table_name, column_name, generation_expression "
                    "FROM information_schema.columns "
                    "WHERE table_name = ANY($1) AND is_generated = 'ALWAYS'",
                    tables,
                )
            },
            "security": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT relname, relrowsecurity, relforcerowsecurity "
                    "FROM pg_class WHERE relname = ANY($1)",
                    tables,
                )
            },
            "rights": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT table_name, privilege_type "
                    "FROM information_schema.role_table_grants "
                    "WHERE table_name = ANY($1) AND grantee = 'reef_probe'",
                    tables,
                )
            },
        }
    finally:
        await connection.close()


async def test_migration_and_statements_agree():
    """Production gets these tables by migrating, the suite by its fixture."""
    database = "reef_artifacts_drill"
    try:
        migrated = await _details(await build_by_migrating(database))
        built = await _details(get_settings().database.test_url)
    finally:
        await drop_database(database)
    assert migrated == built
    assert {table for table, *_ in built["security"]} == set(ARTIFACT_TABLES)
    assert built["generated"]
