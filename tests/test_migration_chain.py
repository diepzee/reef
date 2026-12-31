"""The drill: can a database still be built from nothing?

Every other test in this suite runs against a schema ``conftest`` assembles
from the *current* table definitions and the *current* policy DDL. That is
the right shape for testing behaviour and it is structurally incapable of
catching one class of bug: a migration that cannot run.

Historical migrations run against the schema as it was when they were
written. Anything they reach for that arrived later -- a column, a table --
is refused at the moment they run, and only on a database that has not
already passed them. Production, long past those migrations, never notices.
A fresh deploy notices immediately, and so does the restore drill in
``docs/restore.md``, which is the one procedure nobody wants to discover is
broken.

That is not hypothetical. ``session_epoch`` and ``memberships.alias`` both
landed inside ``enable_statements`` -- which three August migrations call --
and no database could be built from scratch for a day, with every test still
green.

So this runs the real chain, in a real subprocess, against a database created
empty, and then checks that what comes out matches what the fixture builds.
It is the slowest test here by an order of magnitude. It earns it.
"""

import asyncio
import importlib
import os
import sys

import asyncpg
import pytest
import pytest_asyncio
from conftest import seed_dsn

from reef.config import get_settings
from reef.piccolo_migrations.reef_2026_12_29t16_00_00_000000 import (
    BACKWARDS as FOLDERS_BACKWARDS,
)
from reef.piccolo_migrations.reef_2026_12_29t16_00_00_000000 import (
    STATEMENTS as FOLDERS_STATEMENTS,
)
from reef.piccolo_migrations.reef_2026_12_29t22_00_00_000000 import (
    BACKWARDS as STORAGE_BACKWARDS,
)
from reef.piccolo_migrations.reef_2026_12_29t22_00_00_000000 import (
    STATEMENTS as STORAGE_STATEMENTS,
)
from reef.rls import HELPER_SEARCH_PATH

#: Built and dropped per run. Named so a leftover after a hard kill is
#: obviously debris rather than something anybody's data lives in.
DRILL_DATABASE = os.environ.get("REEF_TEST_MIGRATION_DATABASE", "reef_migration_drill")
if not DRILL_DATABASE.startswith("reef_") or not DRILL_DATABASE.endswith(
    ("_test", "_drill")
):
    raise ValueError("Migration drill must use a dedicated Reef test database")

#: What ``docker/initdb`` gives the real databases at cluster bootstrap, and
#: what ``scripts/provision_authz_role.sql`` gives production. The chain is
#: entitled to assume this much and no more; anything else it needs, it must
#: create for itself.

_PROVISION = (
    "ALTER SCHEMA public OWNER TO reef",
    "GRANT CREATE ON SCHEMA public TO reef_authz",
    "GRANT USAGE ON SCHEMA public TO reef_probe",
    "CREATE EXTENSION IF NOT EXISTS pgcrypto",
    "CREATE EXTENSION IF NOT EXISTS vector",
)


def _admin_dsn(database: str) -> str:
    """Return the superuser DSN pointed at ``database``.

    :param database: the database name to connect to
    :returns: a DSN usable by asyncpg
    """
    base, _, _ = seed_dsn().rpartition("/")
    return f"{base}/{database}"


async def _can_create_databases() -> bool:
    """Report whether the seeding credential may create a database.

    :returns: True if the drill can run here
    """
    try:
        connection = await asyncpg.connect(_admin_dsn("postgres"))
    except (OSError, asyncpg.PostgresError):
        return False
    try:
        return bool(
            await connection.fetchval(
                "SELECT rolcreatedb OR rolsuper FROM pg_roles "
                "WHERE rolname = current_user"
            )
        )
    finally:
        await connection.close()


async def build_by_migrating(database: str, upto: str = "all") -> str:
    """Create ``database`` empty and run the real migration chain on it.

    Skips the calling test where the seeding credential cannot create
    databases.

    :param database: the name to create; an existing one is dropped first
    :param upto: the last migration to run, by ID; every one by default
    :returns: the DSN of the migrated database, as the owning role
    :raises AssertionError: if the chain does not complete
    """
    if not await _can_create_databases():
        pytest.skip("the seeding credential cannot create databases")

    await drop_database(database)
    admin = await asyncpg.connect(_admin_dsn("postgres"))
    try:
        await admin.execute(f'CREATE DATABASE "{database}" OWNER reef')
    finally:
        await admin.close()

    provisioner = await asyncpg.connect(_admin_dsn(database))
    try:
        for statement in _PROVISION:
            await provisioner.execute(statement)
    finally:
        await provisioner.close()

    app = _swap_to_app_role(_admin_dsn(database))
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "piccolo.main",
        "migrations",
        "forwards",
        "reef",
        upto,
        env={**os.environ, "DATABASE_URL": app},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=_repo_root(),
    )
    stdout, _ = await process.communicate()
    output = stdout.decode()
    # Piccolo exits 0 even when a migration fails -- it catches the error,
    # prints "The command failed", and falls through to printing its own
    # usage. So the exit code cannot be trusted on its own.
    assert process.returncode == 0 and "The command failed" not in output, (
        f"the migration chain does not run against an empty database:\n{output}"
    )
    return app


async def drop_database(database: str) -> None:
    """Drop ``database`` if it exists, ending whatever still holds it.

    Terminate first: a previous run killed mid-drill leaves a connection
    holding the database, and ``DROP`` would fail on it.

    :param database: the name to drop
    """
    admin = await asyncpg.connect(_admin_dsn("postgres"))
    try:
        await admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = $1 AND pid <> pg_backend_pid()",
            database,
        )
        await admin.execute(f'DROP DATABASE IF EXISTS "{database}"')
    finally:
        await admin.close()


