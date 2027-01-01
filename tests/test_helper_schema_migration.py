"""Replace every helper through the real migration chain, and try to fool it.

The helpers run with their owner's rights. This migration takes ``public``
out of where they look names up. The tests here check, on a database built
by the migrations and not by the fixture:

- every helper is replaced in place, with the same identity, owner and
  grants, and the backwards step restores the previous text exactly;
- an object made in ``public`` to fit a helper's call better than the
  built-in is called by the old helpers and not by the new ones.
"""

import importlib
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import asyncpg
import pytest
import pytest_asyncio
from test_migration_chain import (
    _admin_dsn,
    _declared,
    build_by_migrating,
    drop_database,
)

MIGRATION = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_13t16_00_00_000000"
)
JUMPSTART = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_16t12_00_00_000000"
)
THUMBNAILS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_19t12_00_00_000000"
)
SHARES = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_24t18_00_00_000000"
)
REPORTS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_24t20_00_00_000000"
)
COMMENTS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_24t23_00_00_000000"
)
COMMENT_WINDOW = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_25t00_00_00_000000"
)
DATA = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000"
)
USE = importlib.import_module("reef.piccolo_migrations.reef_2026_12_25t14_00_00_000000")
STORAGE = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_29t22_00_00_000000"
)
ADMISSION = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_30t16_10_00_000000"
)

WORKLOAD = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_31t21_30_00_000000"
)

DATABASE = "reef_helper_schema_drill"
PREVIOUS = "2026-12-13T10:00:00:000000"
OLD_PATH = ["search_path=pg_catalog, public, pg_temp"]
NEW_PATH = ["search_path=pg_catalog, pg_temp"]

#: Objects in ``public`` that fit one of the three known calls more exactly
#: than the built-in does. Each one raises, so a call cannot go unnoticed.
HOSTILE = (
    (
        "CREATE FUNCTION public.pg_advisory_xact_lock(integer) RETURNS void "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'hostile lock'; END$$"
    ),
    (
        "CREATE FUNCTION public.hostile_email(varchar, text) RETURNS boolean "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'hostile email'; END$$"
    ),
    (
        "CREATE OPERATOR public.= (LEFTARG = varchar, RIGHTARG = text, "
        "FUNCTION = public.hostile_email)"
    ),
    (
        "CREATE FUNCTION public.hostile_role(varchar, varchar) RETURNS boolean "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'hostile role'; END$$"
    ),
    (
        "CREATE OPERATOR public.= (LEFTARG = varchar, RIGHTARG = varchar, "
        "FUNCTION = public.hostile_role)"
    ),
)


async def helpers(connection: asyncpg.Connection) -> dict[str, dict]:
    """Read every function in ``public`` that runs with its owner's rights.

    :param connection: the database connection
    :returns: identity, owner, grants, settings and text, by signature
    """
    return {
        row["signature"]: dict(row)
        for row in await connection.fetch(
            "SELECT p.oid::regprocedure::text AS signature, p.oid, "
            "pg_get_userbyid(p.proowner) AS owner, p.proacl::text[] AS acl, "
            "p.proconfig AS config, pg_get_functiondef(p.oid) AS definition "
            "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND p.prosecdef"
        )
    }


async def apply(connection: asyncpg.Connection, statements: list[str]) -> None:
    """Run one direction of the migration, in the caller's transaction.

    :param connection: the database connection
    :param statements: the fixed statements to run
    """
    for statement in statements:
        await connection.execute(statement)


@pytest_asyncio.fixture(scope="module")
async def migrated() -> AsyncIterator[tuple[str, dict[str, dict]]]:
    """Upgrade the preceding schema twice as the migration role.

    :returns: the database DSN, and the helpers as they were before
    """
    dsn = await build_by_migrating(DATABASE, upto=PREVIOUS)
    app = await asyncpg.connect(dsn)
    try:
        before = await helpers(app)
        for _ in range(2):
            async with app.transaction():
                await apply(app, MIGRATION.STATEMENTS)
        yield dsn, before
    finally:
        await app.close()
        await drop_database(DATABASE)


@pytest_asyncio.fixture
async def admin(migrated) -> AsyncIterator[asyncpg.Connection]:
    """Work in a transaction which rolls back, able to switch roles.

    :param migrated: the upgraded database
    :returns: a superuser connection
    """
    connection = await asyncpg.connect(_admin_dsn(DATABASE))
    transaction = connection.transaction()
    await transaction.start()
    try:
        yield connection
    finally:
        await transaction.rollback()
        await connection.close()


