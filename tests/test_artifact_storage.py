"""Artifacts in storage: who may touch them, versions, deletion and export.

An artifact is something an assistant made, such as a page or a chart. It is
kept beside engrams and never becomes one: see
``docs/specs/2026-12-23-artifacts-design.md``.
"""

import asyncio
import contextvars
import json
import logging
from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

import asyncpg
import pytest
from conftest import MemoryStore, caller_for, save_as
from test_migration_chain import build_by_migrating, drop_database

from reef import audit
from reef.access import AccessDenied, ReadOnlyMembership
from reef.account import delete_account_rows
from reef.artifacts import (
    ArtifactRefused,
    Source,
    artifacts_from,
    delete_artifact,
    get_artifact,
    get_version,
    get_version_as_of,
    save_artifact,
    sources_of,
)
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import PrivateContentLeak, delete_engram
from reef.export import build_full_dump, build_json_export
from reef.models import Artifact, ArtifactVersion, LinkKind
from reef.relations import Relations
from reef.spaces import delete_space
from reef.testaccount import reset

ARTIFACT_TABLES = ("artifacts", "artifact_versions", "artifact_sources")


async def seed_artifact(seed: asyncpg.Connection, space, author=None) -> dict:
    """Store an artifact with one version, one engram and one source.

    Written past the policies, so a test about access does not depend on the
    code that saves artifacts.

    :param seed: a connection that bypasses the policies
    :param space: the space that holds it
    :param author: who made the version
    :returns: the ids, keyed ``artifact``, ``version``, ``engram`` and ``source``
    """
    ids = {name: uuid4() for name in ("artifact", "version", "engram", "source")}
    await seed.execute(
        "INSERT INTO artifacts (id, space_id, title, kind, description, version) "
        "VALUES ($1, $2, 'Budget chart', 'html', 'Spending per month', 1)",
        ids["artifact"],
        space.id,
    )
    await seed.execute(
        "INSERT INTO artifact_versions "
        "(id, artifact_id, number, title, description, source, message, author_id, channel) "
        "VALUES ($1, $2, 1, 'Budget chart', 'Spending per month', '<p>1</p>', "
        "'Kept', $3, 'assistant')",
        ids["version"],
        ids["artifact"],
        author.id if author else None,
    )
    ids["engram"] = await seed_engram(seed, space, "budget.md")
    await seed.execute(
        "INSERT INTO artifact_sources (id, artifact_version_id, engram_id, engram_version) "
        "VALUES ($1, $2, $3, 1)",
        ids["source"],
        ids["version"],
        ids["engram"],
    )
    return ids


async def seed_engram(seed: asyncpg.Connection, space, path: str) -> UUID:
    """Store an engram past the policies.

    :param seed: a connection that bypasses the policies
    :param space: the space that holds it
    :param path: its path
    :returns: its id
    """
    engram_id = uuid4()
    await seed.execute(
        "INSERT INTO engrams (id, space_id, path, title, tags, body, version) "
        "VALUES ($1, $2, $3, 'Budget', '{}', 'Rent is 900.', 1)",
        engram_id,
        space.id,
        path,
    )
    return engram_id


async def arm_raw(connection: asyncpg.Connection, person) -> None:
    """Name the person a raw connection acts for, until its transaction ends.

    :param connection: an open connection, inside a transaction
    :param person: the person
    """
    await connection.execute(
        "SELECT set_config('app.person_id', $1, true)", str(person.id)
    )


async def visible(connection: asyncpg.Connection, ids: dict) -> list[int]:
    """Count the rows a connection sees of one artifact, asking by id.

    :param connection: the connection
    :param ids: what :func:`seed_artifact` returned
    :returns: the counts for the artifact, its version and its source
    """
    return [
        await connection.fetchval(f"SELECT count(*) FROM {table} WHERE id = $1", key)
        for table, key in zip(
            ARTIFACT_TABLES, (ids["artifact"], ids["version"], ids["source"])
        )
    ]


async def totals(connection: asyncpg.Connection) -> list[int]:
    """Count every row a connection sees in the three tables.

    :param connection: the connection
    :returns: one count per table
    """
    return [
        await connection.fetchval(f"SELECT count(*) FROM {table}")
        for table in ARTIFACT_TABLES
    ]


async def test_a_member_reads_and_an_outsider_does_not(probe, seed, world, graph):
    """Membership of the space decides, also when the id is known."""
    _, bob, team = world
    outsider = await graph.person("eve@x.com", "Eve")
    await graph.personal_space(outsider)
    ids = await seed_artifact(seed, team)
    async with probe.transaction():
        await arm_raw(probe, bob)
        assert await visible(probe, ids) == [1, 1, 1]
    async with probe.transaction():
        await arm_raw(probe, outsider)
        assert await visible(probe, ids) == [0, 0, 0]
        assert await totals(probe) == [0, 0, 0]