@pytest_asyncio.fixture(scope="module")
async def drilled() -> str:
    """Build a database from nothing by running the real migration chain.

    :returns: the DSN of the migrated database
    :raises AssertionError: if the chain does not complete
    """
    yield await build_by_migrating(DRILL_DATABASE)
    await drop_database(DRILL_DATABASE)


def _repo_root() -> str:
    """Return the directory holding ``piccolo_conf.py``.

    The Piccolo CLI resolves its app registry relative to the working
    directory, so the subprocess cannot inherit pytest's.

    :returns: an absolute path
    """
    import pathlib

    return str(pathlib.Path(__file__).resolve().parent.parent)


def _swap_to_app_role(dsn: str) -> str:
    """Return ``dsn`` with the owning role's credentials.

    Migrations run as ``reef`` locally -- the role that owns the databases --
    not as the superuser that created this one, so the drill exercises the
    privileges the chain actually has.

    :param dsn: a superuser DSN
    :returns: the same target as ``reef``
    """
    scheme, _, rest = dsn.partition("://")
    _, _, hostpart = rest.rpartition("@")
    return f"{scheme}://reef:reef@{hostpart}"


async def _shape(dsn: str) -> dict[str, set]:
    """Return the parts of a schema two builds of it must agree on.

    Grants are included, not just structure: the column-level narrowing on
    ``persons`` and ``spaces`` is a security boundary, and a build that
    reproduced every table and forgot every ``REVOKE`` would look identical
    without it.

    :param dsn: which database to describe
    :returns: columns, functions, policies and update grants, as sets
    """
    connection = await asyncpg.connect(dsn)
    try:
        # Piccolo's own bookkeeping table is excluded throughout: it records
        # which migrations have run, so it exists only where migrations ran.
        # Its absence from the fixture's build is correct, not a divergence.
        columns = await connection.fetch(
            "SELECT table_name, column_name, data_type, is_nullable "
            "FROM information_schema.columns WHERE table_schema = 'public' "
            "AND table_name <> 'migration'"
        )
        functions = await connection.fetch(
            "SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args "
            "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND p.proname LIKE 'reef\\_%'"
        )
        # qual and with_check, not just the name. A predicate rewritten under
        # an unchanged policy name is the failure a name comparison cannot
        # see, and it is the one that matters -- every policy is now created
        # only by a frozen snapshot, the newest being the fixed text in
        # 2026-11-20T10:00:00, so an edit to reef.rls that no new migration
        # re-applies would leave production enforcing the old rule while
        # every test enforced the new one.
        policies = await connection.fetch(
            "SELECT tablename, policyname, cmd, qual, with_check FROM pg_policies "
            "WHERE schemaname = 'public'"
        )
        grants = await connection.fetch(
            "SELECT table_name, column_name, grantee FROM "
            "information_schema.column_privileges WHERE table_schema = 'public' "
            "AND privilege_type = 'UPDATE' AND grantee IN ('reef', 'reef_app') "
            "AND table_name <> 'migration'"
        )
        return {
            "columns": {tuple(row) for row in columns},
            "functions": {tuple(row) for row in functions},
            "policies": {tuple(row) for row in policies},
            "update_grants": {tuple(row) for row in grants},
        }
    finally:
        await connection.close()


async def test_the_chain_runs_against_a_database_created_empty(drilled):
    """The property that was silently false for a day.

    The fixture asserts it; this names it, so a failure reads as what it is
    rather than as an error setting something up.
    """
    assert drilled


async def _share_shape(dsn: str) -> dict[str, set]:
    """Describe sharing constraints, functions, triggers and app privileges.

    :param dsn: the test database to inspect
    :returns: the security details both builds must reproduce
    """
    queries = {
        "constraints": "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid='artifact_shares'::regclass AND contype <> 'n'",
        "indexes": "SELECT indexname, indexdef FROM pg_indexes WHERE tablename='artifact_shares'",
        "rights": "SELECT grantee, column_name, privilege_type FROM information_schema.column_privileges WHERE table_name='artifact_shares' AND grantee IN ('reef_app','reef_probe')",
        "functions": "SELECT proname, pg_get_functiondef(oid), pg_get_userbyid(proowner) FROM pg_proc WHERE proname IN ('reef_link_artifact','reef_shared_artifact','reef_shared_artifacts','reef_edit_shared_artifact','reef_artifact_block_guard','reef_share_stop_guard','reef_erase_person_shares','reef_stop_departed_shares')",
        "triggers": "SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger WHERE tgname IN ('artifact_block_guard','share_stop_guard','erase_person_shares','stop_departed_shares')",
        "security": "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='artifact_shares'::regclass",
    }
    connection = await asyncpg.connect(dsn)
    try:
        return {
            name: {tuple(row) for row in await connection.fetch(sql)}
            for name, sql in queries.items()
        }
    finally:
        await connection.close()


async def test_sharing_migration_matches_live_rules_and_can_roll_back(drilled):
    """The real chain installs every sharing guard and can remove it cleanly."""
    from reef.piccolo_migrations.reef_2026_12_24t18_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )
    from reef.piccolo_migrations.reef_2026_12_24t23_00_00_000000 import (
        BACKWARDS as COMMENT_BACKWARDS,
    )
    from reef.piccolo_migrations.reef_2026_12_24t23_00_00_000000 import (
        STATEMENTS as COMMENT_STATEMENTS,
    )
    from reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000 import (
        BACKWARDS as DATA_BACKWARDS,
    )
    from reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000 import (
        STATEMENTS as DATA_STATEMENTS,
    )

    expected = await _share_shape(get_settings().database.test_url)
    assert await _share_shape(drilled) == expected
    connection = await asyncpg.connect(drilled)
    try:
        async with connection.transaction():
            for statement in [*DATA_BACKWARDS, *COMMENT_BACKWARDS, *BACKWARDS]:
                await connection.execute(statement)
            assert (
                await connection.fetchval("SELECT to_regclass('artifact_shares')")
                is None
            )
            assert (
                await connection.fetchval("SELECT to_regclass('artifacts')")
                == "artifacts"
            )
            for statement in [*STATEMENTS, *COMMENT_STATEMENTS, *DATA_STATEMENTS]:
                await connection.execute(statement)
    finally:
        await connection.close()
    assert await _share_shape(drilled) == expected


