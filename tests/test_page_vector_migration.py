"""Exercise the change of a page's search vector through the real migration chain."""

import asyncio
import importlib
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest_asyncio
from test_migration_chain import (
    _admin_dsn,
    _repo_root,
    build_by_migrating,
    drop_database,
)

from reef.config import get_settings
from reef.search import PAGE_VECTOR

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import unread_text

MIGRATION = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_12_13t15_00_00_000000"
)
CREATED = importlib.import_module(
    "reef.piccolo_migrations.reef_2026_11_21t12_00_00_000000"
)
DATABASE = "reef_page_vector_drill"
PREFIX = "ALTER TABLE file_pages ALTER COLUMN search_vector SET EXPRESSION AS "

#: One page per case, and a page neither case touches.
PAGES = [
    "Zet het in een <script> tag. De zebraquilt ligt op zolder.",
    "De regels staan in <style>. De zebraquilt ligt op zolder.",
    'Een link <a href=" zonder einde. De zebraquilt ligt op zolder \\n',
    "Een regel<br>zonder meer. De zebraquilt ligt op zolder.",
]

#: The report's numbers for :data:`PAGES`, before and after.
OLD = {"texts": 4, "unread": 3, "to_the_end": 3, "stopped": 1, "skipped": 2}
NEW = {"texts": 4, "unread": 0, "to_the_end": 0, "stopped": 0, "skipped": 0}


async def column(connection: asyncpg.Connection) -> asyncpg.Record:
    """Read how ``file_pages.search_vector`` is declared, and who may use it.

    :param connection: the database connection
    :returns: its expression, kind, type, place and the table's grants
    """
    return await connection.fetchrow(
        "SELECT pg_get_expr(d.adbin, d.adrelid) AS expression, a.attgenerated, "
        "a.atttypid::regtype::text AS type, a.attnum, a.attacl, c.relacl "
        "FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
        "JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
        "WHERE a.attrelid = 'file_pages'::regclass AND a.attname = 'search_vector'"
    )


async def found(connection: asyncpg.Connection) -> int:
    """Count the pages whose stored vector holds the word behind each case.

    :param connection: the database connection
    :returns: how many pages word search finds by ``zebraquilt``
    """
    return await connection.fetchval(
        "SELECT count(*) FROM file_pages WHERE search_vector @@ 'zebraquilt'::tsquery"
    )


async def reported(connection: asyncpg.Connection) -> dict[str, int]:
    """Run the report's statement and return its numbers for pages.

    :param connection: a connection that row security does not hold back
    :returns: the counts of ``file_pages``
    """
    rows = await connection.fetch(unread_text.COUNT_SQL)
    [row] = [row for row in rows if row["kind"] == "file_pages"]
    return {name: row[name] for name in unread_text._COUNTS}


async def seed_pages(connection: asyncpg.Connection) -> UUID:
    """Seed one person's file with :data:`PAGES`.

    :param connection: the seeding connection
    :returns: the file's identifier
    """
    owner, space = uuid4(), uuid4()
    await connection.execute(
        "INSERT INTO persons (id, email, display_name, subject) "
        "VALUES ($1, 'owner@example.test', 'Owner', 'subject')",
        owner,
    )
    await connection.execute(
        "INSERT INTO spaces (id, slug, kind, owner_person_id) "
        "VALUES ($1, 'personal', 'personal', $2)",
        space,
        owner,
    )
    file = await connection.fetchval(
        "INSERT INTO attachments (id, space_id, object_key, filename, mime, "
        "byte_size, description, status) VALUES (gen_random_uuid(), $1, "
        "'attachments/x', 'x.txt', 'text/plain', 1, 'x', 'ready') RETURNING id",
        space,
    )
    await connection.execute(
        "INSERT INTO file_pages (id, attachment_id, number, text, reader) "
        "SELECT gen_random_uuid(), $1, number, text, 'plain' "
        "FROM unnest($2::text[]) WITH ORDINALITY AS pages(text, number)",
        file,
        PAGES,
    )
    return file


async def piccolo(dsn: str, direction: str, *arguments: str) -> None:
    """Run Piccolo's own migration command against the drill database.

    :param dsn: the database, as the owning role
    :param direction: ``forwards`` or ``backwards``
    :param arguments: what follows the app's name
    :raises AssertionError: if the command does not complete
    """
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "piccolo.main",
        "migrations",
        direction,
        "reef",
        *arguments,
        env={**os.environ, "DATABASE_URL": dsn},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=_repo_root(),
    )
    stdout, _ = await process.communicate()
    output = stdout.decode()
    assert process.returncode == 0 and "The command failed" not in output, output


@pytest_asyncio.fixture(scope="module")
async def preceding() -> AsyncIterator[str]:
    """Build the schema as it was before this migration, with pages in it.

    :returns: the database DSN, as the migration role
    """
    dsn = await build_by_migrating(DATABASE, upto="2026-12-13T10:00:00:000000")
    admin = await asyncpg.connect(_admin_dsn(DATABASE))
    try:
        await seed_pages(admin)
        yield dsn
    finally:
        await admin.close()
        await drop_database(DATABASE)


def test_the_fixed_expression_matches_the_current_declaration() -> None:
    """The deployed column and the column behaviour tests use agree."""
    assert MIGRATION.STATEMENTS[-1] == f"{PREFIX}({PAGE_VECTOR})"


def test_the_way_back_is_the_expression_the_column_was_created_with() -> None:
    """Reversing gives the column of ``2026-11-21T12:00:00`` again."""
    expression = MIGRATION.BACKWARDS[-1].removeprefix(PREFIX)
    assert expression != MIGRATION.BACKWARDS[-1]
    assert CREATED.SEARCH_VECTOR.endswith(f"GENERATED ALWAYS AS {expression} STORED")


async def test_every_page_is_read_again_forwards_and_as_before_backwards(
    preceding: str,
) -> None:
    """Stored vectors follow the expression, both ways, and nothing else moves.

    First with the fixed statements, twice, as the migration role. Then with
    Piccolo's own commands, which is how a deploy and a reversal run them.
    """
    app = await asyncpg.connect(preceding)
    admin = await asyncpg.connect(_admin_dsn(DATABASE))
    built = await asyncpg.connect(get_settings().database.test_url)
    try:
        declared = (await column(built))["expression"]
        before = await column(app)
        assert before["expression"] != declared
        assert (await found(admin), await reported(admin)) == (1, OLD)

        for _ in range(2):
            async with app.transaction():
                for statement in MIGRATION.STATEMENTS:
                    await app.execute(statement)
            after = await column(app)
            assert after["expression"] == declared
            assert tuple(after)[1:] == tuple(before)[1:]
            assert (await found(admin), await reported(admin)) == (4, NEW)

        async with app.transaction():
            for statement in MIGRATION.BACKWARDS:
                await app.execute(statement)
        assert await column(app) == before
        assert (await found(admin), await reported(admin)) == (1, OLD)

        await piccolo(preceding, "forwards", MIGRATION.ID)
        assert (await column(app))["expression"] == declared
        assert (await found(admin), await reported(admin)) == (4, NEW)

        await piccolo(preceding, "backwards", MIGRATION.ID, "--auto_agree")
        assert await column(app) == before
        assert (await found(admin), await reported(admin)) == (1, OLD)
    finally:
        await built.close()
        await admin.close()
        await app.close()
