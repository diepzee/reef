"""Replace the trigger functions through the real migration chain.

Three functions are called by triggers: one on ``revisions``, one on
``links`` and one on ``spaces``. This migration takes ``public`` out of
where they look names up. The tests here check, on a database built by the
migrations and not by the fixture:

- each function is replaced in place, with the same identity, owner, grants
  and attributes, the triggers are untouched, and the backwards step restores
  the previous text exactly;
- each trigger does the same as before for every branch of its function,
  for a direct write and for a write from inside a helper function;
- an object made in ``public`` with the name of a built-in is called by the
  previous functions and not by the new ones.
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
    "reef.piccolo_migrations.reef_2026_12_13t18_00_00_000000"
)
SHARES = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_24t18_00_00_000000"
)
COMMENTS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_24t23_00_00_000000"
)
DATA = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000"
)
ITEMS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_26t10_00_00_000000"
)
TAGS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_26t14_00_00_000000"
)
FOLDERS = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_29t16_00_00_000000"
)
STORAGE = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_29t22_00_00_000000"
)

DATABASE = "reef_trigger_schema_drill"
PREVIOUS = "2026-12-13T16:00:00:000000"
NEW_PATH = ["search_path=pg_catalog, pg_temp"]

#: Every trigger the chain creates, the function it calls, and the search
#: path that function had before.
TRIGGERS = {
    "revisions.dream_revision": (
        "reef_dream_revision()",
        ["search_path=public, pg_catalog"],
    ),
    "links.link_version": (
        "reef_link_version()",
        ["search_path=public, pg_catalog"],
    ),
    "spaces.spaces_reset_outside_consent": (
        "reef_reset_outside_consent()",
        ["search_path=pg_catalog, public, pg_temp"],
    ),
}

#: Objects in ``public`` with the name and argument types of a built-in that
#: a trigger function uses. Each one raises, so a call cannot go unnoticed.
HOSTILE_SETTING = (
    (
        "CREATE FUNCTION public.current_setting(text, boolean) RETURNS text "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'hostile setting'; END$$"
    ),
)
HOSTILE_EQUALS = (
    (
        "CREATE FUNCTION public.hostile_equals(varchar, varchar) RETURNS boolean "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'hostile equals'; END$$"
    ),
    (
        "CREATE OPERATOR public.= (LEFTARG = varchar, RIGHTARG = varchar, "
        "FUNCTION = public.hostile_equals)"
    ),
)
HOSTILE_PLUS = (
    (
        "CREATE FUNCTION public.hostile_plus(integer, integer) RETURNS integer "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'hostile plus'; END$$"
    ),
    (
        "CREATE OPERATOR public.+ (LEFTARG = integer, RIGHTARG = integer, "
        "FUNCTION = public.hostile_plus)"
    ),
)

INSERT_REVISION = (
    "INSERT INTO revisions (engram_id, path, title, body, message, author_id, channel) "
    "VALUES ($1, 'a.md', 'A', 'Body.', 'test', $2, $3) RETURNING channel"
)
UPDATE_LINK = "UPDATE links SET confidence = 0.5 WHERE id = $1 RETURNING version"

#: What each write gives, with the previous functions and with the new ones.
REVISIONS = {
    "no dream, person": "person",
    "no dream, no channel": None,
    "no dream, dream": "dream_transaction_required",
    "empty dream, assistant": "assistant",
    "planning dream, assistant": "dream",
    "planning dream, no channel": "dream",
    "applied dream": "dream_not_planning",
    "somebody else's dream": "dream_not_planning",
    "unknown dream": "dream_not_planning",
}
LINKS = {
    "inserted": 1,
    "updated": 2,
    "updated with a version given": 3,
    "retired by the helper": (2, "superseded"),
    "retired by the dream-time helper": (2, "superseded"),
}
SPACES = {
    "another column": True,
    "the same owner": True,
    "a new owner": False,
    "a new owner, consent given in the same write": False,
    "consent given through the helper": (True, True),
    "handed on through the helper": (True, False),
}


async def triggers(connection: asyncpg.Connection) -> dict[str, dict]:
    """Read every trigger that calls a function in ``public``.

    :param connection: the database connection
    :returns: the trigger and its function as the catalog has them, by
        table and trigger name
    """
    return {
        row["trigger"]: dict(row)
        for row in await connection.fetch(
            "SELECT c.relname || '.' || t.tgname AS trigger, t.oid AS trigger_oid, "
            "pg_get_triggerdef(t.oid) AS trigger_definition, "
            "p.oid::regprocedure::text AS function, p.oid AS function_oid, "
            "pg_get_userbyid(p.proowner) AS owner, p.proacl::text[] AS acl, "
            "(to_jsonb(p) - 'prosrc' - 'proconfig')::text AS attributes, "
            "p.proconfig AS config, pg_get_functiondef(p.oid) AS definition "
            "FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_proc p ON p.oid = t.tgfoid "
            "WHERE NOT t.tgisinternal AND p.pronamespace = 'public'::regnamespace"
        )
    }


def kept(found: dict[str, dict]) -> dict[str, dict]:
    """Leave out what the migration is meant to change.

    :param found: the triggers as :func:`triggers` read them
    :returns: the same, without the search path and the function text
    """
    return {
        name: {
            key: value
            for key, value in row.items()
            if key not in ("config", "definition")
        }
        for name, row in found.items()
    }


async def apply(connection: asyncpg.Connection, statements) -> None:
    """Run statements in order, in the caller's transaction.

    :param connection: the database connection
    :param statements: the statements to run
    """
    for statement in statements:
        await connection.execute(statement)


@pytest_asyncio.fixture(scope="module")
async def migrated() -> AsyncIterator[tuple[str, dict[str, dict]]]:
    """Upgrade the preceding schema twice as the migration role.

    :returns: the database DSN, and the triggers as they were before
    """
    dsn = await build_by_migrating(DATABASE, upto=PREVIOUS)
    app = await asyncpg.connect(dsn)
    try:
        before = await triggers(app)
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


@pytest_asyncio.fixture(params=["previous", "new"])
async def either(request, admin) -> asyncpg.Connection:
    """Give the same connection once with each set of definitions.

    :param request: says which definitions this run has
    :param admin: a superuser connection in a transaction
    :returns: the connection, with the previous or the new functions
    """
    if request.param == "previous":
        await apply(admin, MIGRATION.BACKWARDS)
    return admin


def test_fixed_text_matches_every_current_declaration() -> None:
    """The deployed trigger functions and the ones the behaviour tests use
    agree. One changed or added in the source without a migration of its
    own fails here."""
    declared = {
        statement
        for statement in _declared(
            r"(?s)(CREATE OR REPLACE FUNCTION public\.reef_\w+\(.*?\$reef\$.*?\$reef\$)"
        )
        if " RETURNS trigger" in statement
    }
    assert len(MIGRATION.STATEMENTS) == len(MIGRATION.BACKWARDS) == 4
    assert MIGRATION.STATEMENTS[0] == MIGRATION.BACKWARDS[0]
    assert "lock_timeout" in MIGRATION.STATEMENTS[0]
    share_triggers = {
        statement
        for statement in SHARES.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" in statement
    }
    assert len(share_triggers) == 5  # Includes the serialized live-share cap.
    comment_functions = {
        statement
        for statement in COMMENTS.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" in statement
    }
    # Later migrations replace earlier declarations of the same function.
    item_functions = {
        statement.partition(" RETURNS ")[0]: statement
        for statement in ITEMS.STATEMENTS + TAGS.STATEMENTS + FOLDERS.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" in statement
    }
    deployed = (
        set(MIGRATION.STATEMENTS[1:])
        | share_triggers
        | comment_functions
        | set(item_functions.values())
    )
    previous_data_triggers = {
        statement
        for statement in DATA.BACKWARDS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" in statement
    }
    current_data_triggers = {
        statement
        for statement in DATA.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" in statement
    }
    assert previous_data_triggers <= deployed
    storage_triggers = {
        statement
        for statement in STORAGE.STATEMENTS
        if statement.startswith("CREATE OR REPLACE FUNCTION")
        and " RETURNS trigger" in statement
    }
    assert len(storage_triggers) == 4
    assert (
        deployed - previous_data_triggers
    ) | current_data_triggers | storage_triggers == declared
    text = " ".join(MIGRATION.STATEMENTS + MIGRATION.BACKWARDS)
    assert "DROP" not in text and "CREATE TRIGGER" not in text


async def test_every_trigger_function_looks_only_in_the_system_catalog(
    migrated,
) -> None:
    """A catalog query, not a list of names: every function in ``public``
    that a trigger calls has exactly the new setting."""
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    try:
        after = await triggers(connection)
    finally:
        await connection.close()
    assert {name: row["function"] for name, row in after.items()} == {
        name: function for name, (function, _path) in TRIGGERS.items()
    }
    assert {name: row["config"] for name, row in after.items()} == dict.fromkeys(
        TRIGGERS, NEW_PATH
    )
    assert {name: row["config"] for name, row in before.items()} == {
        name: path for name, (_function, path) in TRIGGERS.items()
    }


async def test_identity_owner_grants_and_triggers_are_unchanged(migrated) -> None:
    """Replaced in place: each trigger is the same trigger, with the same
    definition, and calls the same function. That function has the same
    owner and grants, and every attribute but its text and search path is as
    it was, so nothing the new text leaves out was reset."""
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    try:
        after = await triggers(connection)
        role = await connection.fetchval("SELECT current_user::text")
    finally:
        await connection.close()
    assert kept(after) == kept(before)
    assert {row["owner"] for row in after.values()} == {role}
    assert (
        "EXECUTE FUNCTION reef_link_version()"
        in (after["links.link_version"]["trigger_definition"])
    )
    # Only this one was ever closed to the public, and it still is.
    assert {name for name, row in after.items() if row["acl"]} == {
        "spaces.spaces_reset_outside_consent"
    }


async def test_backwards_restores_the_previous_functions_exactly(migrated) -> None:
    """Identity, owner, grants, attributes, setting and text are as the
    preceding migration left them."""
    dsn, before = migrated
    connection = await asyncpg.connect(dsn)
    transaction = connection.transaction()
    await transaction.start()
    try:
        await apply(connection, MIGRATION.BACKWARDS)
        assert await triggers(connection) == before
    finally:
        await transaction.rollback()
        await connection.close()


async def test_the_migration_locks_no_table(migrated) -> None:
    """Postgres does not check a plpgsql body against the tables when it
    replaces the function. So no table is locked, not even the three that
    have the triggers."""
    dsn, _before = migrated
    connection = await asyncpg.connect(dsn)
    transaction = connection.transaction()
    await transaction.start()
    try:
        await apply(connection, MIGRATION.STATEMENTS)
        locked = await connection.fetch(
            "SELECT c.relname, l.mode FROM pg_locks l "
            "JOIN pg_class c ON c.oid = l.relation "
            "WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' "
            "AND c.relnamespace = 'public'::regnamespace"
        )
    finally:
        await transaction.rollback()
        await connection.close()
    assert [tuple(row) for row in locked] == []


async def test_a_role_that_owns_one_function_less_changes_nothing(
    admin: asyncpg.Connection,
) -> None:
    """Only the owner may replace a function. With the last of the three in
    somebody else's hands, the migration fails on it, and the two it had
    already replaced are as they were: it is all or nothing."""
    await apply(admin, MIGRATION.BACKWARDS)
    superuser = await admin.fetchval("SELECT quote_ident(current_user)")
    await admin.execute(
        f"ALTER FUNCTION public.reef_reset_outside_consent() OWNER TO {superuser}"
    )
    before = await triggers(admin)
    await admin.execute("SET LOCAL ROLE reef")
    with pytest.raises(asyncpg.InsufficientPrivilegeError, match="must be owner"):
        async with admin.transaction():
            await apply(admin, MIGRATION.STATEMENTS)
    await admin.execute("RESET ROLE")
    assert await triggers(admin) == before


async def seed(connection: asyncpg.Connection) -> dict[str, UUID]:
    """Seed two people in a shared space, engrams, links and dreams.

    Before any hostile object exists: these statements compare text too.

    :param connection: the seeding connection
    :returns: identifiers, by a short name
    """
    names = "owner other space a b c d direct helped dreamt planning applied theirs"
    ids = {name: uuid4() for name in names.split()}
    for name in ("owner", "other"):
        await connection.execute(
            "INSERT INTO persons (id, email, display_name, subject) "
            "VALUES ($1, $2 || '@example.test', $2, $2 || '-subject')",
            ids[name],
            name,
        )
    await connection.execute(
        "INSERT INTO spaces (id, slug, kind, owner_person_id) "
        "VALUES ($1, 'shared', 'shared', $2)",
        ids["space"],
        ids["owner"],
    )
    for name in ("owner", "other"):
        await connection.execute(
            "INSERT INTO memberships (person_id, space_id, role, alias) "
            "VALUES ($1, $2, 'member', 'shared')",
            ids[name],
            ids["space"],
        )
    for name in "abcd":
        await connection.execute(
            "INSERT INTO engrams (id, space_id, path, title, body, reference_targets) "
            "VALUES ($1, $2, $3 || '.md', $3, 'Body.', '{}')",
            ids[name],
            ids["space"],
            name,
        )
    # Each link's words are gone from its engram, so a helper retires it.
    for name, source in (("direct", "a"), ("helped", "c"), ("dreamt", "d")):
        await connection.execute(
            "INSERT INTO links (id, from_engram_id, to_engram_id, target_text, author_id) "
            "VALUES ($1, $2, $3, 'b', $4)",
            ids[name],
            ids[source],
            ids["b"],
            ids["owner"],
        )
    for name, person, status in (
        ("planning", "owner", "planning"),
        ("applied", "owner", "applied"),
        ("theirs", "other", "planning"),
    ):
        await connection.execute(
            "INSERT INTO dreams (id, person_id, status) VALUES ($1, $2, $3)",
            ids[name],
            ids[person],
            status,
        )
    return ids


async def become_the_app(connection: asyncpg.Connection, person: UUID) -> None:
    """Switch to the role the app has in this database, acting for one person.

    That role owns the tables here, and row security is forced on it. The
    stand-in the helper tests use has no rights on the tables of a database
    the fixture did not build.

    :param connection: a superuser connection inside a transaction
    :param person: the person to act for
    """
    await connection.execute("SET LOCAL ROLE reef")
    await connection.execute(
        "SELECT pg_catalog.set_config('app.person_id', $1, true)", str(person)
    )


async def dream(connection: asyncpg.Connection, dream_id: str, space: UUID) -> None:
    """Say which dream, if any, the rest of the transaction belongs to.

    :param connection: the database connection
    :param dream_id: the dream's identifier, or an empty string for none
    :param space: the space the dream may write
    """
    await connection.execute(
        "SELECT pg_catalog.set_config('app.dream_id', $1, true), "
        "pg_catalog.set_config('app.dream_space_id', $2, true)",
        dream_id,
        str(space) if dream_id else "",
    )


async def outcome(connection: asyncpg.Connection, query: str, *args):
    """Run one statement and say how it ended.

    In a savepoint, so that a refusal leaves the transaction usable.

    :param connection: the database connection
    :param query: a statement that returns one value
    :param args: the statement's arguments
    :returns: the value, or the message of the exception a function raised
    """
    try:
        async with connection.transaction():
            return await connection.fetchval(query, *args)
    except asyncpg.RaiseError as error:
        return error.message


async def write_revisions(connection: asyncpg.Connection, ids: dict[str, UUID]) -> dict:
    """Insert into ``revisions`` once for every branch of the function.

    As the app role, so the row security on ``dreams`` applies to what the
    function reads, as it does in the app.

    :param connection: a superuser connection inside a transaction
    :param ids: what :func:`seed` made
    :returns: the stored channel or the refusal, by case
    """
    await become_the_app(connection, ids["owner"])
    cases = (
        ("no dream, person", None, "person"),
        ("no dream, no channel", None, None),
        ("no dream, dream", None, "dream"),
        ("empty dream, assistant", "", "assistant"),
        ("planning dream, assistant", str(ids["planning"]), "assistant"),
        ("planning dream, no channel", str(ids["planning"]), None),
        ("applied dream", str(ids["applied"]), "assistant"),
        ("somebody else's dream", str(ids["theirs"]), "assistant"),
        ("unknown dream", str(uuid4()), "assistant"),
    )
    found = {}
    for name, dream_id, channel in cases:
        if dream_id is not None:
            await dream(connection, dream_id, ids["space"])
        found[name] = await outcome(
            connection, INSERT_REVISION, ids["a"], ids["owner"], channel
        )
    await dream(connection, "", ids["space"])
    await connection.execute("RESET ROLE")
    return found


async def write_links(connection: asyncpg.Connection, ids: dict[str, UUID]) -> dict:
    """Update ``links`` directly and through two helpers.

    The function has one branch. An insert does not fire the trigger.

    :param connection: a superuser connection inside a transaction
    :param ids: what :func:`seed` made
    :returns: the version, and the status where a helper set it, by case
    """
    read = "SELECT version, status::text FROM links WHERE id = $1"
    found = {
        "inserted": await connection.fetchval(
            "SELECT version FROM links WHERE id = $1", ids["direct"]
        ),
        "updated": await outcome(connection, UPDATE_LINK, ids["direct"]),
        "updated with a version given": await outcome(
            connection,
            "UPDATE links SET version = 40 WHERE id = $1 RETURNING version",
            ids["direct"],
        ),
    }
    await become_the_app(connection, ids["owner"])
    await connection.execute("SELECT reef_retire_links($1)", ids["c"])
    await dream(connection, str(ids["planning"]), ids["space"])
    retired = await connection.fetch(
        "SELECT id FROM reef_dream_retire_links($1)", ids["d"]
    )
    assert [row["id"] for row in retired] == [ids["dreamt"]]
    await dream(connection, "", ids["space"])
    await connection.execute("RESET ROLE")
    found["retired by the helper"] = tuple(
        await connection.fetchrow(read, ids["helped"])
    )
    found["retired by the dream-time helper"] = tuple(
        await connection.fetchrow(read, ids["dreamt"])
    )
    return found


async def write_spaces(connection: asyncpg.Connection, ids: dict[str, UUID]) -> dict:
    """Update ``spaces`` directly and through two helpers.

    The trigger fires only for a write that names the owner column. The app
    role may not write that column, so the direct writes are a superuser's.

    :param connection: a superuser connection inside a transaction
    :param ids: what :func:`seed` made
    :returns: whether an outside model is still allowed, by case
    """
    space, owner, other = ids["space"], ids["owner"], ids["other"]
    allow = "UPDATE spaces SET allow_outside_model = true WHERE id = $1"
    read = "SELECT allow_outside_model FROM spaces WHERE id = $1"
    await connection.execute(allow, space)
    found = {
        "another column": await connection.fetchval(
            "UPDATE spaces SET slug = 'renamed' WHERE id = $1 "
            "RETURNING allow_outside_model",
            space,
        ),
        "the same owner": await connection.fetchval(
            "UPDATE spaces SET owner_person_id = $2 WHERE id = $1 "
            "RETURNING allow_outside_model",
            space,
            owner,
        ),
        "a new owner": await connection.fetchval(
            "UPDATE spaces SET owner_person_id = $2 WHERE id = $1 "
            "RETURNING allow_outside_model",
            space,
            other,
        ),
        "a new owner, consent given in the same write": await connection.fetchval(
            "UPDATE spaces SET owner_person_id = $2, allow_outside_model = true "
            "WHERE id = $1 RETURNING allow_outside_model",
            space,
            owner,
        ),
    }
    await become_the_app(connection, owner)
    given = await connection.fetchval(
        "SELECT reef_allow_outside_model($1, true)", space
    )
    found["consent given through the helper"] = (
        given,
        await connection.fetchval(read, space),
    )
    handed = await connection.fetchval(
        "SELECT reef_transfer_space_ownership($1, $2)", space, other
    )
    await connection.execute("RESET ROLE")
    found["handed on through the helper"] = (
        handed,
        await connection.fetchval(read, space),
    )
    assert other == await connection.fetchval(
        "SELECT owner_person_id FROM spaces WHERE id = $1", space
    )
    return found


async def test_a_revision_gets_its_channel_as_before(either) -> None:
    """Every branch: no dream, an empty dream setting, a dream that is being
    planned, and three dreams that are not this person's to write for. No
    helper function inserts a revision, so every case is a direct write."""
    assert await write_revisions(either, await seed(either)) == REVISIONS


async def test_a_link_counts_its_changes_as_before(either) -> None:
    """A direct update, an update that tries to set the version, and an
    update from inside each of two helpers that run with their owner's
    rights. Only the trigger raises the version in all of them."""
    assert await write_links(either, await seed(either)) == LINKS


async def test_a_new_owner_withdraws_consent_as_before(either) -> None:
    """Both branches, and a write that does not fire the trigger. The helper
    that hands a space on also withdraws consent itself."""
    assert await write_spaces(either, await seed(either)) == SPACES


async def test_new_functions_do_not_call_objects_in_public(
    admin: asyncpg.Connection,
) -> None:
    """Each hostile object raises when called. With all of them in place,
    every write gives its ordinary result.

    The trigger functions run here for the first time in this session, after
    the hostile objects exist, so nothing was looked up before them.

    ``reef_reset_outside_consent`` has no test of its own kind. It compares
    two ``uuid`` values and sets a ``boolean``; its previous search path named
    the system catalog first, and nothing can fit ``uuid = uuid`` better than
    the built-in does.
    """
    ids = await seed(admin)
    await apply(admin, HOSTILE_SETTING + HOSTILE_EQUALS + HOSTILE_PLUS)
    assert await write_revisions(admin, ids) == REVISIONS
    assert await write_links(admin, ids) == LINKS
    assert await write_spaces(admin, ids) == SPACES


@pytest.mark.parametrize(
    "hostile,write,subject,message",
    [
        (HOSTILE_SETTING, INSERT_REVISION, "a", "hostile setting"),
        (HOSTILE_EQUALS, INSERT_REVISION, "a", "hostile equals"),
        (HOSTILE_PLUS, UPDATE_LINK, "direct", "hostile plus"),
    ],
)
async def test_previous_functions_did_call_them(
    admin: asyncpg.Connection,
    hostile: tuple[str, ...],
    write: str,
    subject: str,
    message: str,
) -> None:
    """The proof that the hostile objects bite: with the previous
    definitions restored, an ordinary write reaches the object in
    ``public``. Both functions looked there before the system catalog."""
    ids = await seed(admin)
    await apply(admin, MIGRATION.BACKWARDS)
    await apply(admin, hostile)
    args = (ids[subject], ids["owner"], "person") if subject == "a" else (ids[subject],)
    with pytest.raises(asyncpg.RaiseError, match=message):
        await admin.fetchval(write, *args)