async def test_typed_link_migration_can_run_twice(drilled) -> None:
    """Reapplying the fixed SQL preserves the policy and helper definition.

    :param drilled: the database built by the migration chain
    """
    from reef.piccolo_migrations.reef_2026_11_26t15_00_00_000000 import STATEMENTS

    before = await _shape(drilled)
    connection = await asyncpg.connect(drilled)
    try:
        for _ in range(2):
            async with connection.transaction():
                for statement in STATEMENTS:
                    await connection.execute(statement)
        row = await connection.fetchrow(
            "SELECT prosecdef, proconfig, pg_get_function_result(oid) AS result, "
            "has_function_privilege('public', oid, 'EXECUTE') AS public "
            "FROM pg_proc WHERE proname = 'reef_retire_typed_links'"
        )
        assert row["prosecdef"]
        assert row["proconfig"] == ["search_path=pg_catalog, public, pg_temp"]
        assert row["result"] == "void"
        assert not row["public"]
    finally:
        # A later migration has the last word on this helper. Put that back:
        # the other tests here read the database as the whole chain left it.
        from reef.piccolo_migrations.reef_2026_12_13t16_00_00_000000 import (
            STATEMENTS as LATEST,
        )

        async with connection.transaction():
            for statement in LATEST:
                await connection.execute(statement)
        await connection.close()
    assert await _shape(drilled) == before


@pytest.mark.parametrize("part", ["columns", "policies", "update_grants"])
async def test_the_migrated_schema_matches_the_one_the_suite_builds(drilled, part):
    """Migrations and the fixture must converge, or the suite proves nothing.

    Every other test runs against the fixture's assembly of the current DDL.
    If the migration chain produces something else, then production -- which
    only ever gets there by migrating -- is not the thing under test.

    Everything but functions. Those are checked against ``reef.rls`` directly
    by the test below instead, because this database is long-lived and
    accumulates functions from branches that have since been rewritten --
    which would fail here as a divergence while saying nothing about the
    migrations. Policies have no such problem: they are dropped with their
    tables at the start of every session, so what is here was put here by
    today's DDL.

    Split per part so a mismatch says *what* diverged in the failure line.
    """
    fresh = await _shape(drilled)
    built = await _shape(get_settings().database.test_url)
    assert fresh[part] == built[part]


def _declared(pattern: str) -> set[str]:
    """Return the names the current DDL creates, matching ``pattern``.

    Read out of :func:`reef.rls`' own statements rather than out of any
    database, so this is the source of truth the migrations are judged
    against -- not a second copy of them.

    :param pattern: a regex with one capture group naming the object
    :returns: the set of captured names
    """
    import re

    from reef.artifact_schema import artifact_statements
    from reef.comment_schema import comment_statements
    from reef.data_schema import data_statements
    from reef.dream_schema import dream_statements
    from reef.folder_schema import statements as folder_statements
    from reef.item_schema import item_statements
    from reef.jumpstart_schema import statements as jumpstart_statements
    from reef.rls import (
        alias_statements,
        appearance_statements,
        avatar_statements,
        call_log_statements,
        enable_statements,
        file_text_statements,
        job_statements,
        link_statements,
        open_door_statements,
        person_column_grant_statements,
        search_log_statements,
        session_epoch_statements,
        test_account_statements,
        usage_statements,
        write_token_statements,
    )
    from reef.share_schema import report_statements, share_statements
    from reef.storage_schema import storage_statements
    from reef.workload_schema import workload_statements

    everything = " ".join(
        enable_statements()
        + appearance_statements()
        + job_statements()
        + link_statements()
        + usage_statements()
        + session_epoch_statements()
        + alias_statements()
        + open_door_statements()
        + avatar_statements()
        + person_column_grant_statements()
        + call_log_statements()
        + search_log_statements()
        + file_text_statements()
        + test_account_statements()
        + write_token_statements()
        + dream_statements()
        + jumpstart_statements()
        + folder_statements()
        + artifact_statements()
        + share_statements()
        + report_statements()
        + comment_statements()
        + data_statements()
        + item_statements()
        + storage_statements()
        + workload_statements()
    )
    return set(re.findall(pattern, everything))


async def test_the_chain_creates_every_function_reef_rls_declares(drilled):
    """A helper the DDL declares but no migration applies does not exist.

    This is the failure that hides best. The suite builds its schema from
    ``reef.rls`` directly, so a function added there works in every test
    immediately; production only ever gets one by migrating. Add a function
    to a group no migration calls and the tests stay green while the feature
    is a 500 in production.
    """
    declared = _declared(r"CREATE OR REPLACE FUNCTION (?:public\.)?(reef_\w+)\(")
    connection = await asyncpg.connect(drilled)
    try:
        present = {
            row["proname"]
            for row in await connection.fetch(
                "SELECT p.proname FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public' AND p.proname LIKE 'reef%'"
            )
        }
    finally:
        await connection.close()
    assert declared - present == set(), (
        "declared in reef.rls but no migration creates them: "
        f"{sorted(declared - present)}"
    )