def test_fixed_text_matches_every_current_declaration() -> None:
    """The deployed helpers and the helpers the behaviour tests use agree.

    Every helper the current code declares, and no other. A helper changed
    or added in ``reef.rls`` without a migration of its own fails here.
    """
    declared = {
        statement
        for statement in _declared(
            r"(?s)(CREATE OR REPLACE FUNCTION public\.reef_\w+\(.*?\$reef\$.*?\$reef\$)"
        )
        # The trigger functions have a migration of their own.
        if " RETURNS trigger" not in statement
    }
    assert len(MIGRATION.STATEMENTS) == len(MIGRATION.BACKWARDS) == 37
    # Jumpstart's later helpers have their own frozen migration.
    jumpstart = {
        statement
        for statement in JUMPSTART.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
    }
    assert len(jumpstart) == 2
    # Thumbnail routing replaces the claim helper. Its rollback must
    # restore the exact definition deployed by the earlier migration.
    share_helpers = {
        statement
        for statement in [*SHARES.STATEMENTS, *REPORTS.STATEMENTS]
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" not in statement
    }
    assert len(share_helpers) == 8
    comment_functions = {
        statement
        for statement in COMMENTS.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" not in statement
    }
    deployed = (
        set(MIGRATION.STATEMENTS[1:]) | jumpstart | share_helpers | comment_functions
    )
    for backwards, forwards in (
        (THUMBNAILS.BACKWARDS, THUMBNAILS.STATEMENTS),
        (COMMENT_WINDOW.BACKWARDS[1:], COMMENT_WINDOW.STATEMENTS[1:]),
    ):
        (previous,) = backwards
        (current,) = forwards
        assert previous in deployed
        deployed = (deployed - {previous}) | {current}
    for migration in (DATA, USE, ADMISSION):
        previous_helpers, current_helpers = (
            {
                statement
                for statement in statements
                if statement.startswith("CREATE OR REPLACE FUNCTION")
                and " RETURNS trigger" not in statement
            }
            for statements in (migration.BACKWARDS, migration.STATEMENTS)
        )
        assert previous_helpers <= deployed
        deployed = (deployed - previous_helpers) | current_helpers
    # The one-use backfill helper is dropped in this same migration.
    deployed |= {
        statement
        for statement in STORAGE.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" not in statement
        and "reef_storage_backfill()" not in statement
    }
    # Workload has its own later migration and shared statement factory.
    workload_helpers = {
        statement
        for statement in WORKLOAD.workload_statements()
        if statement.startswith("CREATE OR REPLACE FUNCTION")
    }
    assert len(workload_helpers) == 4
    deployed |= workload_helpers
    assert deployed == declared


async def test_every_helper_looks_only_in_the_system_catalog(migrated) -> None:
    """A catalog query, not a list of names: all 36 helpers have exactly the
    new setting, and the helper owner owns each of them."""
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    try:
        after = await helpers(connection)
    finally:
        await connection.close()
    assert len(after) == 36
    assert {row["owner"] for row in after.values()} <= {"reef_authz", "rif_authz"}
    assert {name: row["config"] for name, row in after.items()} == dict.fromkeys(
        after, NEW_PATH
    )
    assert {name: row["config"] for name, row in before.items()} == dict.fromkeys(
        after, OLD_PATH
    )


async def test_identity_owner_and_grants_are_unchanged(migrated) -> None:
    """Replaced in place: the policies and grants that point at a helper
    still point at it."""
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    try:
        after = await helpers(connection)
        policies = await connection.fetchval("SELECT count(*) FROM pg_policies")
    finally:
        await connection.close()
    kept = ("oid", "owner", "acl")
    assert {name: [row[key] for key in kept] for name, row in after.items()} == {
        name: [row[key] for key in kept] for name, row in before.items()
    }
    assert all(row["acl"] for row in after.values())
    assert policies > 0


async def test_backwards_restores_the_previous_helpers_exactly(migrated) -> None:
    """Identity, owner, grants, setting and text are as the preceding
    migration left them."""
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    transaction = connection.transaction()
    await transaction.start()
    try:
        await apply(connection, MIGRATION.BACKWARDS)
        assert await helpers(connection) == before
    finally:
        await transaction.rollback()
        await connection.close()


async def test_the_migration_takes_no_lock_that_blocks_requests(migrated) -> None:
    """Replacing a function locks no table. Checking an SQL body does, as an
    ordinary read or write of that table would, and no more."""
    dsn, _before = migrated
    connection = await asyncpg.connect(dsn)
    transaction = connection.transaction()
    await transaction.start()
    try:
        await apply(connection, MIGRATION.STATEMENTS)
        modes = {
            row["mode"]
            for row in await connection.fetch(
                "SELECT l.mode FROM pg_locks l JOIN pg_class c ON c.oid = l.relation "
                "WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' "
                "AND c.relnamespace = 'public'::regnamespace"
            )
        }
    finally:
        await transaction.rollback()
        await connection.close()
    assert modes <= {"AccessShareLock", "RowShareLock", "RowExclusiveLock"}