async def test_an_unarmed_connection_sees_nothing(probe, seed, world):
    """A connection that forgot to say who it is for gets no rows."""
    _, _, team = world
    ids = await seed_artifact(seed, team)
    assert await visible(probe, ids) == [0, 0, 0]


async def test_a_viewer_reads_and_cannot_write(probe, seed, world, graph):
    """A viewer sees all three tables and can change none of them."""
    _, bob, team = world
    ids = await seed_artifact(seed, team)
    other = await seed_engram(seed, team, "other.md")
    await graph.set_role(bob, team, "viewer")
    inserts = (
        (
            (
                "INSERT INTO artifacts (id, space_id, title, kind, description, version) "
                "VALUES ($1, $2, 't', 'html', 'd', 1)"
            ),
            (uuid4(), team.id),
        ),
        (
            (
                "INSERT INTO artifact_versions "
                "(id, artifact_id, number, title, description, source, message) "
                "VALUES ($1, $2, 2, 't', 'd', 's', 'm')"
            ),
            (uuid4(), ids["artifact"]),
        ),
        (
            (
                "INSERT INTO artifact_sources "
                "(id, artifact_version_id, engram_id, engram_version) "
                "VALUES ($1, $2, $3, 1)"
            ),
            (uuid4(), ids["version"], other),
        ),
    )
    for statement, values in inserts:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await arm_raw(probe, bob)
                await probe.execute(statement, *values)
    async with probe.transaction():
        await arm_raw(probe, bob)
        assert await visible(probe, ids) == [1, 1, 1]
        assert await probe.execute("UPDATE artifacts SET title = 'x'") == "UPDATE 0"
        assert await probe.execute("DELETE FROM artifacts") == "DELETE 0"
    assert await totals(seed) == [1, 1, 1]


async def test_a_member_writes_all_three(probe, seed, world):
    """The refusals above are about the role, not about the statements."""
    _, bob, team = world
    ids = await seed_artifact(seed, team)
    other = await seed_engram(seed, team, "other.md")
    async with probe.transaction():
        await arm_raw(probe, bob)
        await probe.execute("UPDATE artifacts SET version = 2")
        version = uuid4()
        await probe.execute(
            "INSERT INTO artifact_versions "
            "(id, artifact_id, number, title, description, source, message) "
            "VALUES ($1, $2, 2, 't', 'd', 's', 'm')",
            version,
            ids["artifact"],
        )
        await probe.execute(
            "INSERT INTO artifact_sources "
            "(id, artifact_version_id, engram_id, engram_version) VALUES ($1, $2, $3, 1)",
            uuid4(),
            version,
            other,
        )
        assert await totals(probe) == [1, 2, 2]


async def test_a_source_from_another_space_is_refused(probe, seed, world):
    """Even when the person may write in both spaces."""
    alice, _, team = world
    ids = await seed_artifact(seed, team)
    personal = await seed.fetchrow(
        "SELECT id FROM spaces WHERE owner_person_id = $1 AND kind = 'personal'",
        alice.id,
    )
    elsewhere = await seed_engram(seed, _Space(personal["id"]), "secret.md")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with probe.transaction():
            await arm_raw(probe, alice)
            await probe.execute(
                "INSERT INTO artifact_sources "
                "(id, artifact_version_id, engram_id, engram_version) "
                "VALUES ($1, $2, $3, 1)",
                uuid4(),
                ids["version"],
                elsewhere,
            )


class _Space:
    """A space known only by its id."""

    def __init__(self, space_id: UUID) -> None:
        """Hold the id.

        :param space_id: the space's id
        """
        self.id = space_id


@pytest.mark.parametrize("table", ["artifact_versions", "artifact_sources"])
async def test_a_stored_version_cannot_be_changed(probe, seed, world, table):
    """The app role may not update history, nor delete it and write it anew."""
    alice, _, team = world
    await seed_artifact(seed, team)
    column = "source" if table == "artifact_versions" else "engram_version"
    for statement in (
        f"UPDATE {table} SET {column} = {column}",
        f"DELETE FROM {table}",
    ):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await arm_raw(probe, alice)
                await probe.execute(statement)


async def test_deleting_the_artifact_takes_its_history(probe, seed, world):
    """The one way out for a version, and it needs no right on the version."""
    alice, _, team = world
    await seed_artifact(seed, team)
    async with probe.transaction():
        await arm_raw(probe, alice)
        assert await probe.execute("DELETE FROM artifacts") == "DELETE 1"
    assert await totals(seed) == [0, 0, 0]


@pytest.mark.parametrize("field", ["title", "description"])
async def test_a_tag_hides_no_words_from_search(seed, world, field):
    """Postgres stops reading at an unclosed script tag unless it is opened up."""
    _, _, team = world
    await seed_artifact(seed, team)
    await seed.execute(f"UPDATE artifacts SET {field} = 'How a <script> loads lions'")
    assert await seed.fetchval(
        "SELECT search_vector @@ to_tsquery('english', 'lions') FROM artifacts"
    )