async def test_the_chain_leaves_every_helper_with_the_safe_search_path(drilled):
    """Earlier migrations create helpers with the old setting, in fixed text
    that is never edited. The last word must be the safe one: after the whole
    chain, every function in ``public`` that runs with its owner's rights
    looks in the system catalog first and in temporary tables last."""
    connection = await asyncpg.connect(drilled)
    try:
        rows = await connection.fetch(
            "SELECT p.oid::regprocedure::text AS name, p.proconfig AS config "
            "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND p.prosecdef"
        )
    finally:
        await connection.close()
    assert "reef_space_ids()" in {row["name"] for row in rows}
    wrong = {
        row["name"]: row["config"]
        for row in rows
        if row["config"] != [f"search_path={HELPER_SEARCH_PATH}"]
    }
    assert wrong == {}


async def test_the_chain_leaves_every_trigger_function_with_the_safe_search_path(
    drilled,
):
    """The same for every function in ``public`` that a trigger calls. None
    of them runs with its owner's rights, so the test above does not see
    them."""
    connection = await asyncpg.connect(drilled)
    try:
        rows = await connection.fetch(
            "SELECT DISTINCT p.oid::regprocedure::text AS name, p.proconfig AS config "
            "FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid "
            "WHERE NOT t.tgisinternal AND p.pronamespace = 'public'::regnamespace"
        )
    finally:
        await connection.close()
    assert "reef_link_version()" in {row["name"] for row in rows}
    wrong = {
        row["name"]: row["config"]
        for row in rows
        if row["config"] != [f"search_path={HELPER_SEARCH_PATH}"]
    }
    assert wrong == {}


async def test_the_chain_creates_every_policy_reef_rls_declares(drilled):
    """Same failure mode as the functions, on the boundary that matters more.

    A policy that exists in the fixture and not in production is not a
    missing feature -- it is a table with row security enabled and nothing
    constraining who reads it, or nothing at all constraining who writes it.
    """
    declared = _declared(r"CREATE POLICY (\w+) ON")
    connection = await asyncpg.connect(drilled)
    try:
        present = {
            row["policyname"]
            for row in await connection.fetch(
                "SELECT policyname FROM pg_policies WHERE schemaname = 'public'"
            )
        }
    finally:
        await connection.close()
    assert declared - present == set(), (
        f"declared in reef.rls but no migration creates them: "
        f"{sorted(declared - present)}"
    )


async def test_dream_revision_validation_releases_the_installation_lock(
    drilled, monkeypatch
):
    """The real migration commits NOT VALID before scanning with a weaker lock.

    :param drilled: the database built by the migration chain
    :param monkeypatch: route this migration's connections to the isolated drill
    """
    import importlib

    from reef.db import DB, run_ddl_atomically

    module = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_04t10_00_00_000000"
    )
    phases = []

    async def connect():
        """Keep the real transaction helper on the isolated migration database."""
        return await asyncpg.connect(drilled)

    async def execute(statements):
        """Observe the committed constraint between the two real transactions.

        :param statements: one phase of the frozen migration
        """
        validating = any("VALIDATE CONSTRAINT" in sql for sql in statements)
        observer = await connect()
        try:
            if validating:
                # A separate connection must already see the committed guard.
                assert (
                    await observer.fetchval(
                        "SELECT convalidated FROM pg_constraint WHERE conrelid = 'revisions'::regclass "
                        "AND conname = 'revisions_channel_known'"
                    )
                    is False
                )
        finally:
            await observer.close()
        check_locks = """DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_locks WHERE pid = pg_backend_pid()
            AND relation = 'revisions'::regclass AND mode = 'ShareUpdateExclusiveLock' AND granted)
            OR EXISTS (SELECT 1 FROM pg_locks WHERE pid = pg_backend_pid()
            AND relation = 'revisions'::regclass AND mode = 'AccessExclusiveLock' AND granted)
          THEN RAISE EXCEPTION 'validation_lock_too_strong'; END IF;
        END $$"""
        await run_ddl_atomically(
            [*statements, check_locks] if validating else statements
        )
        phases.append(validating)

    monkeypatch.setattr(type(DB), "get_new_connection", staticmethod(connect))
    monkeypatch.setattr(module, "run_ddl_atomically", execute)
    manager = await module.forwards()
    for callback in manager.raw:
        await callback()
    assert phases == [False, True]
    observer = await connect()
    try:
        assert (
            await observer.fetchval(
                "SELECT convalidated FROM pg_constraint WHERE conrelid = 'revisions'::regclass "
                "AND conname = 'revisions_channel_known'"
            )
            is True
        )
    finally:
        await observer.close()


async def test_gather_migration_up_down_and_old_content_queries(drilled):
    """The isolated table reverses cleanly while old content queries still run."""
    migration = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_22t12_00_00_000000"
    )
    connection = await asyncpg.connect(drilled)
    try:
        async with connection.transaction():
            before = await connection.fetch(
                "SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_name IN ('engrams', 'revisions') ORDER BY table_name, ordinal_position"
            )
            await connection.execute("DROP TABLE gather_provenance")
            assert (
                await connection.fetchval("SELECT to_regclass('gather_provenance')")
                is None
            )
            for statement in migration.STATEMENTS:
                await connection.execute(statement)
            assert await connection.fetchval(
                "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname = 'gather_provenance'"
            )
            after = await connection.fetch(
                "SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_name IN ('engrams', 'revisions') ORDER BY table_name, ordinal_position"
            )
            assert before == after
            assert not any("dream_provenance" in r["column_name"] for r in after)
            # Old workers can select the complete old tables on the new schema.
            await connection.fetch("SELECT * FROM engrams LIMIT 0")
            await connection.fetch("SELECT * FROM revisions LIMIT 0")
    finally:
        await connection.close()


