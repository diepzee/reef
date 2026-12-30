"""Exercise the frozen admission upgrade and rollback on the isolated test DB."""

from reef.piccolo_migrations.reef_2026_12_30t16_10_00_000000 import (
    BACKWARDS,
    STATEMENTS,
)
from reef.rls import open_door_statements


def test_migration_matches_runtime_ddl():
    assert STATEMENTS == open_door_statements()


async def test_upgrade_rollback_and_reapply_keep_one_admission_function(seed):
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
        assert (
            await seed.fetchval(
                "SELECT to_regprocedure('reef_open_door_admit(text,text,text,int)')"
            )
            is None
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