async def test_deleting_the_engram_keeps_the_artifact(probe, seed, world):
    """The source row stays and forgets which engram it was."""
    alice, _, team = world
    ids = await seed_artifact(seed, team)
    async with probe.transaction():
        await arm_raw(probe, alice)
        await probe.execute("DELETE FROM engrams WHERE id = $1", ids["engram"])
    row = await seed.fetchrow(
        "SELECT engram_id, engram_version FROM artifact_sources WHERE id = $1",
        ids["source"],
    )
    assert tuple(row) == (None, 1)
    assert await totals(seed) == [1, 1, 1]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE artifacts SET kind = 'react'",
        "UPDATE artifacts SET version = 0",
        "UPDATE artifact_versions SET number = 0",
        (
            "INSERT INTO artifact_versions "
            "(id, artifact_id, number, title, description, source, message) "
            "SELECT gen_random_uuid(), artifact_id, number, 't', 'd', 's', 'm' "
            "FROM artifact_versions"
        ),
        (
            "INSERT INTO artifact_sources "
            "(id, artifact_version_id, engram_id, engram_version) "
            "SELECT gen_random_uuid(), artifact_version_id, engram_id, 2 "
            "FROM artifact_sources"
        ),
    ],
)
async def test_the_database_holds_the_shape(seed, world, statement):
    """Unknown kinds, version zero and doubles are refused below the code."""
    _, _, team = world
    await seed_artifact(seed, team)
    with pytest.raises(asyncpg.IntegrityConstraintViolationError):
        await seed.execute(statement)


async def _details(dsn: str) -> dict[str, set]:
    """Describe what the chain test does not compare for the three tables.

    :param dsn: which database to describe
    :returns: constraints, indexes, generated columns and rights, as sets
    """
    connection = await asyncpg.connect(dsn)
    tables = list(ARTIFACT_TABLES)
    try:
        return {
            "constraints": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
                    "FROM pg_constraint WHERE conrelid::regclass::text = ANY($1) "
                    # Postgres 18 lists NOT NULL here too; the chain test compares those.
                    "AND contype <> 'n'",
                    tables,
                )
            },
            "indexes": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename = ANY($1)",
                    tables,
                )
            },
            "generated": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT table_name, column_name, generation_expression "
                    "FROM information_schema.columns "
                    "WHERE table_name = ANY($1) AND is_generated = 'ALWAYS'",
                    tables,
                )
            },
            "security": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT relname, relrowsecurity, relforcerowsecurity "
                    "FROM pg_class WHERE relname = ANY($1)",
                    tables,
                )
            },
            "rights": {
                tuple(row)
                for row in await connection.fetch(
                    "SELECT table_name, privilege_type "
                    "FROM information_schema.role_table_grants "
                    "WHERE table_name = ANY($1) AND grantee = 'reef_probe'",
                    tables,
                )
            },
        }
    finally:
        await connection.close()


async def test_migration_and_statements_agree():
    """Production gets these tables by migrating, the suite by its fixture."""
    database = "reef_artifacts_drill"
    try:
        migrated = await _details(await build_by_migrating(database))
        built = await _details(get_settings().database.test_url)
    finally:
        await drop_database(database)
    assert migrated == built
    assert {table for table, *_ in built["security"]} == set(ARTIFACT_TABLES)
    assert built["generated"]


EXACT = "<p>caf\u00e9 \U0001f41f </p>  \r\n<script>a = [[1,2],[3,4]]</script>\r\n\t \n"


async def keep(person, space: str = "team", **changes) -> Artifact:
    """Save an artifact in a transaction of its own, as a tool call would.

    :param person: who saves it
    :param space: the person's name for the space
    :param changes: arguments that differ from a plain new HTML page
    :returns: the saved artifact
    """
    arguments = {
        "title": "Budget chart",
        "kind": "html",
        "source": "<p>1</p>",
        "description": "Spending per month",
        "message": "Kept",
        "channel": "assistant",
    } | changes
    async with transaction_scope():
        return await save_artifact(caller_for(person).principal, space, **arguments)


async def replace(person, artifact: Artifact, version: int, **changes) -> Artifact:
    """Save a further version of an artifact.

    :param person: who saves it
    :param artifact: the artifact
    :param version: the version the person read
    :param changes: arguments that differ, as in :func:`keep`
    :returns: the saved artifact
    """
    return await keep(
        person, artifact=str(artifact.id), expected_version=version, **changes
    )


async def version_of(person, artifact: Artifact, number: int) -> ArtifactVersion:
    """Read one stored version.

    :param person: the reader
    :param artifact: the artifact
    :param number: which version
    :returns: the version
    """
    async with transaction_scope():
        await get_artifact(caller_for(person).principal, "team", str(artifact.id))
        return await get_version(artifact.id, number)


