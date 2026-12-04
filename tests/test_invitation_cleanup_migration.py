"""Upgrade a database retaining the obsolete timestamp invitation helpers."""

import asyncio
import json
import os
import sys
from datetime import timedelta
from uuid import UUID

import asyncpg
import pytest
import pytest_asyncio
from test_migration_chain import (
    _admin_dsn,
    _repo_root,
    build_by_migrating,
    drop_database,
)

DATABASE = "reef_invitation_cleanup_drill"
PREVIOUS = "2026-11-27T08:00:00:000000"
MIGRATION_ID = "2026-11-30T10:00:00:000000"
OBSOLETE = {
    "reef_invites_minted(timestamp without time zone)",
    "reef_oldest_invite(timestamp without time zone)",
}
CURRENT = {"reef_invites_minted(integer)", "reef_oldest_invite(integer)"}
INVITERS = [UUID(int=n) for n in (1, 2, 3)]


@pytest_asyncio.fixture
async def preceding():
    """Build the previous schema, with guaranteed disposal on assertion failure."""
    try:
        yield await build_by_migrating(DATABASE, upto=PREVIOUS)
    finally:
        await drop_database(DATABASE)


async def _run(dsn: str, *args: str) -> tuple[int, str]:
    """Run a real entry point against this drill database only."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        *args,
        env={
            **os.environ,
            "DATABASE_URL": dsn,
            "REEF_MIGRATION_DATABASE_URL": dsn,
        },
        cwd=_repo_root(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    stdout, _ = await process.communicate()
    return process.returncode, stdout.decode()


async def _upgrade(dsn: str) -> None:
    """Use the deployment wrapper, including its advisory lock and bookkeeping."""
    code, output = await _run(dsn, "scripts/migrate.py")
    # Piccolo can print failure while exiting zero.
    assert code == 0 and "The command failed" not in output, output


async def _functions(connection: asyncpg.Connection) -> dict:
    """Snapshot every public function, including identity, body and rights."""
    return {
        row["signature"]: dict(row)
        for row in await connection.fetch(
            "SELECT p.oid, p.oid::regprocedure::text AS signature, "
            "pg_get_functiondef(p.oid) AS definition, p.proowner, p.proacl "
            "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND p.prokind = 'f'"
        )
    }


async def _add_obsolete(connection: asyncpg.Connection) -> None:
    """Model the earlier cutoff API alongside the live integer overloads."""
    for name, result, aggregate in (
        ("reef_invites_minted", "bigint", "count(*)"),
        ("reef_oldest_invite", "timestamp", "min(created_at)"),
    ):
        await connection.execute(
            f"CREATE FUNCTION public.{name}(p_since timestamp) RETURNS {result} "
            "LANGUAGE sql STABLE SECURITY DEFINER "
            "SET search_path = pg_catalog, public, pg_temp AS $body$ "
            f"SELECT {aggregate} FROM public.persons "
            "WHERE invited_by_person_id = "
            "NULLIF(current_setting('app.person_id', true), '')::uuid "
            "AND created_at >= p_since $body$"
        )
        await connection.execute(
            f"ALTER FUNCTION public.{name}(timestamp) OWNER TO reef_authz"
        )
        await connection.execute(
            f"REVOKE ALL ON FUNCTION public.{name}(timestamp) FROM PUBLIC"
        )
        await connection.execute(
            f"GRANT EXECUTE ON FUNCTION public.{name}(timestamp) TO reef_probe"
        )


async def _invitation_status(dsn: str) -> list:
    """Call the application's real APIs as the non-owner application stand-in."""
    code, output = await _run(
        dsn.replace("reef:reef@", "reef_probe:probe@"),
        "-c",
        """
import asyncio
import json
from uuid import UUID
from reef.access import Principal
from reef.db import transaction_scope
from reef.invitations import invites_left, next_invite_at

async def main():
    result = []
    async with transaction_scope():
        for n in (1, 2, 3):
            person = Principal(UUID(int=n), f'inviter{n}@example.test')
            result.append([await invites_left(person), await next_invite_at(person)])
    print(json.dumps(result, default=str))

asyncio.run(main())
""",
    )
    assert code == 0, output
    return json.loads(output)


async def _integer_status(dsn: str) -> list:
    """Measure the live overloads explicitly while both signatures coexist."""
    connection = await asyncpg.connect(dsn.replace("reef:reef@", "reef_probe:probe@"))
    try:
        result = []
        async with connection.transaction():
            for inviter in INVITERS:
                await connection.execute(
                    "SELECT set_config('app.person_id', $1, true)", str(inviter)
                )
                row = await connection.fetchrow(
                    "SELECT greatest(0, 5 - reef_invites_minted($1::integer)) AS left, "
                    "reef_oldest_invite($1::integer) + interval '30 days' AS next",
                    30,
                )
                result.append([row["left"], str(row["next"]) if row["next"] else None])
        return result
    finally:
        await connection.close()


