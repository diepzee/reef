"""Exercise the frozen admission upgrade and rollback on the isolated test DB."""

from reef.piccolo_migrations.reef_2026_12_30t16_10_00_000000 import (
    BACKWARDS,
    STATEMENTS,
)
from reef.rls import open_door_statements


def test_migration_matches_runtime_ddl():
    assert STATEMENTS == open_door_statements()


async def test_upgrade_rollback_and_reapply_keep_distinct_admission_signatures(seed):
    async with seed.transaction():
        # Match the owner used by real migrations, not the seeding superuser.
        await seed.execute("SET LOCAL ROLE reef")
        for statement in BACKWARDS:
            await seed.execute(statement)
        assert await seed.fetchval(
            "SELECT to_regprocedure('reef_open_door_admit(text,text,text,int)')"
        )
        for statement in STATEMENTS * 2:
            await seed.execute(statement)
        assert await seed.fetchval(
            "SELECT to_regprocedure('reef_open_door_admit(text,text,text,int)')"
        )
        signature = "reef_open_door_admit(text,text,text,int,int)"
        assert await seed.fetchval(
            "SELECT has_function_privilege('reef_probe', $1, 'EXECUTE')", signature
        )
        for seats, per_hour in [(None, 1), (1, None), (0, 1), (1, 0)]:
            rows = await seed.fetch(
                "SELECT * FROM reef_open_door_admit('zero@example.test', 'zero', 'Zero', $1, $2)",
                seats,
                per_hour,
            )
            assert rows == []


async def test_old_app_call_after_forward_migration_refuses_without_side_effects(
    seed, graph
):
    """The prior app's four-argument SELECT must return None, not SQL failure."""
    from reef.identity import _one

    invited = await graph.person("old-build@example.test", "Existing invitation")
    before_persons = await seed.fetchval("SELECT count(*) FROM persons")
    async with seed.transaction():
        await seed.execute("SET LOCAL ROLE reef")
        for statement in BACKWARDS + STATEMENTS:
            await seed.execute(statement)
        signature = "reef_open_door_admit(text,text,text,int)"
        rights = await seed.fetchrow(
            "SELECT prosecdef,proconfig,pg_get_userbyid(proowner) AS owner "
            "FROM pg_proc WHERE oid=$1::regprocedure",
            signature,
        )
        assert rights["prosecdef"] and rights["owner"] == "reef_authz"
        assert rights["proconfig"] == ["search_path=pg_catalog, pg_temp"]
        assert not await seed.fetchval(
            "SELECT EXISTS(SELECT 1 FROM pg_proc p, aclexplode(p.proacl) a "
            "WHERE p.oid=$1::regprocedure AND a.grantee=0 AND a.privilege_type='EXECUTE')",
            signature,
        )
        await seed.execute("SET LOCAL ROLE reef_probe")
        # Exactly the old opendoor.admit query/decoder, with both a stranger
        # and a pre-existing invitation, even when old configuration is open.
        for email in ("stranger-old-build@example.test", invited.email):
            for seats in (None, 0, 1000000):
                rows = await seed.fetch(
                    "SELECT * FROM reef_open_door_admit($1,$2,$3,$4)",
                    email,
                    "old-provider-subject",
                    "Old app",
                    seats,
                )
                assert _one(rows) is None
        await seed.execute("RESET ROLE")
        assert await seed.fetchval("SELECT count(*) FROM persons") == before_persons
        assert (
            await seed.fetchval("SELECT subject FROM persons WHERE id=$1", invited.id)
            is None
        )
        # BACKWARDS intentionally removes the old budget; the safe overload
        # itself must create no new admissions when the upgrade reinstalls it.
        assert await seed.fetchval("SELECT count(*) FROM open_door_admissions") == 0


async def test_schema_rollback_restores_legacy_admission(seed):
    """Unlike an app-only rollback, an explicit schema rollback restores old rules."""
    transaction = seed.transaction()
    await transaction.start()
    try:
        await seed.execute("SET LOCAL ROLE reef")
        for statement in BACKWARDS:
            await seed.execute(statement)
        await seed.execute("SET LOCAL ROLE reef_probe")
        rows = await seed.fetch(
            "SELECT * FROM reef_open_door_admit($1,$2,$3,$4)",
            "rollback@example.test",
            "rollback-subject",
            "Rollback",
            100,
        )
        assert len(rows) == 1 and rows[0]["person_email"] == "rollback@example.test"
    finally:
        await transaction.rollback()