async def sources(person, artifact: Artifact, number: int, space="team") -> list[dict]:
    """Read what one version is based on.

    :param person: the reader
    :param artifact: the artifact
    :param number: which version
    :param space: the reader's name for the space
    :returns: the sources
    """
    principal = caller_for(person).principal
    async with transaction_scope():
        await get_artifact(principal, space, str(artifact.id))
        version = await get_version(artifact.id, number)
        return (await sources_of(principal, [version.id])).get(version.id, [])


async def test_keeps_the_exact_source(world):
    """Nothing is trimmed, repaired or escaped."""
    alice, bob, _ = world
    artifact = await keep(alice, source=EXACT)
    assert (await version_of(bob, artifact, 1)).source == EXACT


async def test_a_new_artifact_starts_at_one(world, seed):
    """It carries its own facts, and the space notices the change."""
    alice, _, team = world
    artifact = await keep(alice, message="From the chat")
    assert (artifact.version, artifact.title, artifact.kind) == (
        1,
        "Budget chart",
        "html",
    )
    version = await version_of(alice, artifact, 1)
    assert (version.author_id, version.channel, version.message) == (
        alice.id,
        "assistant",
        "From the chat",
    )
    assert await seed.fetchval("SELECT version FROM spaces WHERE id=$1", team.id) == 1


async def test_an_update_adds_a_version_and_keeps_the_old(world):
    """The latest is on the artifact, and version 1 is as it was."""
    alice, bob, _ = world
    artifact = await keep(alice)
    changed = await replace(
        bob, artifact, 1, title="Weekly", source="<p>2</p>", description="Per week"
    )
    assert changed.id == artifact.id
    assert (changed.version, changed.title, changed.description) == (
        2,
        "Weekly",
        "Per week",
    )
    old, new = [await version_of(alice, artifact, n) for n in (1, 2)]
    assert (old.source, old.title, old.description, old.author_id) == (
        "<p>1</p>",
        "Budget chart",
        "Spending per month",
        alice.id,
    )
    assert (new.source, new.title, new.author_id) == ("<p>2</p>", "Weekly", bob.id)


async def test_the_source_at_a_moment(world, seed):
    """The newest version made by then, or none before the first."""
    alice, _, _ = world
    artifact = await keep(alice)
    await replace(alice, artifact, 1, source="<p>2</p>")
    first = (await version_of(alice, artifact, 1)).created_at
    await seed.execute(
        "UPDATE artifact_versions SET created_at = $1 WHERE number = 2",
        first + timedelta(hours=2),
    )
    async with transaction_scope():
        await get_artifact(caller_for(alice).principal, "team", str(artifact.id))
        found = [
            await get_version_as_of(artifact.id, first + timedelta(hours=hours))
            for hours in (-1, 1, 3)
        ]
        # A moment with a time zone is the same moment.
        aware = await get_version_as_of(
            artifact.id, (first + timedelta(hours=1)).astimezone()
        )
    assert [v and v.number for v in found] == [None, 1, 2]
    assert aware.number == 1


async def test_an_update_needs_the_version_it_read(world):
    """Otherwise it could overwrite an edit nobody has seen."""
    alice, _, _ = world
    artifact = await keep(alice)
    with pytest.raises(ArtifactRefused) as error:
        await keep(alice, artifact=str(artifact.id))
    assert error.value.code == "artifact_version_required"
    with pytest.raises(ArtifactRefused) as error:
        await keep(alice, expected_version=1)
    assert error.value.code == "artifact_version_required"


@pytest.mark.parametrize("version", [0, 1, 3])
async def test_a_stale_version_is_refused(world, seed, version):
    """Only the current version may be replaced."""
    alice, _, _ = world
    artifact = await keep(alice)
    await replace(alice, artifact, 1)
    with pytest.raises(ArtifactRefused) as error:
        await replace(alice, artifact, version)
    assert error.value.code == "version_conflict"
    assert await seed.fetchval("SELECT count(*) FROM artifact_versions") == 2


async def wait_for_a_lock(seed: asyncpg.Connection) -> None:
    """Return once some statement waits for another transaction.

    :param seed: a connection that sees every session
    """
    for _ in range(100):
        if await seed.fetchval(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE wait_event_type = 'Lock' AND datname = current_database()"
        ):
            return
        await asyncio.sleep(0.05)
    pytest.fail("nothing waited")


async def test_two_updates_at_once_store_one(world, seed):
    """The second waits for the first, then sees that it is too late."""
    alice, bob, _ = world
    artifact = await keep(alice)
    async with transaction_scope():
        await save_artifact(
            caller_for(alice).principal,
            "team",
            title="A",
            kind="html",
            source="a",
            description="a",
            message="a",
            channel="assistant",
            artifact=str(artifact.id),
            expected_version=1,
        )
        # An empty context, or the task would join this transaction.
        second = asyncio.create_task(
            replace(bob, artifact, 1, source="b"), context=contextvars.Context()
        )
        await wait_for_a_lock(seed)
    with pytest.raises(ArtifactRefused) as error:
        await second
    assert error.value.code == "version_conflict"
    rows = await seed.fetch("SELECT number, source FROM artifact_versions ORDER BY 1")
    assert [tuple(row) for row in rows] == [(1, "<p>1</p>"), (2, "a")]