async def test_upgrade_removes_only_obsolete_overloads_preserving_invitations(
    preceding,
):
    admin = await asyncpg.connect(_admin_dsn(DATABASE))
    try:
        await _add_obsolete(admin)
        before = await _functions(admin)
        assert OBSOLETE | CURRENT <= before.keys()
        # Check catalog dependencies before attempting the drop. String-bodied
        # SQL calls are checked separately in the source/caller audit.
        assert (
            await admin.fetch(
                "SELECT pg_describe_object(classid, objid, objsubid) FROM pg_depend "
                "WHERE refclassid = 'pg_proc'::regclass "
                "AND refobjid = ANY($1::oid[])",
                [before[name]["oid"] for name in OBSOLETE],
            )
            == []
        )
        now = await admin.fetchval("SELECT LOCALTIMESTAMP")
        for inviter, ages in zip(INVITERS, ([20, 10, 40], [25, 15, 5, 2, 1], [])):
            await admin.execute(
                "INSERT INTO persons (id, email, display_name) VALUES ($1, $2, 'Inviter')",
                inviter,
                f"inviter{inviter.int}@example.test",
            )
            for age in ages:
                await admin.execute(
                    "INSERT INTO persons "
                    "(id, email, display_name, invited_by_person_id, created_at) "
                    "VALUES (gen_random_uuid(), $1, 'Invitee', $2, $3)",
                    f"invitee{inviter.int}-{age}@example.test",
                    inviter,
                    now - timedelta(days=age),
                )
        rows = await admin.fetch("SELECT * FROM persons ORDER BY id")
        status = await _integer_status(preceding)
        assert status == [
            [3, str(now + timedelta(days=10))],
            [0, str(now + timedelta(days=5))],
            [5, None],
        ]
        # asyncpg cannot resolve an untyped parameter with both overloads.
        with pytest.raises(AssertionError, match="AmbiguousFunctionError"):
            await _invitation_status(preceding)

        # Check this migration's exact effect before the deployment wrapper
        # also applies newer migrations which legitimately change helpers.
        from reef.piccolo_migrations.reef_2026_11_30t10_00_00_000000 import STATEMENTS

        async with admin.transaction():
            for statement in STATEMENTS:
                await admin.execute(statement)
        after = await _functions(admin)
        assert OBSOLETE.isdisjoint(after), "upgrade left obsolete timestamp overloads"
        assert after == {
            name: row for name, row in before.items() if name not in OBSOLETE
        }
        await _upgrade(preceding)
        after = await _functions(admin)
        # The deployment wrapper also applies later migrations, which may add
        # nullable columns. Every original field and row must remain intact.
        original_columns = tuple(rows[0].keys())
        after_rows = await admin.fetch("SELECT * FROM persons ORDER BY id")
        assert [
            {name: row[name] for name in original_columns} for row in after_rows
        ] == [dict(row) for row in rows]
        assert await _integer_status(preceding) == status
        assert await _invitation_status(preceding) == status
        await _upgrade(preceding)
        assert await _functions(admin) == after
    finally:
        await admin.close()


async def test_dependency_stops_upgrade_and_rolls_back_both_drops(preceding):
    admin = await asyncpg.connect(_admin_dsn(DATABASE))
    try:
        await _add_obsolete(admin)
        # Depend on the SECOND drop so this also proves the first rolls back.
        await admin.execute(
            "CREATE VIEW public.invitation_dependency AS "
            "SELECT public.reef_oldest_invite(timestamp '2026-01-01') AS oldest"
        )
        before = await _functions(admin)

        _, output = await _run(preceding, "scripts/migrate.py")

        assert "The command failed" in output, output
        assert "depend" in output.lower(), output
        assert await _functions(admin) == before
        assert await admin.fetchval("SELECT to_regclass('invitation_dependency')")
        assert not await admin.fetchval(
            "SELECT EXISTS (SELECT 1 FROM migration WHERE name = $1 AND app_name = 'reef')",
            MIGRATION_ID,
        )
    finally:
        await admin.close()


async def test_clean_install_and_reapplication_leave_live_functions_unchanged():
    from reef.piccolo_migrations.reef_2026_11_30t10_00_00_000000 import STATEMENTS

    try:
        dsn = await build_by_migrating(DATABASE)
        connection = await asyncpg.connect(dsn)
        try:
            before = await _functions(connection)
            assert CURRENT <= before.keys()
            assert OBSOLETE.isdisjoint(before)
            assert await connection.fetchval(
                "SELECT EXISTS (SELECT 1 FROM migration "
                "WHERE name = $1 AND app_name = 'reef')",
                MIGRATION_ID,
            )
            for _ in range(2):
                async with connection.transaction():
                    for statement in STATEMENTS:
                        await connection.execute(statement)
                assert await _functions(connection) == before
            await _upgrade(dsn)
            assert await _functions(connection) == before
        finally:
            await connection.close()
    finally:
        await drop_database(DATABASE)