async def test_comment_migration_backfills_existing_grants_and_restores_rights(drilled):
    """Existing shares start conservatively and the migrated app gets narrow rights."""
    from uuid import uuid4

    from reef.piccolo_migrations.reef_2026_12_24t23_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )

    owner, recipient, space, artifact = (uuid4() for _ in range(4))
    connection = await asyncpg.connect(_admin_dsn(DRILL_DATABASE))
    transaction = connection.transaction()
    await transaction.start()
    try:
        for statement in STORAGE_BACKWARDS + BACKWARDS:
            await connection.execute(statement)
        for person in (owner, recipient):
            await connection.execute(
                "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Reader')",
                person,
                f"{person}@example.test",
            )
        await connection.execute(
            "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,'review','shared',$2)",
            space,
            owner,
        )
        await connection.execute(
            "INSERT INTO memberships(person_id,space_id,role,alias) VALUES($1,$2,'member','review')",
            owner,
            space,
        )
        await connection.execute(
            "INSERT INTO artifacts(id,space_id,title,kind,description,version) VALUES($1,$2,'Review','markdown','Review',2)",
            artifact,
            space,
        )
        await connection.execute(
            "INSERT INTO artifact_versions(artifact_id,number,title,description,source,message) SELECT $1,n,'Review','Review','Source','Made' FROM generate_series(1,2) n",
            artifact,
        )
        await connection.execute(
            "SELECT set_config('app.person_id',$1,true)", str(owner)
        )
        for version in (None, 1):
            await connection.execute(
                "INSERT INTO artifact_shares(artifact_id,recipient_email,created_by,level,version) VALUES($1,$2,$3,'comment',$4)",
                artifact,
                f"{recipient}@example.test",
                owner,
                version,
            )
        await connection.execute("SELECT set_config('app.person_id','',true)")
        await connection.execute("SET LOCAL ROLE reef")
        for statement in STATEMENTS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        assert await connection.fetchval(
            "SELECT bool_and(relforcerowsecurity) FROM pg_class WHERE relname IN ('artifacts','artifact_shares','artifact_comments')"
        )
        grants = await connection.fetch(
            "SELECT id,version,comment_from_version FROM artifact_shares WHERE artifact_id=$1 ORDER BY version NULLS LAST",
            artifact,
        )
        assert [(r["version"], r["comment_from_version"]) for r in grants] == [
            (1, 1),
            (None, 2),
        ]
        await connection.execute("SET LOCAL ROLE reef_probe")
        await connection.execute(
            "SELECT set_config('app.person_id',$1,true)", str(recipient)
        )
        assert await connection.fetchval(
            "SELECT reef_comment_change(NULL,$1,'add',2,'Review',NULL,NULL,NULL)",
            grants[1]["id"],
        )
        assert await connection.fetchval("SELECT count(*) FROM artifact_comments") == 0
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with connection.transaction():
                await connection.execute(
                    "SELECT reef_comment_row(gen_random_uuid(),true)"
                )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with connection.transaction():
                await connection.execute("UPDATE artifact_comments SET text='Forged'")
    finally:
        await transaction.rollback()
        await connection.close()


async def test_artifact_folder_migration_keeps_artifacts_both_ways(drilled):
    """An existing artifact starts in Unsorted, and a rollback leaves it whole."""
    from uuid import uuid4

    from reef.piccolo_migrations.reef_2026_12_25t12_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )

    owner, space, other, artifact, folder = (uuid4() for _ in range(5))
    connection = await asyncpg.connect(
        _admin_dsn(DRILL_DATABASE), statement_cache_size=0
    )
    transaction = connection.transaction()
    await transaction.start()
    try:
        for statement in STORAGE_BACKWARDS + FOLDERS_BACKWARDS + BACKWARDS:
            await connection.execute(statement)
        await connection.execute(
            "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Owner')",
            owner,
            f"{owner}@example.test",
        )
        for space_id, slug in ((space, "filing"), (other, "elsewhere")):
            await connection.execute(
                "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,$2,'shared',$3)",
                space_id,
                slug,
                owner,
            )
        await connection.execute(
            "INSERT INTO artifacts(id,space_id,title,kind,description,version) VALUES($1,$2,'Kept','markdown','Kept',1)",
            artifact,
            space,
        )
        before = await connection.fetchrow("SELECT * FROM artifacts")
        for statement in STATEMENTS:
            await connection.execute(statement)
        after = dict(await connection.fetchrow("SELECT * FROM artifacts"))
        assert after.pop("folder_id") is None
        assert after == dict(before)

        file_it = "UPDATE artifacts SET folder_id=$1"
        await connection.execute(
            "INSERT INTO folders(id,space_id,name) VALUES($1,$2,'House')", folder, other
        )
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with connection.transaction():
                await connection.execute(file_it, folder)
        await connection.execute("UPDATE folders SET space_id=$1", space)
        await connection.execute(file_it, folder)
        await connection.execute("DELETE FROM folders")
        assert dict(await connection.fetchrow("SELECT * FROM artifacts")) == {
            **after,
            "folder_id": None,
        }
        for statement in BACKWARDS:
            await connection.execute(statement)
        assert await connection.fetchrow("SELECT * FROM artifacts") == before
    finally:
        await transaction.rollback()
        await connection.close()


