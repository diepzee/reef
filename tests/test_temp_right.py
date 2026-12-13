"""The app role cannot make temporary tables.

Postgres gives every role that right in a new database, through a grant to
``PUBLIC``. ``scripts/provision_temp_right.sql`` takes it away, and only the
database's owner or a superuser can run it with effect. The ``schema``
fixture runs that same file on the test database, so the whole suite runs
without the right, as production should.

Where this differs from production: here the suite's own role owns the
database and runs the script. In production the app role does not own the
database, and which role does must be checked there.
"""

from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio
from conftest import PROBE_ROLE, run_temp_right_script

from reef.config import get_settings

GRANT = "DO $$BEGIN EXECUTE format('GRANT TEMPORARY ON DATABASE %I TO {}', current_database()); END$$"
"""Give the right back to one role, whatever the test database is called."""


@pytest_asyncio.fixture
async def owner() -> AsyncIterator[asyncpg.Connection]:
    """Work as the database's owner in a transaction which rolls back.

    :returns: a connection as the suite's own role
    """
    connection = await asyncpg.connect(get_settings().database.test_url)
    transaction = connection.transaction()
    await transaction.start()
    try:
        yield connection
    finally:
        await transaction.rollback()
        await connection.close()


async def test_the_app_role_cannot_make_a_temporary_table(probe) -> None:
    """The stand-in for the app role is refused, in words and in fact."""
    assert not await probe.fetchval(
        "SELECT has_database_privilege(current_user, current_database(), 'TEMPORARY')"
    )
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await probe.execute("CREATE TEMP TABLE scratch (id integer)")


async def test_the_helper_owner_cannot_either(owner) -> None:
    """The helpers run as their owner. Nothing was granted back to it."""
    assert await owner.fetch(
        "SELECT rolname FROM pg_roles WHERE rolname IN ('reef_authz', 'rif_authz') "
        "AND NOT has_database_privilege(rolname, current_database(), 'TEMPORARY')"
    )


async def test_the_owner_of_the_database_keeps_the_right(owner) -> None:
    """An owner needs no grant, which is why the app role must not be one."""
    await owner.execute("CREATE TEMP TABLE scratch (id integer) ON COMMIT DROP")


async def test_the_script_can_run_again(owner) -> None:
    """A second and third run change nothing."""
    acl = "SELECT datacl::text FROM pg_database WHERE datname = current_database()"
    before = await owner.fetchval(acl)
    for _ in range(2):
        await run_temp_right_script(owner)
    assert await owner.fetchval(acl) == before


async def test_the_script_fails_when_an_app_role_holds_its_own_grant(owner) -> None:
    """Revoking from everybody does not remove a grant made to one role. The
    script must say so, not report success."""
    await owner.execute(GRANT.format(PROBE_ROLE))
    with pytest.raises(asyncpg.RaiseError, match="can still make temporary tables"):
        await run_temp_right_script(owner)


async def test_the_script_fails_for_a_role_that_may_not_revoke(seed) -> None:
    """For a role that does not own the database, Postgres only warns and
    changes nothing. The script must fail then.

    A superuser hands the right back and becomes the app role's stand-in,
    all in a transaction which rolls back."""
    transaction = seed.transaction()
    await transaction.start()
    try:
        await seed.execute(GRANT.format("PUBLIC"))
        await seed.execute(f"SET LOCAL ROLE {PROBE_ROLE}")
        with pytest.raises(asyncpg.RaiseError, match="PUBLIC still holds TEMPORARY"):
            await run_temp_right_script(seed)
    finally:
        await transaction.rollback()