async def test_the_kind_is_fixed(world):
    """A page does not turn into a diagram."""
    alice, _, _ = world
    artifact = await keep(alice)
    with pytest.raises(ArtifactRefused) as error:
        await replace(alice, artifact, 1, kind="svg")
    assert error.value.code == "artifact_kind_fixed"


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"title": "x" * 201}, "artifact_title"),
        ({"title": " "}, "artifact_title"),
        ({"title": "a\0b"}, "artifact_title"),
        ({"description": "x" * 2_001}, "artifact_description"),
        ({"description": ""}, "artifact_description"),
        ({"description": "\ud800"}, "artifact_description"),
        ({"source": "x" * 100_001}, "artifact_too_large"),
        ({"source": ""}, "artifact_source"),
        ({"source": "a\0b"}, "artifact_source"),
        ({"source": "\ud800"}, "artifact_source"),
        ({"kind": "react"}, "artifact_kind"),
    ],
)
async def test_limits(world, seed, changes, code):
    """Each is refused by name, and nothing is stored."""
    alice, _, _ = world
    with pytest.raises(ArtifactRefused) as error:
        await keep(alice, **changes)
    assert error.value.code == code
    assert await totals(seed) == [0, 0, 0]


async def test_the_largest_allowed_is_kept(world):
    """The limits themselves are inside."""
    alice, _, _ = world
    artifact = await keep(
        alice, title="t" * 200, description="d" * 2_000, source="s" * 100_000
    )
    assert artifact.version == 1


async def test_a_message_never_breaks_a_save(world):
    """It is a note about the change, so odd characters are dropped."""
    alice, _, _ = world
    artifact = await keep(alice, message="a\0b\ud800c")
    assert (await version_of(alice, artifact, 1)).message == "abc"


@pytest.mark.parametrize("bad", ["budget", "../x", "", "a\0b", str(uuid4())])
async def test_a_bad_id_is_not_found(world, bad):
    """A title or a path in place of the id is a miss, not an error."""
    alice, _, _ = world
    async with transaction_scope():
        assert await get_artifact(caller_for(alice).principal, "team", bad) is None
    with pytest.raises(ArtifactRefused) as error:
        await keep(alice, artifact=bad, expected_version=1)
    assert error.value.code == "not_found"
    with pytest.raises(ArtifactRefused) as error:
        async with transaction_scope():
            await delete_artifact(caller_for(alice).principal, "team", bad)
    assert error.value.code == "not_found"


async def test_an_artifact_is_only_found_in_its_own_space(world):
    """The right id under another space's name is a miss."""
    alice, _, _ = world
    artifact = await keep(alice)
    async with transaction_scope():
        principal = caller_for(alice).principal
        assert await get_artifact(principal, "personal", str(artifact.id)) is None
        with pytest.raises(AccessDenied):
            await get_artifact(principal, "nowhere", str(artifact.id))


PRIVATE = (
    "The garage door code is on the back of the blue folder in the hall "
    "cupboard, next to the spare keys for the house in Ostend."
)


@pytest.mark.parametrize("field", ["title", "description", "source"])
async def test_private_text_is_refused_in_a_shared_space(world, seed, field):
    """Text from a personal engram reaches a shared space only by sharing."""
    alice, _, _ = world
    await save_as(caller_for(alice), "personal", "house.md", f"# House\n\n{PRIVATE}")
    with pytest.raises(PrivateContentLeak) as error:
        await keep(alice, **{field: PRIVATE})
    assert "Budget chart" not in str(error.value)
    assert await totals(seed) == [0, 0, 0]
    assert (await keep(alice, "personal", **{field: PRIVATE})).version == 1


BUDGET = "- Rent 900\n- Insurance 120\n- Food & drinks 450\n- Train 75\n- Caf\u00e9 40\n- Gym 35"


@pytest.mark.parametrize(
    "source",
    [
        (
            "<ul><li>Rent 900</li><li>Insurance 120</li><li>Food &amp; drinks 450</li>"
            "<li>Train 75</li><li>Caf&eacute; 40</li><li>Gym 35</li></ul>"
        ),
        (
            '<table><tr><td class="name">Rent</td><td>900</td></tr><tr><td>Insurance'
            "</td><td>120</td></tr><tr><td>Food &amp; drinks</td><td>450</td></tr>"
            "<tr><td>Train</td><td>75</td></tr><tr><td>Caf\u00e9</td><td>40</td></tr>"
            "<tr><td>Gym</td><td>35</td></tr></table>"
        ),
    ],
)
async def test_markup_does_not_hide_private_text(world, source):
    """A page made from a personal list says the same words between its tags."""
    alice, _, _ = world
    await save_as(caller_for(alice), "personal", "budget.md", f"# Mine\n\n{BUDGET}")
    with pytest.raises(PrivateContentLeak):
        await keep(alice, source=source)