async def test_usage_migration_keeps_engram_use_both_ways(drilled):
    """Old rows stay as they were; a rollback forgets only the new kinds."""
    from uuid import uuid4

    from reef.piccolo_migrations.reef_2026_12_25t14_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )

    owner, space, engram, file, artifact = (uuid4() for _ in range(5))
    connection = await asyncpg.connect(
        _admin_dsn(DRILL_DATABASE), statement_cache_size=0
    )
    transaction = connection.transaction()
    await transaction.start()
    try:
        for statement in BACKWARDS:
            await connection.execute(statement)
        for statement, *values in (
            (
                "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Owner')",
                owner,
                f"{owner}@example.test",
            ),
            (
                "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,'used','shared',$2)",
                space,
                owner,
            ),
            (
                "INSERT INTO engrams(id,space_id,path,title,body) VALUES($1,$2,'a.md','A','a')",
                engram,
                space,
            ),
            (
                "INSERT INTO attachments(id,space_id,object_key,mime,byte_size,description) VALUES($1,$2,'k','text/plain',1,'f')",
                file,
                space,
            ),
            (
                "INSERT INTO artifacts(id,space_id,title,kind,description,version) VALUES($1,$2,'Kept','markdown','Kept',1)",
                artifact,
                space,
            ),
            (
                "INSERT INTO engram_access(id,person_id,engram_id,via,weight) VALUES(gen_random_uuid(),$1,$2,'read',1)",
                owner,
                engram,
            ),
        ):
            await connection.execute(statement, *values)
        old = dict(await connection.fetchrow("SELECT * FROM engram_access"))
        # Twice: a deploy that is retried runs it again.
        for statement in STATEMENTS * 2:
            await connection.execute(statement)
        assert dict(await connection.fetchrow("SELECT * FROM engram_access")) == {
            **old,
            "attachment_id": None,
            "artifact_id": None,
        }
        add = (
            "INSERT INTO engram_access(id,person_id,engram_id,attachment_id,artifact_id,via,weight) "
            "VALUES(gen_random_uuid(),$1,$2,$3,$4,'read',1)"
        )
        await connection.execute(add, owner, None, file, None)
        await connection.execute(add, owner, None, None, artifact)
        for wrong in ((None, None, None), (engram, file, None)):
            with pytest.raises(asyncpg.CheckViolationError):
                async with connection.transaction():
                    await connection.execute(add, owner, *wrong)
        # As the role that migrates: a superuser would not notice row security.
        await connection.execute("SET LOCAL ROLE reef")
        for statement in BACKWARDS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        rows = await connection.fetch("SELECT * FROM engram_access")
        assert [dict(row) for row in rows] == [old]
        assert await connection.fetchval(
            "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'engram_access'"
        )
    finally:
        await transaction.rollback()
        await connection.close()


async def test_item_migration_copies_what_there_is_both_ways(drilled):
    """Everything stored before gets its row, also when the owner migrates."""
    from uuid import uuid4

    from reef.piccolo_migrations.reef_2026_12_26t10_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )
    from reef.piccolo_migrations.reef_2026_12_26t14_00_00_000000 import (
        BACKWARDS as TAGS_BACKWARDS,
    )

    owner, space, engram, file, artifact, later = (uuid4() for _ in range(6))
    add_engram = (
        "INSERT INTO engrams(id,space_id,path,title,body) VALUES($1,$2,$3,'A','a')"
    )
    connection = await asyncpg.connect(
        _admin_dsn(DRILL_DATABASE), statement_cache_size=0
    )
    transaction = connection.transaction()
    await transaction.start()
    try:
        # The owner of the tables migrates, and row security binds it. A
        # superuser would copy the rows also when the migration could not.
        await connection.execute("SET LOCAL ROLE reef")
        for statement in (
            STORAGE_BACKWARDS + FOLDERS_BACKWARDS + TAGS_BACKWARDS + BACKWARDS
        ):
            await connection.execute(statement)
        assert await connection.fetchval("SELECT to_regclass('items')") is None
        await connection.execute("RESET ROLE")
        await connection.execute(
            "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Owner')",
            owner,
            f"{owner}@example.test",
        )
        await connection.execute(
            "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,'kept','shared',$2)",
            space,
            owner,
        )
        await connection.execute(add_engram, engram, space, "a.md")
        await connection.execute(
            "INSERT INTO attachments(id,space_id,object_key,mime,byte_size,description) VALUES($1,$2,'k','text/plain',1,'f')",
            file,
            space,
        )
        await connection.execute(
            "INSERT INTO artifacts(id,space_id,title,kind,description,version) VALUES($1,$2,'Kept','markdown','Kept',1)",
            artifact,
            space,
        )
        await connection.execute("SET LOCAL ROLE reef")
        # Twice: a deploy that is retried runs it again.
        for statement in STATEMENTS * 2:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        await connection.execute(add_engram, later, space, "b.md")
        rows = await connection.fetch("SELECT id, space_id, kind FROM items")
        assert {tuple(row) for row in rows} == {
            (engram, space, "engram"),
            (later, space, "engram"),
            (file, space, "file"),
            (artifact, space, "artifact"),
        }
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM pg_class WHERE relforcerowsecurity AND "
                "relname IN ('items', 'engrams', 'attachments', 'artifacts')"
            )
            == 4
        )
    finally:
        await transaction.rollback()
        await connection.close()


