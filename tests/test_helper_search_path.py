"""A caller's own objects must not change what an access helper reads.

The helpers that decide who may read what run with their owner's rights.
Postgres looks names up along a search path, and searches temporary tables
first unless the path says otherwise. These tests make a caller's object
stand in the way and check that the helpers still read the real one.
"""

import re

import asyncpg
from conftest import PROBE_ROLE, caller_for, save_as
from test_migration_chain import _declared

from reef.config import get_settings
from reef.models import TABLES, Space
from reef.rls import HELPER_SEARCH_PATH


async def test_a_temporary_table_cannot_grant_access(household, seed) -> None:
    """A session has a temporary ``memberships`` table that says the partner
    is a member of Wouter's personal space. The partner still cannot read
    Wouter's private engram.

    The app role can no longer make that table itself, so a superuser makes
    it and the session then continues as the app role's stand-in. The helpers
    must hold for any session that has one, however it came to have it."""
    private = await save_as(
        caller_for(household["wouter"]), "personal", "private.md", "private"
    )
    shared = await save_as(
        caller_for(household["wouter"]), "household", "shared.md", "shared"
    )
    transaction = seed.transaction()
    await transaction.start()
    try:
        await seed.execute(
            "CREATE TEMP TABLE memberships (LIKE public.memberships) ON COMMIT DROP"
        )
        await seed.execute(
            "INSERT INTO pg_temp.memberships (id, person_id, space_id, role, alias) "
            "VALUES (1, $1, $2, 'member', 'forged')",
            household["partner"].id,
            household["w_personal"].id,
        )
        await seed.execute("GRANT SELECT ON pg_temp.memberships TO PUBLIC")
        await seed.execute(f"SET LOCAL ROLE {PROBE_ROLE}")
        allowed = await seed.fetchval(
            "SELECT has_database_privilege(current_user, current_database(), 'TEMP')"
        )
        assert not allowed, "the stand-in for the app role makes no temporary tables"
        await seed.execute(
            "SELECT set_config('app.person_id', $1, true)",
            str(household["partner"].id),
        )
        # The session itself finds its own table first, and row security is
        # at work: the partner reads the shared engram, not the private one.
        assert await seed.fetchval("SELECT count(*) FROM memberships") == 1
        seen = await seed.fetch(
            "SELECT id FROM engrams WHERE id = ANY($1::uuid[])",
            [private.id, shared.id],
        )
        assert [row["id"] for row in seen] == [shared.id]
    finally:
        await transaction.rollback()


async def test_a_function_in_public_cannot_stand_in_for_a_built_in(household) -> None:
    """A function ``public.current_setting`` that always names Wouter is made
    in a transaction that is rolled back. In that session, bound to the
    partner, the helper that lists a person's spaces must still ask the real
    ``current_setting``, and so not list Wouter's personal space.

    The session is new on purpose: Postgres keeps a function's parsed body
    within a session until something makes it stale, and a new function
    elsewhere does not. A helper that ran before would not look names up
    again.
    """
    # The suite's role owns the schema, so it may create in ``public``; the
    # app role may not.
    owner = await asyncpg.connect(get_settings().database.test_url)
    try:
        transaction = owner.transaction()
        await transaction.start()
        await owner.execute(
            "CREATE FUNCTION public.current_setting(text, boolean) RETURNS text "
            f"LANGUAGE sql AS $$ SELECT '{household['wouter'].id}'::text $$"
        )
        await owner.execute(
            "SELECT pg_catalog.set_config('app.person_id', $1, true)",
            str(household["partner"].id),
        )
        seen = await owner.fetch("SELECT reef_space_ids() AS id")
        assert household["w_personal"].id not in {row["id"] for row in seen}
        assert {row["id"] for row in seen} == {
            household["p_personal"].id,
            household["shared"].id,
        }
        await transaction.rollback()
    finally:
        await owner.close()


async def test_every_helper_has_the_safe_search_path() -> None:
    """Every function in ``public`` that runs with its owner's rights names
    the system catalog first and temporary tables last. A helper added later
    without that setting fails here."""
    rows = await Space.raw(
        "SELECT p.oid::regprocedure::text AS name, p.proconfig AS config "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.prosecdef ORDER BY 1"
    )
    assert "reef_space_ids()" in {row["name"] for row in rows}
    wrong = {
        row["name"]: row["config"]
        for row in rows
        if row["config"] != [f"search_path={HELPER_SEARCH_PATH}"]
    }
    assert wrong == {}, (
        "these run with their owner's rights without the safe search path. One "
        "that reef.rls does not declare is a leftover in the shared test "
        "database from another branch: drop it."
    )


async def test_every_trigger_function_has_the_safe_search_path() -> None:
    """Every function in ``public`` that a trigger calls has the same search
    path as the helpers. It runs with that path also when the write comes
    from inside a helper. A trigger function added later without that
    setting fails here."""
    rows = await Space.raw(
        "SELECT DISTINCT p.oid::regprocedure::text AS name, p.proconfig AS config "
        "FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid "
        "WHERE NOT t.tgisinternal AND p.pronamespace = 'public'::regnamespace "
        "ORDER BY 1"
    )
    assert {row["name"] for row in rows} >= {
        "reef_dream_revision()",
        "reef_link_version()",
        "reef_reset_outside_consent()",
    }
    wrong = {
        row["name"]: row["config"]
        for row in rows
        if row["config"] != [f"search_path={HELPER_SEARCH_PATH}"]
    }
    assert wrong == {}


def test_no_helper_names_a_table_without_its_schema() -> None:
    """``public`` is not in a helper's search path, so a bare table name is
    not found, or is found among the caller's temporary tables. Every table
    name in a helper's source must therefore read ``public.<name>``, and so
    must a call from one helper to another. The same holds for the three
    functions that triggers call, and this reads those too.

    This reads the source text, and it is no more than that:

    - It knows the tables in ``reef.models`` only. It does not know types,
      sequences or functions other than Reef's own helpers.
    - It skips comments and quoted text, so it does not read SQL that a
      helper would build in a string and execute.
    - A column or variable with a table's name would fail it wrongly.

    Postgres itself checks an SQL-language helper when it is created. For a
    plpgsql helper, this test and the tests that call the helper are the
    check.
    """
    helpers = _declared(
        r"(?s)(CREATE OR REPLACE FUNCTION public\.reef_\w+\(.*?\$reef\$.*?\$reef\$)"
    )
    assert (
        len(helpers) == 87
    )  # Includes the fail-closed legacy admission overload seven storage quota helpers and four public-work helpers.
    assert sum(" RETURNS trigger" in statement for statement in helpers) == 22
    tables = "|".join(sorted(table._meta.tablename for table in TABLES))
    bare = re.compile(rf"(?<![\w.])(?:{tables}|reef_\w+\s*\()(?!\w)")
    found = {}
    for statement in helpers:
        signature, _, rest = statement.partition(" RETURNS ")
        code = re.sub(r"--[^\n]*|'[^']*'", "", rest)
        if names := sorted(set(bare.findall(code))):
            found[signature] = names
    assert found == {}