async def test_marked_up_text_already_there_is_not_a_leak(world):
    """An edit of a page is judged by what it adds."""
    alice, _, _ = world
    items = "".join(f"<li>{line[2:]}</li>" for line in BUDGET.splitlines())
    artifact = await keep(alice, source=items)
    await save_as(caller_for(alice), "personal", "budget.md", f"# Mine\n\n{BUDGET}")
    assert (await replace(alice, artifact, 1, source=f"<b>!</b>{items}")).version == 2


async def test_text_already_in_the_artifact_is_not_a_leak(world):
    """Else nobody could edit a page whose words a member also kept privately."""
    alice, _, _ = world
    artifact = await keep(alice, source=PRIVATE)
    await save_as(caller_for(alice), "personal", "house.md", f"# House\n\n{PRIVATE}")
    changed = await replace(alice, artifact, 1, source=f"{PRIVATE} Yes.")
    assert changed.version == 2


async def test_an_artifact_needs_no_sources(world):
    """A sketch made in a chat is complete without one."""
    alice, _, _ = world
    artifact = await keep(alice)
    assert await sources(alice, artifact, 1) == []


async def test_the_version_read_is_kept(world):
    """The engram moved on between reading it and keeping the chart."""
    alice, bob, _ = world
    for body in ("one", "two", "three"):
        await save_as(caller_for(alice), "team", "budget.md", body, title="Budget")
    await save_as(caller_for(alice), "team", "rent.md", "900", title="Rent")
    artifact = await keep(alice, based_on=[Source("budget.md", 2), Source("rent.md")])
    assert await sources(bob, artifact, 1) == [
        {"path": "budget.md", "title": "Budget", "version_used": 2, "state": "changed"},
        {"path": "rent.md", "title": "Rent", "version_used": 1, "state": "unchanged"},
    ]


async def test_a_replaced_source_says_so(world):
    """Its own version did not change, so only the link tells."""
    alice, _, _ = world
    caller = caller_for(alice)
    await save_as(caller, "team", "old.md", "one")
    artifact = await keep(alice, based_on=[Source("old.md")])
    await save_as(
        caller,
        "team",
        "new.md",
        "two",
        relations=Relations({LinkKind.SUPERSEDES: ("team:old.md",)}),
        replacements_confirmed=True,
    )
    [source] = await sources(alice, artifact, 1)
    assert (source["version_used"], source["state"]) == (1, "replaced")


async def test_a_deleted_source_keeps_no_name(world):
    """What was deleted for good is not remembered here, also in later versions."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "gone.md", "one")
    artifact = await keep(alice, based_on=[Source("gone.md")])
    async with transaction_scope():
        await delete_engram(caller_for(alice).principal, "team", "gone.md")
    await replace(alice, artifact, 1)
    for number in (1, 2):
        assert await sources(alice, artifact, number) == [
            {"version_used": 1, "state": "deleted"}
        ]


async def test_a_source_deleted_during_a_save_carries_over_as_deleted(world, seed):
    """The save waits for the deletion instead of failing on it."""
    alice, bob, _ = world
    await save_as(caller_for(alice), "team", "gone.md", "one")
    artifact = await keep(alice, based_on=[Source("gone.md")])
    async with transaction_scope():
        await delete_engram(caller_for(bob).principal, "team", "gone.md")
        saving = asyncio.create_task(
            replace(alice, artifact, 1), context=contextvars.Context()
        )
        await wait_for_a_lock(seed)
    assert (await saving).version == 2
    assert await sources(alice, artifact, 2) == [
        {"version_used": 1, "state": "deleted"}
    ]


async def test_sources_follow_the_versions(world):
    """Kept unless a new list comes, and an empty list clears them."""
    alice, _, _ = world
    for path in ("a.md", "b.md"):
        await save_as(caller_for(alice), "team", path, "one")
    artifact = await keep(alice, based_on=[Source("a.md")])
    await replace(alice, artifact, 1)
    await replace(alice, artifact, 2, based_on=[Source("b.md")])
    await replace(alice, artifact, 3, based_on=[])
    found = [
        [s["path"] for s in await sources(alice, artifact, number)]
        for number in (1, 2, 3, 4)
    ]
    assert found == [["a.md"], ["a.md"], ["b.md"], []]


@pytest.mark.parametrize(
    ("based_on", "code"),
    [
        ([Source("missing.md")], "not_found"),
        ([Source("a.md", 9)], "artifact_sources"),
        ([Source("a.md", 0)], "artifact_sources"),
        ([Source("a\0.md")], "not_found"),
        ([Source(f"{n}.md") for n in range(21)], "artifact_sources"),
    ],
)
async def test_a_wrong_source_stores_nothing(world, seed, based_on, code):
    """A source that cannot be true refuses the whole save."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    with pytest.raises(ArtifactRefused) as error:
        await keep(alice, based_on=based_on)
    assert error.value.code == code
    assert await totals(seed) == [0, 0, 0]