@pytest.mark.parametrize(
    ("step", "first", "then"),
    [
        (
            "items",
            "UPDATE engrams SET title = title",
            "UPDATE spaces SET version = version",
        ),
        ("items", "SELECT id FROM engrams", "UPDATE engrams SET title = title"),
        ("tags", "UPDATE engrams SET title = title", "UPDATE items SET kind = kind"),
    ],
    ids=[
        "saves an engram, then its space",
        "reads engrams, then saves one",
        "saves an engram, then its item",
    ],
)
async def test_item_migration_lets_a_save_under_way_finish(drilled, step, first, then):
    """The migration waits for a save that started first. If it took a lock the
    save still needs, Postgres would cancel one of the two."""
    from reef.piccolo_migrations.reef_2026_12_26t10_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )
    from reef.piccolo_migrations.reef_2026_12_26t14_00_00_000000 import (
        BACKWARDS as TAGS_BACKWARDS,
    )
    from reef.piccolo_migrations.reef_2026_12_26t14_00_00_000000 import (
        STATEMENTS as TAGS_STATEMENTS,
    )

    async def migrate(connection: asyncpg.Connection, statements: list[str]) -> None:
        """Run a migration's statements in one transaction, as the owner.

        :param connection: the connection to run them on
        :param statements: the statements
        """
        async with connection.transaction():
            await connection.execute("SET LOCAL ROLE reef")
            for statement in statements:
                await connection.execute(statement)

    dsn = _admin_dsn(DRILL_DATABASE)
    saver, migrator, watcher = [
        await asyncpg.connect(dsn, statement_cache_size=0) for _ in range(3)
    ]
    running = None
    try:
        await migrate(migrator, STORAGE_BACKWARDS + FOLDERS_BACKWARDS + TAGS_BACKWARDS)
        if step == "items":
            await migrate(migrator, BACKWARDS)
        async with saver.transaction():
            await saver.execute(first)
            running = asyncio.create_task(
                migrate(migrator, STATEMENTS if step == "items" else TAGS_STATEMENTS)
            )
            async with asyncio.timeout(5):
                while not await watcher.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid = $1 AND NOT granted)",
                    migrator.get_server_pid(),
                ):
                    await asyncio.sleep(0.02)
            await saver.execute(then)
        await running
    finally:
        if running is not None:
            await asyncio.wait([running])
        await migrate(
            migrator,
            STATEMENTS + TAGS_STATEMENTS + FOLDERS_STATEMENTS + STORAGE_STATEMENTS,
        )
        for connection in (saver, migrator, watcher):
            await connection.close()


async def test_tag_migration_copies_the_tags_of_engrams_both_ways(drilled):
    """Every engram stored before gets its tags on its item, and is found by
    them, also when the owner of the tables migrates."""
    from uuid import uuid4

    from reef.piccolo_migrations.reef_2026_12_26t14_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )

    owner, space, tagged, plain, later = (uuid4() for _ in range(5))
    add_engram = (
        "INSERT INTO engrams(id,space_id,path,title,body,tags) "
        "VALUES($1,$2,$3,'A','a',$4)"
    )
    connection = await asyncpg.connect(
        _admin_dsn(DRILL_DATABASE), statement_cache_size=0
    )
    transaction = connection.transaction()
    await transaction.start()
    try:
        await connection.execute("SET LOCAL ROLE reef")
        for statement in STORAGE_BACKWARDS + FOLDERS_BACKWARDS + BACKWARDS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        await connection.execute(
            "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Owner')",
            owner,
            f"{owner}@example.test",
        )
        await connection.execute(
            "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,'kept','shared',$2)",
            space,
            owner,
        )
        await connection.execute(add_engram, tagged, space, "a.md", ["bills", "log"])
        await connection.execute(add_engram, plain, space, "b.md", [])
        await connection.execute("SET LOCAL ROLE reef")
        # Twice: a deploy that is retried runs it again.
        for statement in STATEMENTS * 2:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        await connection.execute(add_engram, later, space, "c.md", ["bills"])
        rows = await connection.fetch("SELECT id, tags FROM items")
        assert {row["id"]: row["tags"] for row in rows} == {
            tagged: ["bills", "log"],
            plain: [],
            later: ["bills"],
        }
        for word, found in (("bill", {tagged, later}), ("log", set())):
            rows = await connection.fetch(
                "SELECT id FROM items WHERE search_vector @@ to_tsquery('english', $1)",
                word,
            )
            assert {row["id"] for row in rows} == found
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM pg_class WHERE relforcerowsecurity AND "
                "relname IN ('items', 'engrams')"
            )
            == 2
        )
    finally:
        await transaction.rollback()
        await connection.close()


async def test_shared_folder_migration_preserves_filing_and_guards_rollback(drilled):
    """Owner migration copies existing filing, serves old writers and loses no new filing."""
    from uuid import uuid4

    owner, space, folder, engram, file, artifact = (uuid4() for _ in range(6))
    connection = await asyncpg.connect(
        _admin_dsn(DRILL_DATABASE), statement_cache_size=0
    )
    transaction = connection.transaction()
    await transaction.start()
    try:
        await connection.execute("SET LOCAL ROLE reef")
        for statement in STORAGE_BACKWARDS + FOLDERS_BACKWARDS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        await connection.execute(
            "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Owner')",
            owner,
            f"{owner}@example.test",
        )
        await connection.execute(
            "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,'filing','personal',$2)",
            space,
            owner,
        )
        await connection.execute(
            "INSERT INTO folders(id,space_id,name) VALUES($1,$2,'Papers')",
            folder,
            space,
        )
        await connection.execute(
            "INSERT INTO engrams(id,space_id,path,title,body) VALUES($1,$2,'note.md','Note','Text')",
            engram,
            space,
        )
        await connection.execute(
            "INSERT INTO attachments(id,space_id,object_key,mime,byte_size,description,folder_id) VALUES($1,$2,$3,'text/plain',1,'File',$4)",
            file,
            space,
            str(file),
            folder,
        )
        await connection.execute(
            "INSERT INTO artifacts(id,space_id,title,kind,description,version,folder_id) VALUES($1,$2,'Artifact','markdown','Kept',1,$3)",
            artifact,
            space,
            folder,
        )
        await connection.execute("SET LOCAL ROLE reef")
        for statement in FOLDERS_STATEMENTS * 2:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        assert {
            row["id"]: row["folder_id"]
            for row in await connection.fetch("SELECT id,folder_id FROM items")
        } == {engram: None, file: folder, artifact: folder}
        await connection.execute(
            "UPDATE attachments SET folder_id=NULL WHERE id=$1", file
        )
        assert (
            await connection.fetchval("SELECT folder_id FROM items WHERE id=$1", file)
            is None
        )
        await connection.execute(
            "UPDATE items SET folder_id=$1 WHERE id=$2", folder, engram
        )
        with pytest.raises(asyncpg.RaiseError, match="Unfile engrams"):
            async with connection.transaction():
                await connection.execute("SET LOCAL ROLE reef")
                for statement in FOLDERS_BACKWARDS:
                    await connection.execute(statement)
        assert (
            await connection.fetchval("SELECT folder_id FROM items WHERE id=$1", engram)
            == folder
        )
        await connection.execute("UPDATE items SET folder_id=NULL WHERE id=$1", engram)
        await connection.execute("SET LOCAL ROLE reef")
        for statement in FOLDERS_BACKWARDS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        assert (
            await connection.fetchval(
                "SELECT folder_id FROM artifacts WHERE id=$1", artifact
            )
            == folder
        )
        assert (
            await connection.fetchval(
                "SELECT folder_id FROM attachments WHERE id=$1", file
            )
            is None
        )
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM engrams WHERE id=$1", engram
            )
            == 1
        )
    finally:
        await transaction.rollback()
        await connection.close()