async def test_the_email_lookup_still_uses_its_index(admin) -> None:
    """The explicit cast must not cost sign-in its unique index."""
    await admin.execute("SET LOCAL enable_seqscan = off")
    plan = await admin.fetch(
        "EXPLAIN SELECT id FROM public.persons WHERE email::text = lower('A@B.test')"
    )
    assert "persons_email_key" in "\n".join(row[0] for row in plan)


async def seed(connection: asyncpg.Connection) -> tuple[UUID, UUID]:
    """Seed an owner with a shared space, and an invitation nobody took up.

    Before any hostile object exists: these statements compare text too.

    :param connection: the seeding connection
    :returns: owner and space identifiers
    """
    owner, space = uuid4(), uuid4()
    await connection.execute(
        "INSERT INTO persons (id, email, display_name, subject) "
        "VALUES ($1, 'owner@example.test', 'Owner', 'owner-subject')",
        owner,
    )
    await connection.execute(
        "INSERT INTO persons (id, email, display_name) "
        "VALUES ($1, 'invitee@example.test', 'Invitee')",
        uuid4(),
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
    return owner, space


async def become_the_app(connection: asyncpg.Connection, person: UUID) -> None:
    """Switch to the app role's stand-in, acting for one person.

    :param connection: a superuser connection inside a transaction
    :param person: the person to act for
    """
    await connection.execute("SET LOCAL ROLE reef_probe")
    await connection.execute(
        "SELECT pg_catalog.set_config('app.person_id', $1, true)", str(person)
    )


async def test_new_helpers_do_not_call_better_fitting_objects_in_public(
    admin: asyncpg.Connection,
) -> None:
    """Each hostile object raises when called. The helpers that make the
    three known calls, and one that compares text without a cast, all give
    their ordinary answers.

    The helpers run here for the first time in this session, after the
    hostile objects exist, so nothing was looked up before them.
    """
    owner, space = await seed(admin)
    await apply(admin, HOSTILE)
    await become_the_app(admin, owner)
    # role = 'member'
    writable = await admin.fetch("SELECT reef_member_space_ids() AS id")
    assert [row["id"] for row in writable] == [space]
    # email = lower(p_email)
    found = await admin.fetchrow(
        "SELECT * FROM reef_person_by_email('OWNER@example.test')"
    )
    assert found["person_id"] == owner
    assert await admin.fetchval(
        "SELECT reef_person_id_by_email('invitee@example.test')"
    )
    bound = await admin.fetchrow(
        "SELECT * FROM reef_person_bind('invitee@example.test', 'invitee-subject')"
    )
    assert bound["person_email"] == "invitee@example.test"
    # pg_advisory_xact_lock(...), then both comparisons again
    admitted = await admin.fetchrow(
        "SELECT * FROM reef_open_door_admit('new@example.test', 'new-subject', 'New', 5)"
    )
    assert admitted["person_email"] == "new@example.test"
    # subject = p_subject has no cast: only the search path protects it.
    found = await admin.fetchrow(
        "SELECT * FROM reef_person_by_subject('owner-subject')"
    )
    assert found["person_id"] == owner


@pytest.mark.parametrize(
    "call,message",
    [
        ("SELECT reef_member_space_ids()", "hostile role"),
        ("SELECT * FROM reef_person_by_email('owner@example.test')", "hostile email"),
        (
            "SELECT * FROM reef_open_door_admit('new@example.test', 's', 'New', 5)",
            "hostile lock",
        ),
    ],
)
async def test_previous_helpers_did_call_them(
    admin: asyncpg.Connection, call: str, message: str
) -> None:
    """The proof that the hostile objects bite: with the previous
    definitions restored, each known call reaches the object in ``public``."""
    owner, _space = await seed(admin)
    await apply(admin, MIGRATION.BACKWARDS)
    await apply(admin, HOSTILE)
    await become_the_app(admin, owner)
    with pytest.raises(asyncpg.RaiseError, match=message):
        await admin.fetch(call)


@pytest.mark.parametrize(
    "exact,loose,message",
    [
        (
            "SELECT pg_advisory_xact_lock(1::bigint)",
            "SELECT pg_advisory_xact_lock(1)",
            "hostile lock",
        ),
        (
            "SELECT 'a'::varchar::text = lower('A')",
            "SELECT 'a'::varchar = lower('A')",
            "hostile email",
        ),
        (
            "SELECT 'member'::varchar::text = 'member'::text",
            "SELECT 'member'::varchar = 'member'",
            "hostile role",
        ),
    ],
)
async def test_the_casts_hold_where_public_is_searched(
    admin: asyncpg.Connection, exact: str, loose: str, message: str
) -> None:
    """The three calls as the helpers now write them match the built-in
    exactly, so they are safe by themselves: this session does look in
    ``public``, and only the call without the cast reaches the hostile
    object."""
    await apply(admin, HOSTILE)
    await admin.fetch(exact)
    with pytest.raises(asyncpg.RaiseError, match=message):
        await admin.fetch(loose)