async def test_a_source_named_twice_counts_once(world):
    """An assistant that lists an engram twice is not refused for it."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    artifact = await keep(alice, based_on=[Source("a.md"), Source("a.md", 1)])
    assert len(await sources(alice, artifact, 1)) == 1


async def test_an_engram_names_the_artifacts_based_on_it(world, graph):
    """Only by their latest version, and only to who may read them."""
    alice, bob, _ = world
    engram = await save_as(caller_for(alice), "team", "a.md", "one")
    kept = await keep(alice, title="Kept", based_on=[Source("a.md")])
    dropped = await keep(alice, title="Dropped", based_on=[Source("a.md")])
    await replace(alice, dropped, 1, title="Dropped", based_on=[])
    outsider = await graph.person("eve@x.com", "Eve")
    await graph.personal_space(outsider)
    async with transaction_scope():
        assert await artifacts_from(caller_for(bob).principal, [engram.id]) == {
            engram.id: [{"title": "Kept", "ref": f"team/artifact/{kept.id}"}]
        }
        assert await artifacts_from(caller_for(bob).principal, []) == {}
    async with transaction_scope():
        assert await artifacts_from(caller_for(outsider).principal, [engram.id]) == {}


async def test_a_viewer_is_told_it_is_read_only(world, graph):
    """For a new one, a change and a deletion, and reading still works."""
    alice, bob, team = world
    artifact = await keep(alice)
    await graph.set_role(bob, team, "viewer")
    with pytest.raises(ReadOnlyMembership):
        await keep(bob)
    with pytest.raises(ReadOnlyMembership):
        await replace(bob, artifact, 1)
    with pytest.raises(ReadOnlyMembership):
        async with transaction_scope():
            await delete_artifact(caller_for(bob).principal, "team", str(artifact.id))
    assert (await version_of(bob, artifact, 1)).source == "<p>1</p>"


async def test_deleting_takes_everything_and_leaves_a_trail(world, seed, monkeypatch):
    """The record names ids and a count, never what the artifact said."""
    alice, _, team = world
    events = []
    monkeypatch.setattr(
        audit, "record", lambda action, actor, **fields: events.append((action, fields))
    )
    await save_as(caller_for(alice), "team", "a.md", "one")
    artifact = await keep(alice, based_on=[Source("a.md")])
    await replace(alice, artifact, 1)
    other = await keep(alice)
    async with transaction_scope():
        removed = await delete_artifact(
            caller_for(alice).principal, "team", str(artifact.id)
        )
    assert removed == 2
    assert events == [
        (
            "space.artifact_deleted",
            {"space_id": team.id, "artifact_id": artifact.id, "versions": 2},
        )
    ]
    assert await totals(seed) == [1, 1, 0]
    assert await seed.fetchval("SELECT id FROM artifacts") == other.id


async def two_versions(person, space: str) -> Artifact:
    """Keep an artifact with two versions and a source.

    :param person: who keeps it
    :param space: their name for the space
    :returns: the artifact, at version 2
    """
    await save_as(caller_for(person), space, "a.md", "one", title="Alpha")
    artifact = await keep(person, space, source=EXACT, based_on=[Source("a.md")])
    return await replace(person, artifact, 1, space=space, title="Weekly")


async def test_deleting_the_space_removes_artifacts(graph, seed):
    """Nothing of them stays behind."""
    alone = await graph.person("alone@x.com", "Alone")
    await graph.personal_space(alone)
    await graph.shared_space("lab", alone)
    await two_versions(alone, "lab")
    async with transaction_scope():
        await delete_space(caller_for(alone).principal, "lab")
    assert await totals(seed) == [0, 0, 0]


async def test_deleting_the_account_removes_them(world, seed):
    """Those in the person's own space go with it."""
    alice, _, _ = world
    await two_versions(alice, "personal")
    async with transaction_scope():
        await delete_account_rows(caller_for(alice).principal)
    assert await totals(seed) == [0, 0, 0]


async def test_a_shared_artifact_survives_its_author(world, seed):
    """The others keep it, and the name of who made it goes."""
    alice, _, _ = world
    await two_versions(alice, "team")
    async with transaction_scope():
        await delete_account_rows(caller_for(alice).principal)
    rows = await seed.fetch(
        "SELECT author_id, source FROM artifact_versions ORDER BY number"
    )
    assert [tuple(row) for row in rows] == [(None, EXACT), (None, "<p>1</p>")]