async def test_storage_migration_backfills_large_existing_accounts_and_rolls_back(
    drilled,
):
    """Existing content survives both directions, including more than 5 GB."""
    from uuid import uuid4

    from reef.piccolo_migrations.reef_2026_12_29t22_00_00_000000 import STATEMENTS

    connection = await asyncpg.connect(
        _admin_dsn(DRILL_DATABASE), statement_cache_size=0
    )
    transaction = connection.transaction()
    await transaction.start()
    owner, space, note = (uuid4() for _ in range(3))
    try:
        await connection.execute("SET LOCAL ROLE reef")
        for statement in STORAGE_BACKWARDS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        await connection.execute(
            "INSERT INTO persons(id,email,display_name) VALUES($1,$2,'Owner')",
            owner,
            f"{owner}@example.test",
        )
        await connection.execute(
            "INSERT INTO spaces(id,slug,kind,owner_person_id) VALUES($1,'large','personal',$2)",
            space,
            owner,
        )
        await connection.execute(
            "INSERT INTO memberships(person_id,space_id,role,alias) VALUES($1,$2,'member','personal')",
            owner,
            space,
        )
        await connection.execute(
            "INSERT INTO engrams(id,space_id,path,title,body) VALUES($1,$2,'note.md','Note','éé')",
            note,
            space,
        )
        for _ in range(3):
            await connection.execute(
                "INSERT INTO attachments(id,space_id,object_key,filename,mime,byte_size,description,status) VALUES($1,$2,$3,'old.bin','application/octet-stream',2000000000,'Old file','ready')",
                uuid4(),
                space,
                str(uuid4()),
            )
        # The migration itself runs with the real schema owner's rights.
        await connection.execute("SET LOCAL ROLE reef")
        for statement in STATEMENTS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        row = await connection.fetchrow(
            "SELECT used_bytes,limit_bytes FROM account_storage WHERE person_id=$1",
            owner,
        )
        assert tuple(row) == (6_000_000_004, 5_000_000_000)
        assert (
            await connection.fetchval("SELECT body FROM engrams WHERE id=$1", note)
            == "éé"
        )
        await connection.execute("UPDATE engrams SET body='é' WHERE id=$1", note)
        assert (
            await connection.fetchval(
                "SELECT used_bytes FROM account_storage WHERE person_id=$1", owner
            )
            == 6_000_000_002
        )
        # Counters are 64-bit, and a rollback removes only quota machinery.
        await connection.execute("SET LOCAL ROLE reef")
        for statement in STORAGE_BACKWARDS:
            await connection.execute(statement)
        await connection.execute("RESET ROLE")
        assert (
            await connection.fetchval(
                "SELECT count(*) FROM attachments WHERE space_id=$1", space
            )
            == 3
        )
        assert (
            await connection.fetchval("SELECT body FROM engrams WHERE id=$1", note)
            == "é"
        )
    finally:
        await transaction.rollback()
        await connection.close()


async def test_public_workload_rolls_back_replays_and_keeps_old_queries(drilled):
    """New tables/helpers reverse together; old app queries keep working."""
    from reef.piccolo_migrations.reef_2026_12_31t21_30_00_000000 import TABLES
    from reef.workload_schema import drop_workload_functions, workload_statements

    connection = await asyncpg.connect(drilled)
    try:
        async with connection.transaction():
            for statement in drop_workload_functions():
                await connection.execute(statement)
            await connection.execute("DROP TABLE workload_leases, workload_events")
            assert (
                await connection.fetchval("SELECT to_regclass('workload_events')")
                is None
            )
            await connection.fetch("SELECT * FROM persons LIMIT 0")
            for statement in TABLES + workload_statements():
                await connection.execute(statement)
            for statement in workload_statements():
                await connection.execute(statement)
            for name in ("workload_events", "workload_leases"):
                assert await connection.fetchval(
                    "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname=$1",
                    name,
                )
                assert not await connection.fetchval(
                    "SELECT has_table_privilege('reef_probe',$1,'SELECT')", name
                )
            assert await connection.fetchval(
                "SELECT has_function_privilege('reef_probe','reef_workload_acquire(jsonb,text)','EXECUTE')"
            )
            assert await connection.fetchval(
                "SELECT proowner=(SELECT oid FROM pg_roles WHERE rolname='reef_authz') FROM pg_proc WHERE oid='reef_workload_acquire(jsonb,text)'::regprocedure"
            )
            await connection.fetch("SELECT * FROM persons LIMIT 0")
    finally:
        await connection.close()
