"""Check owner deletion against the real migration chain and its rollback."""

import importlib
from collections.abc import AsyncIterator
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from test_migration_chain import _admin_dsn, build_by_migrating, drop_database

MIGRATION = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_13t19_00_00_000000"
)
DATABASE = "reef_owner_delete_drill"


async def constraint(connection: asyncpg.Connection) -> dict:
    """Read the actual owner foreign key from the catalog.

    :param connection: the database connection
    :returns: the name, definition and delete action
    """
    row = await connection.fetchrow(
        "SELECT conname, pg_get_constraintdef(oid) AS definition, confdeltype "
        "FROM pg_constraint WHERE conrelid = 'public.spaces'::regclass "
        "AND contype = 'f' AND conkey = ARRAY[(SELECT attnum FROM pg_attribute "
        "WHERE attrelid = 'public.spaces'::regclass "
        "AND attname = 'owner_person_id')]"
    )
    assert row is not None
    return dict(row)


async def apply(connection: asyncpg.Connection, statements: list[str]) -> None:
    """Run the fixed DDL atomically, as the migration does.

    :param connection: the database connection
    :param statements: one migration direction
    """
    async with connection.transaction():
        for statement in statements:
            await connection.execute(statement)


@pytest_asyncio.fixture(scope="module")
async def migrated() -> AsyncIterator[tuple[str, dict]]:
    """Upgrade the preceding schema using its owning role.

    :returns: the migrated DSN and original constraint
    """
    dsn = await build_by_migrating(DATABASE, upto="2026-12-13T18:00:00:000000")
    connection = await asyncpg.connect(dsn)
    try:
        before = await constraint(connection)
        assert before["conname"] == "spaces_owner_person_id_fkey"
        assert before["confdeltype"] == b"c"
        await apply(connection, MIGRATION.STATEMENTS)
        yield dsn, before
    finally:
        await connection.close()
        await drop_database(DATABASE)


async def test_up_and_down_preserve_the_other_foreign_key_rules(
    migrated: tuple[str, dict], seed: asyncpg.Connection
) -> None:
    """Up changes only deletion; down restores the exact original definition.

    :param migrated: the upgraded database and original constraint
    :param seed: the fixture database built from current table definitions
    """
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    try:
        after = await constraint(connection)
        assert await constraint(seed) == after
        assert after["confdeltype"] == b"a"
        assert after["definition"] == before["definition"].replace(
            " ON DELETE CASCADE", ""
        )
        await apply(connection, MIGRATION.BACKWARDS)
        assert await constraint(connection) == before
        await apply(connection, MIGRATION.STATEMENTS)
        assert await constraint(connection) == after
    finally:
        await connection.close()


async def test_owner_with_another_member_cannot_be_deleted(
    migrated: tuple[str, dict],
) -> None:
    """Even a superuser cannot cascade a person deletion into a shared space.

    :param migrated: the upgraded database
    """
    connection = await asyncpg.connect(_admin_dsn(DATABASE))
    owner, member, space = uuid4(), uuid4(), uuid4()
    try:
        async with connection.transaction():
            for person in (owner, member):
                await connection.execute(
                    "INSERT INTO persons (id, email, display_name) "
                    "VALUES ($1, $2, 'Member')",
                    person,
                    f"{person}@example.test",
                )
            await connection.execute(
                "INSERT INTO spaces (id, slug, kind, owner_person_id) "
                "VALUES ($1, 'team', 'shared', $2)",
                space,
                owner,
            )
            for person in (owner, member):
                await connection.execute(
                    "INSERT INTO memberships (person_id, space_id, role, alias) "
                    "VALUES ($1, $2, 'member', 'team')",
                    person,
                    space,
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                async with connection.transaction():
                    await connection.execute("DELETE FROM persons WHERE id = $1", owner)
            assert (
                await connection.fetchval(
                    "SELECT count(*) FROM memberships WHERE space_id = $1", space
                )
                == 2
            )
    finally:
        await connection.close()