async def test_the_test_account_reset_removes_them(graph, seed, monkeypatch):
    """A fresh made-up person starts without the last one's artifacts."""
    monkeypatch.setattr(get_settings().embedding, "url", "")
    monkeypatch.setattr(get_settings().reading, "enabled", False)
    lode = await graph.person("lode@example.test", "Lode")
    await graph.personal_space(lode)
    await graph.shared_space("lab", lode)
    await seed.execute("INSERT INTO test_accounts (person_id) VALUES ($1)", lode.id)
    await two_versions(lode, "personal")
    await two_versions(lode, "lab")
    await reset(caller_for(lode).principal, MemoryStore())
    assert await totals(seed) == [0, 0, 0]


async def dump(person) -> ZipFile:
    """Build a person's full dump.

    :param person: whose
    :returns: the opened archive
    """
    async with transaction_scope():
        data = await build_full_dump(caller_for(person).principal, store=MemoryStore())
    return ZipFile(BytesIO(data))


async def test_the_dump_holds_every_version(world):
    """Each source is a file of its own, byte for byte, with its facts beside it."""
    alice, bob, _ = world
    artifact = await two_versions(alice, "team")
    with await dump(bob) as archive:
        entries = json.loads(archive.read("data/artifacts.json"))
        manifest = json.loads(archive.read("manifest.json"))
        sources = [archive.read(entry["archive_path"]) for entry in entries]
    assert sources == [EXACT.encode(), b"<p>1</p>"]
    assert [entry["archive_path"] for entry in entries] == [
        f"spaces/team/artifacts/{artifact.id}/{number}.html" for number in (1, 2)
    ]
    first = entries[0]
    assert first.pop("created")
    assert first == {
        "space": "team",
        "id": str(artifact.id),
        "version": 1,
        "title": "Budget chart",
        "kind": "html",
        "description": "Spending per month",
        "message": "Kept",
        "author": "Alice",
        "channel": "assistant",
        "based_on": [
            {
                "path": "a.md",
                "title": "Alpha",
                "version_used": 1,
                "state": "unchanged",
            }
        ],
        "archive_path": f"spaces/team/artifacts/{artifact.id}/1.html",
    }
    assert manifest["contents"]["artifacts"] == 1
    assert manifest["contents"]["artifact_versions"] == 2


@pytest.mark.parametrize(
    ("kind", "extension"),
    [("html", "html"), ("svg", "svg"), ("mermaid", "mmd"), ("markdown", "md")],
)
async def test_each_kind_gets_its_own_extension(world, kind, extension):
    """So the file opens in the right program."""
    alice, _, _ = world
    await keep(alice, kind=kind)
    with await dump(alice) as archive:
        [entry] = json.loads(archive.read("data/artifacts.json"))
    assert entry["archive_path"].endswith(f"/1.{extension}")


async def test_an_odd_title_is_safe_in_the_dump(world):
    """A title never becomes part of a file name, and is kept as written."""
    alice, _, _ = world
    await keep(alice, title="../../<script>")
    with await dump(alice) as archive:
        names = archive.namelist()
        [entry] = json.loads(archive.read("data/artifacts.json"))
    assert not [name for name in names if ".." in name or "<" in name]
    assert entry["title"] == "../../<script>"


async def test_the_json_export_holds_the_current_source(world):
    """Only the latest, and no field at all in a space without artifacts."""
    alice, _, _ = world
    artifact = await two_versions(alice, "team")
    async with transaction_scope():
        payload = json.loads(await build_json_export(caller_for(alice).principal))
    spaces = {space["alias"]: space for space in payload["spaces"]}
    assert "artifacts" not in spaces["personal"]
    [entry] = spaces["team"]["artifacts"]
    assert entry.pop("created") <= entry.pop("updated")
    assert entry == {
        "id": str(artifact.id),
        "title": "Weekly",
        "kind": "html",
        "description": "Spending per month",
        "version": 2,
        "source": "<p>1</p>",
        "based_on": [
            {
                "path": "a.md",
                "title": "Alpha",
                "version_used": 1,
                "state": "unchanged",
            }
        ],
    }


async def test_the_export_leaves_out_other_peoples_artifacts(world):
    """What another member keeps in their own space is not in it."""
    alice, bob, _ = world
    await keep(alice, "personal", source="<p>secret</p>")
    with await dump(bob) as archive:
        assert json.loads(archive.read("data/artifacts.json")) == []
        assert not [name for name in archive.namelist() if "/artifacts/" in name]
        assert "artifacts" not in archive.read("data/current.json").decode()


async def test_nothing_it_says_is_logged(world, caplog):
    """Not by saving, refusing, exporting or deleting."""
    alice, _, _ = world
    caplog.set_level(logging.DEBUG)
    words = {"title": "Zebrafish", "description": "Quokka", "source": "Axolotl"}
    artifact = await keep(alice, **words)
    with pytest.raises(ArtifactRefused) as error:
        await replace(alice, artifact, 1, **words | {"source": "Narwhal\0"})
    (await dump(alice)).close()
    async with transaction_scope():
        await delete_artifact(caller_for(alice).principal, "team", str(artifact.id))
    logged = caplog.text + repr(error.value)
    assert not [word for word in (*words.values(), "Narwhal") if word in logged]
