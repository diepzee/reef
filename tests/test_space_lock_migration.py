"""Exercise the admission and removal helpers through the real migration chain."""

import importlib
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import asyncpg
import pytest
import pytest_asyncio
from test_migration_chain import _admin_dsn, build_by_migrating, drop_database

from reef.rls import alias_statements, mutation_statements

MIGRATION = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_13t10_00_00_000000"
)
DATABASE = "reef_space_lock_drill"
HELPERS = (
    "reef_admit_member(uuid,uuid,text,text)",
    "reef_remove_member(uuid,uuid)",
)


async def function_rights(connection: asyncpg.Connection) -> list[asyncpg.Record]:
    """Read both helpers' owners, rights and settings.

    :param connection: the database connection
    :returns: their security settings, ordered by name
    """
    return await connection.fetch(
        "SELECT proname, proowner, proacl, prosecdef, proconfig, provolatile "
        "FROM pg_proc WHERE oid = ANY ($1::regprocedure[]) ORDER BY proname",
        list(HELPERS),
    )


@pytest_asyncio.fixture(scope="module")
async def migrated() -> AsyncIterator[str]:
    """Upgrade the preceding schema twice as the migration role.

    :returns: the database DSN
    """
    dsn = await build_by_migrating(DATABASE, upto="2026-12-08T12:00:00:000000")
    app = await asyncpg.connect(dsn)
    try:
        before = await function_rights(app)
        assert len(before) == len(HELPERS)
        for _ in range(2):
            async with app.transaction():
                for statement in MIGRATION.STATEMENTS:
                    await app.execute(statement)
            assert await function_rights(app) == before
        yield dsn
    finally:
        await app.close()
        await drop_database(DATABASE)


@pytest_asyncio.fixture
async def connection(migrated: str) -> AsyncIterator[asyncpg.Connection]:
    """Seed and inspect rows in a transaction which rolls back.

    :param migrated: the upgraded database
    :returns: a connection able to switch to the restricted role
    """
    admin = await asyncpg.connect(_admin_dsn(DATABASE))
    transaction = admin.transaction()
    await transaction.start()
    try:
        yield admin
    finally:
        await transaction.rollback()
        await admin.close()


@pytest.mark.parametrize(
    "name,declared",
    [
        ("reef_admit_member", alias_statements),
        ("reef_remove_member", mutation_statements),
    ],
)
def test_fixed_helper_matches_current_declaration(name: str, declared) -> None:
    """The deployed helper and the helper used by behaviour tests agree."""
    prefix = f"CREATE OR REPLACE FUNCTION public.{name}("
    # Both were replaced later; compare each one's latest frozen replacement.
    latest = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_25t14_00_00_000000"
        if name == "reef_remove_member"
        else "reef.piccolo_migrations.reef_2026_12_13t16_00_00_000000"
    )
    assert next(
        statement for statement in latest.STATEMENTS if statement.startswith(prefix)
    ) == next(statement for statement in declared() if statement.startswith(prefix))


async def seed_space(connection: asyncpg.Connection) -> tuple[UUID, UUID, UUID]:
    """Seed an owner with a shared space, and an invitation nobody took up.

    :param connection: the seeding connection
    :returns: owner, invitee and space identifiers
    """
    owner, invitee, space = uuid4(), uuid4(), uuid4()
    await connection.execute(
        "INSERT INTO persons (id, email, display_name, subject) "
        "VALUES ($1, 'owner@example.test', 'Owner', 'subject')",
        owner,
    )
    await connection.execute(
        "INSERT INTO persons (id, email, display_name) "
        "VALUES ($1, 'invitee@example.test', 'Invitee')",
        invitee,
    )
    await connection.execute(
        "INSERT INTO spaces (id, slug, kind, owner_person_id) "
        "VALUES ($1, 'shared', 'shared', $2)",
        space,
        owner,
    )
    await connection.execute(
        "INSERT INTO memberships (person_id, space_id, role, alias) "
        "VALUES ($1, $2, 'member', 'shared')",
        owner,
        space,
    )
    return owner, invitee, space


async def test_migrated_helpers_admit_and_erase_as_a_restricted_caller(
    connection: asyncpg.Connection,
) -> None:
    """Both locks are taken with rights the helpers' owner already holds."""
    owner, invitee, space = await seed_space(connection)
    await connection.execute("SET LOCAL ROLE reef_probe")
    await connection.execute("SELECT set_config('app.person_id', $1, true)", str(owner))
    assert (
        await connection.fetchval(
            "SELECT reef_admit_member($1, $2, 'shared', 'viewer')", space, invitee
        )
        == "shared"
    )
    assert tuple(
        await connection.fetchrow(
            "SELECT * FROM reef_remove_member($1, $2)", space, invitee
        )
    ) == (True, True)
    await connection.execute("RESET ROLE")
    assert not await connection.fetchval(
        "SELECT EXISTS (SELECT 1 FROM persons WHERE id = $1)", invitee
    )


async def test_migrated_helpers_refuse_someone_who_is_not_the_owner(
    connection: asyncpg.Connection,
) -> None:
    """The new first lock gives nobody else a way in."""
    _owner, invitee, space = await seed_space(connection)
    await connection.execute("SET LOCAL ROLE reef_probe")
    await connection.execute(
        "SELECT set_config('app.person_id', $1, true)", str(invitee)
    )
    assert (
        await connection.fetchval(
            "SELECT reef_admit_member($1, $2, 'shared', 'member')", space, invitee
        )
        is None
    )
    await connection.execute("RESET ROLE")
    assert (
        await connection.fetchval(
            "SELECT count(*) FROM memberships WHERE space_id = $1", space
        )
        == 1
    )
