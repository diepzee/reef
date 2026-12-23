"""The app role must be able to use every table a migration adds.

Production connected as ``rif_app`` until 23 December 2026, so grants written
before that had to reach both names.
"""

import importlib
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from test_migration_chain import _admin_dsn, build_by_migrating, drop_database

import reef.piccolo_migrations as migrations

DATABASE = "reef_role_grants_drill"
#: The first migration after the roles got their ``reef`` names.
RENAMED = "reef_2026_11_20t10_00_00_000000"
#: The last migration written while production still connected as ``rif_app``.
LAST_WITH_BOTH = "reef_2026_12_23t10_00_00_000000"


def _modules() -> list[str]:
    """List the migrations written while both names were in use.

    :returns: module names, oldest first
    """
    folder = Path(migrations.__path__[0])
    return sorted(
        p.stem for p in folder.glob("reef_*.py") if RENAMED <= p.stem <= LAST_WITH_BOTH
    )


@pytest.mark.parametrize("name", _modules())
def test_a_grant_to_the_new_role_also_reaches_the_old_one(name: str) -> None:
    """The test database has only the new names, so nothing else notices.

    :param name: the migration module
    """
    module = importlib.import_module(f"reef.piccolo_migrations.{name}")
    statements = getattr(module, "STATEMENTS", [])
    for new, old in (("reef_app", "rif_app"), ("reef_probe", "rif_probe")):
        granted = {
            statement.replace(new, old)
            for statement in statements
            if f"TO {new}" in statement and "GRANT" in statement
        }
        assert granted <= set(statements)


@pytest_asyncio.fixture(scope="module")
async def drilled():
    """Build a database with the whole chain.

    :returns: its superuser DSN
    """
    await build_by_migrating(DATABASE)
    try:
        yield _admin_dsn(DATABASE)
    finally:
        await drop_database(DATABASE)


async def test_the_old_app_role_can_use_gather_history(drilled: str) -> None:
    """Repair a table whose grants went to the new names only.

    :param drilled: superuser DSN of the migrated database
    """
    module = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_23t10_00_00_000000"
    )
    connection = await asyncpg.connect(drilled)
    transaction = connection.transaction()
    await transaction.start()
    try:
        await connection.execute(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') "
            "THEN CREATE ROLE rif_app; END IF; END $$"
        )
        await connection.execute("REVOKE ALL ON gather_provenance FROM rif_app")
        for statement in module.STATEMENTS:
            await connection.execute(statement)
        for right in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            assert await connection.fetchval(
                "SELECT has_table_privilege('rif_app', 'gather_provenance', $1)", right
            )
    finally:
        await transaction.rollback()
        await connection.close()


async def test_the_app_role_can_use_artifacts(drilled: str) -> None:
    """Only ``reef_app`` exists in production, and history stays read-only.

    :param drilled: superuser DSN of the migrated database
    """
    module = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_24t10_00_00_000000"
    )
    connection = await asyncpg.connect(drilled)
    transaction = connection.transaction()
    await transaction.start()
    try:
        await connection.execute(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') "
            "THEN CREATE ROLE reef_app; END IF; END $$"
        )
        for statement in module.STATEMENTS:
            if "GRANT" in statement:
                await connection.execute(statement)
        for table in ("artifacts", "artifact_versions", "artifact_sources"):
            for right in ("SELECT", "INSERT", "DELETE", "UPDATE"):
                assert await connection.fetchval(
                    "SELECT has_table_privilege('reef_app', $1, $2)", table, right
                ) is (right in ("SELECT", "INSERT") or table == "artifacts")
    finally:
        await transaction.rollback()
        await connection.close()
