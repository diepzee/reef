"""Test fixtures: a real Postgres, real RLS policies, a real household.

``DATABASE_URL`` is set before any ``reef`` import because ``reef.db`` builds
its engine at module scope; pointing it at ``reef_test`` afterwards would be
too late.
"""

import asyncio
import os
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

from reef.browser_session_schema import statements as browser_session_statements
from reef.config import get_settings

os.environ["DATABASE_URL"] = get_settings().database.test_url

import asyncpg
import httpx
import pytest
import pytest_asyncio
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from piccolo.table import create_db_tables, drop_db_tables

from reef.access import Principal
from reef.artifact_schema import artifact_statements
from reef.attachments import add_attachment
from reef.comment_schema import comment_statements, drop_comment_functions
from reef.data_schema import data_statements, drop_data_functions
from reef.db import DB, transaction_scope
from reef.dream_schema import dream_statements
from reef.engrams import save_engram
from reef.folder_schema import statements as folder_statements
from reef.gather_schema import gather_statements
from reef.item_schema import drop_item_triggers, item_statements
from reef.jumpstart_schema import statements as jumpstart_statements
from reef.methods import Caller
from reef.models import TABLES, Attachment, Engram, Person, Space, SpaceKind
from reef.piccolo_migrations.reef_2026_12_19t20_00_00_000000 import (
    STATEMENTS as ONBOARDING_STATEMENTS,
)
from reef.piccolo_migrations.reef_2026_12_30t16_00_00_000000 import (
    STATEMENTS as ACQUISITION_STATEMENTS,
)
from reef.piccolo_migrations.reef_2026_12_30t17_00_00_000000 import (
    FUNCTIONS as SHARED_REUSE_FUNCTIONS,
)
from reef.piccolo_migrations.reef_2026_12_30t17_00_00_000000 import (
    POLICIES as SHARED_REUSE_POLICIES,
)
from reef.rls import (
    AUTHZ_ROLE,
    alias_statements,
    appearance_statements,
    avatar_statements,
    call_log_statements,
    constraint_statements,
    drop_avatar_statements,
    drop_disclosure_statements,
    drop_mutation_statements,
    embedding_statements,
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
from reef.search import search_statements
from reef.share_schema import drop_share_functions, report_statements, share_statements
from reef.storage_schema import drop_storage_functions, storage_statements
from reef.workload_schema import drop_workload_functions, workload_statements


@pytest.fixture
def parts_enabled(monkeypatch):
    """Enable the dark-launched part feature only in its explicit tests."""
    monkeypatch.setattr(get_settings().search, "parts", True)


CONTENT_TABLES = ("revisions", "attachments", "folders", "promotions", "engrams")

_FORMER_TABLES = (
    "cove_appearances",
    "page_access",
    "page_heat",
    "page_embeddings",
    "pages",
    "coves",
)
"""Tables renamed by the ``2026-11-20T10:00:00`` migration, by their old names."""

PROBE_ROLE = "reef_probe"
"""A non-owner login role standing in for production's ``reef_app``.

The suite's own connection is ``reef``, which *owns* the tables. An owner's
privileges are implicit, so column-level grants -- ``REVOKE UPDATE`` then
``GRANT UPDATE (version)`` -- do not constrain it the way they constrain
``reef_app``. Any test asserting "a member cannot rewrite a space's slug" would
pass against the owner for the wrong reason. Tests that assert a *privilege*
rather than a *policy* must therefore run through :func:`probe`.
"""

_MISSING_PROBE_ROLE = f"""
The {PROBE_ROLE} role does not exist in the test cluster.

It is created at cluster bootstrap by docker/initdb, which only runs on a
fresh volume. On a cluster that predates it, create it once as the superuser:

    PGPASSWORD=postgres psql -h localhost -p 5433 -U postgres -d postgres \\
      -c "CREATE ROLE {PROBE_ROLE} WITH LOGIN PASSWORD 'probe' NOSUPERUSER \\
          NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION"
    PGPASSWORD=postgres psql -h localhost -p 5433 -U postgres -d reef_test \\
      -c "GRANT CONNECT ON DATABASE reef_test TO {PROBE_ROLE}" \\
      -c "GRANT USAGE ON SCHEMA public TO {PROBE_ROLE}"
"""

_MISSING_VECTOR_EXTENSION = """
The vector extension does not exist in the test database.

It is created at cluster bootstrap by docker/initdb, as the superuser: the
extension is not trusted, so the app role cannot create it for itself.

On a cluster that predates it, `just db-roles` creates it. If that fails
because the cluster still runs the plain postgres:17 image, `just
db-recreate` replaces the cluster -- and deletes local development data.
"""


TEMP_RIGHT_SCRIPT = (
    Path(__file__).resolve().parent.parent / "scripts" / "provision_temp_right.sql"
)
"""What an operator runs in production so the app role cannot make temporary
tables. The ``schema`` fixture runs the same file on the test database."""


async def run_temp_right_script(connection: asyncpg.Connection) -> None:
    """Run the operator's script as it stands on disk.

    :param connection: a connection to the database to change
    :raises asyncpg.RaiseError: when an app role still holds the right after it
    """
    await connection.execute(TEMP_RIGHT_SCRIPT.read_text())


def probe_dsn() -> str:
    """Return the test database DSN with the probe role's credentials.

    :returns: a DSN usable by asyncpg
    """
    return _swap_user(get_settings().database.test_url, PROBE_ROLE, "probe")


def _swap_user(dsn: str, user: str, password: str) -> str:
    """Return ``dsn`` with its userinfo replaced.

    :param dsn: a ``postgresql://user:pass@host/db`` connection string
    :param user: replacement username
    :param password: replacement password
    :returns: the rewritten DSN
    """
    scheme, _, rest = dsn.partition("://")
    _, _, hostpart = rest.rpartition("@")
    return f"{scheme}://{user}:{password}@{hostpart}"


def seed_dsn() -> str:
    """Return a DSN able to insert fixture rows past the identity policies.

    Fixture data stands for rows that already exist -- people who were
    invited long ago, spaces already created. Under the identity policies
    those rows cannot be *created* by an unarmed connection, and rightly so:
    ``persons_invite_insert`` demands an inviter, so a person with no inviter
    can only be seeded out of band. That is exactly how reef's own first
    person came to exist, and it stays a deliberate manual act rather than
    something the application can do.

    Defaults to the superuser the local ``docker-compose.yml`` creates.
    Override with ``REEF_SEED_DATABASE_URL`` for a cluster set up differently.

    :returns: a DSN usable by asyncpg
    """
    override = os.environ.get("REEF_SEED_DATABASE_URL")
    if override:
        return override
    return _swap_user(get_settings().database.test_url, "postgres", "postgres")


_MISSING_AUTHZ_ROLE = f"""
The {AUTHZ_ROLE} role does not exist in the test cluster, so the RLS helper
functions cannot be created and these tests would prove a shape production
does not have.

It is created at cluster bootstrap by docker/initdb, which only runs on a
fresh volume. On a cluster that predates it, create it once as the superuser:

    PGPASSWORD=postgres psql -h localhost -p 5433 -U postgres -d postgres \\
      -c "CREATE ROLE {AUTHZ_ROLE} NOLOGIN BYPASSRLS" \\
      -c "GRANT {AUTHZ_ROLE} TO reef"
    PGPASSWORD=postgres psql -h localhost -p 5433 -U postgres -d reef_test \\
      -c "GRANT CREATE ON SCHEMA public TO {AUTHZ_ROLE}"
"""


@pytest.fixture(autouse=True)
def _restore_environment():
    """Leave the process environment as each test found it.

    A test that writes to it directly, past monkeypatch, could otherwise put
    every later test in insecure mode.
    """
    saved = dict(os.environ)
    yield
    if dict(os.environ) != saved:
        os.environ.clear()
        os.environ.update(saved)


def refuse_unless_test_database(current: str, test_url: str) -> None:
    """Stop the suite when its engine does not point at the test database.

    The ``schema`` fixture drops and recreates every table. ``reef.db``
    builds its engine when it is first imported, so a test file that imports
    ``reef`` before this module has set ``DATABASE_URL`` gets an engine on
    the development database. This check is what stands between that and an
    empty development database.

    :param current: the name of the database the engine is connected to
    :param test_url: the connection string of the test database
    :raises RuntimeError: when the two databases differ; the message names
        both and holds nothing else of the connection string
    """
    wanted = urlsplit(test_url).path.lstrip("/")
    if current != wanted:
        raise RuntimeError(
            f"The tests drop and recreate every table, and the engine points at "
            f"the database {current!r}, not at the test database {wanted!r}. "
            f"Nothing was changed. Run the tests with `just test-py`, and never "
            f"import reef before tests/conftest.py has run."
        )


@pytest_asyncio.fixture(scope="session", autouse=True)
async def schema():
    """Build the schema once per session, including RLS policies.

    Only in the test database: it asks the database for its name before any
    other statement, see :func:`refuse_unless_test_database`.

    The policy DDL comes from ``reef.rls``, the same module the real
    migration uses, so production and tests can never apply different
    policies -- a difference there would mean tests validate policies
    production does not enforce.

    That guarantee now extends to role shape, not just statements: the
    helper functions are owned by a ``BYPASSRLS`` role, and whether a policy
    recurses depends entirely on who owns them. A cluster missing the role
    fails here, loudly, rather than silently testing something else.
    """
    await DB.start_connection_pool()
    # Before anything else: every statement below changes the database.
    current = await DB._run_in_new_connection("SELECT current_database() AS name")
    refuse_unless_test_database(current[0]["name"], get_settings().database.test_url)
    # Without this role the tests would run on a shape production does not have.
    if not await DB._run_in_new_connection(
        f"SELECT 1 FROM pg_roles WHERE rolname = '{AUTHZ_ROLE}'"
    ):
        raise RuntimeError(_MISSING_AUTHZ_ROLE)
    if not await DB._run_in_new_connection(
        f"SELECT 1 FROM pg_roles WHERE rolname = '{PROBE_ROLE}'"
    ):
        raise RuntimeError(_MISSING_PROBE_ROLE)
    if not await DB._run_in_new_connection(
        "SELECT 1 FROM pg_extension WHERE extname = 'vector'"
    ):
        raise RuntimeError(_MISSING_VECTOR_EXTENSION)
    # In production the app role cannot make temporary tables, so the probe
    # must not be able to either. The suite's own role owns this database,
    # which is what the operator's script needs. Every session, because a
    # privilege on a database outlives the tables dropped below.
    owner = await asyncpg.connect(get_settings().database.test_url)
    try:
        await run_temp_right_script(owner)
    finally:
        await owner.close()
    # The tables as they were named before cove became space and page became
    # engram. Every checkout shares reef_test, so one that last ran older code
    # leaves them behind, and test_migration_chain would read them as the
    # migrated schema diverging from this one.
    await DB._run_in_new_connection(
        f"DROP TABLE IF EXISTS {', '.join(_FORMER_TABLES)} CASCADE"
    )
    await drop_db_tables(*reversed(TABLES))
    await create_db_tables(*TABLES)
    # Granted here rather than in docker/initdb because the tables do not
    # exist at cluster bootstrap. Exactly what production grants reef_app --
    # no more, so a privilege the app does not have is one the probe does
    # not have either.
    #
    # Before enable_statements, not after: the policy DDL revokes table-wide
    # UPDATE on spaces and grants back only the version column, and a blanket
    # grant afterwards would silently undo it -- leaving a member able to
    # rewrite a space's slug while the suite reported success.
    for table in (
        *CONTENT_TABLES,
        "memberships",
        "spaces",
        "persons",
        "space_appearances",
        "jobs",
        "links",
        "engram_access",
        "engram_heat",
        "search_log",
        "call_log",
        "onboarding",
        "engram_embeddings",
        "embedding_spend",
        "file_pages",
        "file_embeddings",
        "reading_spend",
    ):
        await DB._run_in_new_connection(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {PROBE_ROLE}"
        )
    # Sequences too, exactly as scripts/provision_app_role.py grants them in
    # production. memberships has a serial key, so without this the probe is
    # *more* constrained than the role it stands in for -- and a test would
    # read a missing sequence grant as a policy refusal.
    await DB._run_in_new_connection(
        f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {PROBE_ROLE}"
    )
    # Superseded function signatures are dropped before the schema is built:
    # changing an argument list creates a second function rather than
    # replacing the first, and two candidates make every call ambiguous.
    #
    # Deliberately this list rather than a blanket sweep of every rif_*
    # function. A sweep was tried and reverted: dropping them CASCADE takes
    # the policies of any table drop_db_tables did not own with them, and the
    # suite went from green to intermittently failing whole sessions. What a
    # sweep would have caught -- a function left behind by a rewritten branch
    # -- test_migration_chain now catches better, by comparing the migrated
    # schema against what reef.rls actually declares rather than against
    # whatever this database happens to contain.
    for statement in (
        drop_disclosure_statements()
        + drop_mutation_statements()
        + drop_avatar_statements()
        # Its parameter was p_page before page became engram, and CREATE OR
        # REPLACE cannot rename a parameter. The groups above cover the rest.
        + ["DROP FUNCTION IF EXISTS reef_retire_links(uuid)"]
    ):
        await DB._run_in_new_connection(statement)
    # appearance_statements, job_statements, link_statements, avatar_statements and
    # open_door_statements are listed separately on purpose: none is part of
    # enable_statements, because historical migrations call that and predate
    # the table and the columns each needs. See their docstrings.
    for statement in (
        constraint_statements()
        + search_statements()
        + enable_statements()
        + appearance_statements()
        + job_statements()
        + link_statements()
        + usage_statements()
        + search_log_statements()
        + call_log_statements()
        + test_account_statements()
        + embedding_statements()
        + file_text_statements()
        + session_epoch_statements()
        + browser_session_statements()
        + alias_statements()
        + open_door_statements()
        + avatar_statements()
        + person_column_grant_statements()
        + write_token_statements()
        + dream_statements()
        + gather_statements()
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
        + ONBOARDING_STATEMENTS[2:]
        + ACQUISITION_STATEMENTS[1:]
        + SHARED_REUSE_FUNCTIONS
        + SHARED_REUSE_POLICIES
    ):
        await DB._run_in_new_connection(statement)
    try:
        yield
    finally:
        await DB._run_in_new_connection(
            "DROP TABLE IF EXISTS workload_leases, workload_events CASCADE"
        )
        # The suite deliberately rebuilds its test schema, so it cannot restore
        # pre-run data. Do remove these branch-only tables: older worktrees cannot
        # know to drop them and compare their schema against their migration chain.
        await DB._run_in_new_connection("DROP TABLE IF EXISTS gather_provenance")
        await DB._run_in_new_connection(
            "DROP TABLE IF EXISTS account_storage, items, engram_access, artifact_data_rates, artifact_data_consents, artifact_data, artifact_comments, artifact_shares, artifact_sources, artifact_versions, artifacts"
        )
        for statement in (
            drop_workload_functions()
            + drop_storage_functions()
            + drop_item_triggers()
            + drop_data_functions()
            + drop_comment_functions()
            + drop_share_functions()
        ):
            await DB._run_in_new_connection(statement)
        assert (
            await DB._run_in_new_connection(
                "SELECT to_regclass('gather_provenance') AS remaining"
            )
        )[0]["remaining"] is None
        await DB._run_in_new_connection(
            f'GRANT TEMPORARY ON DATABASE "{current[0]["name"]}" TO PUBLIC'
        )
        await DB.close_connection_pool()


@pytest_asyncio.fixture
async def probe():
    """Yield a raw connection as the non-owner role, for privilege assertions.

    Use this instead of the ambient Piccolo connection whenever a test asserts
    that something is *refused*. The suite's own role owns the tables, so it
    is not bound by column grants and would report success where production
    reports "permission denied" -- see :data:`PROBE_ROLE`.

    Policies still apply to both roles (``FORCE ROW LEVEL SECURITY``), so
    row-visibility tests do not need this; privilege tests do.

    :returns: an open asyncpg connection, closed on teardown
    """
    connection = await asyncpg.connect(probe_dsn())
    try:
        yield connection
    finally:
        await connection.close()


@pytest_asyncio.fixture(autouse=True)
async def clean():
    """Empty every table between tests.

    TRUNCATE, not DELETE: an unarmed DELETE against an RLS-protected table
    is itself filtered and would silently remove nothing.
    """
    await DB._run_in_new_connection(
        f"TRUNCATE {', '.join(CONTENT_TABLES)}, memberships, spaces, persons "
        f"RESTART IDENTITY CASCADE"
    )


@pytest_asyncio.fixture
async def tx():
    """Run the test inside one transaction, so arming RLS sticks.

    The SQLAlchemy suite passed a ``session`` into every call; Piccolo
    queries are ambient, so what a test needs instead is simply to be inside
    a transaction. Tests that manage their own scopes (``test_security``)
    do not request this.
    """
    async with transaction_scope():
        yield


class Graph:
    """Builders for arbitrary person/space/membership topologies.

    These seed *pre-existing* state, so they write through a connection that
    is not subject to the identity policies -- see :func:`seed_dsn` for why
    that is the honest shape rather than a shortcut. Behaviour under the
    policies is exercised by the code under test, never by these builders.

    Piccolo queries are ambient, so these are plain coroutines: the caller
    decides whether the code being tested runs inside a transaction.
    """

    def __init__(self, connection) -> None:
        """Hold the seeding connection.

        :param connection: an asyncpg connection able to bypass the policies
        """
        self._connection = connection

    async def person(
        self,
        email: str,
        display_name: str,
        invited_by: Person | None = None,
        subject: str | None = None,
    ) -> Person:
        """Create one person row.

        :param email: the person's email address
        :param display_name: how the person is addressed
        :param invited_by: the inviter, when the test cares about provenance
        :param subject: a provider subject, as a person who has signed in has
        :returns: the saved person
        """
        row = Person(email=email, display_name=display_name)
        if invited_by is not None:
            row.invited_by_person_id = invited_by.id
        row.subject = subject
        await self._connection.execute(
            "INSERT INTO persons (id, email, display_name, invited_by_person_id, "
            "subject) VALUES ($1, $2, $3, $4, $5)",
            row.id,
            email,
            display_name,
            invited_by.id if invited_by is not None else None,
            subject,
        )
        # The row was written behind Piccolo's back, so the model still
        # believes it is new and .save() would INSERT a duplicate rather than
        # UPDATE. Tests legitimately mutate seeded rows (binding a subject,
        # say), so tell the model what is true.
        row._exists_in_db = True
        return row

    async def personal_space(self, owner: Person, slug: str | None = None) -> Space:
        """Create a personal space plus its single membership.

        :param owner: the person the space belongs to
        :param slug: explicit slug; defaults to the onboarding form
        :returns: the saved space
        """
        space = Space(
            slug=slug or f"personal-{owner.id.hex}",
            kind=SpaceKind.PERSONAL.value,
            owner_person_id=owner.id,
        )
        await self._insert_space(space, owner, alias="personal")
        return space

    async def shared_space(self, slug: str, owner: Person, *members: Person) -> Space:
        """Create a shared space owned by ``owner``, with memberships.

        :param slug: the space's slug
        :param owner: the accountable owner, who is also a member
        :param members: further people to admit
        :returns: the saved space
        """
        space = Space(slug=slug, kind=SpaceKind.SHARED.value, owner_person_id=owner.id)
        await self._insert_space(space, owner, *members, alias=slug)
        return space

    async def add_membership(
        self, person: Person, space: Space, role: str, alias: str | None = None
    ) -> None:
        """Admit ``person`` to ``space`` with an explicit role.

        Seeded rather than inserted through the application: admitting
        somebody is an owner-only act under ``memberships_insert``, and a
        test that only wants the resulting topology should not have to
        impersonate the owner to get it.

        :param person: who to admit
        :param space: which space
        :param role: the role to store
        """
        await self._connection.execute(
            "INSERT INTO memberships (person_id, space_id, role, alias) "
            "VALUES ($1, $2, $3, $4)",
            person.id,
            space.id,
            role,
            alias or space.slug,
        )

    async def bind_subject(self, person: Person, subject: str) -> None:
        """Give a seeded person a provider subject, as a prior sign-in would.

        Written through the seeding connection: an unarmed ``UPDATE`` is
        filtered to zero rows by ``persons_self_update`` and raises nothing,
        so doing this through the ORM would silently do nothing at all.

        :param person: the person to bind
        :param subject: the provider subject to store
        """
        await self._connection.execute(
            "UPDATE persons SET subject = $1 WHERE id = $2", subject, person.id
        )
        person.subject = subject

    async def erase_person(self, person: Person) -> None:
        """Delete a seeded person outright.

        :param person: the person to remove
        """
        await self._connection.execute("DELETE FROM persons WHERE id = $1", person.id)

    async def set_role(self, person: Person, space: Space, role: str) -> None:
        """Set a membership's role directly.

        ``memberships`` has no ``UPDATE`` policy at all -- role changes belong
        to the ownership-transfer function -- so a test that wants a viewer
        has to seed one.

        :param person: whose membership
        :param space: which space
        :param role: the role to store
        """
        await self._connection.execute(
            "UPDATE memberships SET role = $1 WHERE person_id = $2 AND space_id = $3",
            role,
            person.id,
            space.id,
        )

    async def drop_membership(self, person: Person, space: Space) -> None:
        """Remove a membership directly.

        :param person: whose membership
        :param space: which space
        """
        await self._connection.execute(
            "DELETE FROM memberships WHERE person_id = $1 AND space_id = $2",
            person.id,
            space.id,
        )

    async def backdate_person(self, person: Person, created_at) -> None:
        """Move a person's creation time, for invite-window tests.

        :param person: the person to backdate
        :param created_at: the timestamp to store
        """
        await self._connection.execute(
            "UPDATE persons SET created_at = $1 WHERE id = $2", created_at, person.id
        )

    async def _insert_space(
        self, space: Space, *members: Person, alias: str | None = None
    ) -> None:
        """Insert a space row and one membership per member.

        :param space: the space to write
        :param members: everyone who belongs to it
        """
        await self._connection.execute(
            "INSERT INTO spaces (id, slug, kind, owner_person_id, version) "
            "VALUES ($1, $2, $3, $4, 0)",
            space.id,
            space.slug,
            space.kind,
            space.owner_person_id,
        )
        space._exists_in_db = True
        for person in members:
            await self._connection.execute(
                "INSERT INTO memberships (person_id, space_id, role, alias) "
                "VALUES ($1, $2, 'member', $3)",
                person.id,
                space.id,
                alias or space.slug,
            )


@pytest_asyncio.fixture
async def seed():
    """Yield a connection that is not subject to the identity policies.

    Two jobs, both about telling the truth rather than bypassing it:

    Seeding rows that stand for pre-existing state (see :func:`seed_dsn`),
    and *asserting* on state a policy deliberately hides from the code under
    test. A test that checks "the invitee row was written with this address"
    cannot read it as the inviter -- that is the policy working -- so it
    reads it here instead, where the answer is the database's rather than the
    principal's.

    :returns: an open asyncpg connection, closed on teardown
    """
    connection = await asyncpg.connect(seed_dsn())
    try:
        yield connection
    finally:
        await connection.close()


@pytest_asyncio.fixture
async def graph(seed):
    """Expose the topology builders to a test.

    :param seed: the policy-free connection the builders write through
    :returns: the builder object
    """
    return Graph(seed)


@pytest_asyncio.fixture
async def household(graph: Graph) -> dict:
    """Two people, two personal spaces, one shared space they both belong to.

    :returns: mapping with keys ``wouter``, ``partner``, ``w_personal``,
        ``p_personal``, ``shared``
    """
    wouter = await graph.person("wouter@example.test", "Wouter")
    partner = await graph.person("partner@example.test", "Partner")
    w_personal = await graph.personal_space(wouter, slug="wouter")
    p_personal = await graph.personal_space(partner, slug="partner")
    shared = await graph.shared_space("household", wouter, partner)
    return {
        "wouter": wouter,
        "partner": partner,
        "w_personal": w_personal,
        "p_personal": p_personal,
        "shared": shared,
    }


@pytest_asyncio.fixture
async def api(monkeypatch, graph):
    """Stand up an HTTP client against the web JSON API with a fixed secret.

    Shared by ``test_web_api_read.py`` and ``test_web_api_write.py`` so both
    exercise the same registered routes and cookie-sealing secret.

    :param monkeypatch: pytest's monkeypatch fixture
    :param graph: the topology-builder fixture, pulled in for fixture ordering
    :returns: an async client bound to the FastMCP ASGI app
    """
    from reef.server import mcp
    from reef.web.routes_api import register_api_routes

    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    register_api_routes(mcp)
    transport = httpx.ASGITransport(app=mcp.http_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://reef.example"
    ) as client:
        yield client


def _login(client: httpx.AsyncClient, person) -> None:
    """Seal a session token for ``person`` and attach it to the client's cookies.

    Every existing session cookie is dropped first, and that is load-bearing
    rather than tidiness. ``api()`` renews the session on each successful
    response, so the jar ends up holding a *second* ``reef_session`` -- the
    server's, scoped to the ``reef.example`` domain -- alongside the
    domain-less one this helper sets. ``Cookies.set`` only replaces the
    latter, so a second ``_login`` in the same test would leave the first
    person's server-issued cookie in place and keep sending it.

    The failure that causes is silent and points the wrong way: a test that
    logs in as one person, switches to another, and asserts the second
    cannot reach something passes while never having switched at all.

    :param client: the HTTP client to log in
    :param person: the person to seal a session for
    """
    from reef.web.session import seal

    for cookie in list(client.cookies.jar):
        if cookie.name in {"reef_session", "__Host-reef_session", "rif_session"}:
            client.cookies.jar.clear(cookie.domain, cookie.path, cookie.name)
    token = seal(person.id, person.email, secret="test-secret")
    client.cookies.set("reef_session", token)


@pytest_asyncio.fixture
async def world(graph: Graph):
    """Two people; alice owns 'team' with bob.

    Builders run outside a transaction so the seeded rows are committed
    before any HTTP request runs -- the handlers under test open their own
    ``transaction_scope()`` and would not see uncommitted work.

    :param graph: the topology-builder fixture
    :returns: a tuple of ``(alice, bob, team)``
    """
    alice = await graph.person("alice@x.com", "Alice")
    bob = await graph.person("bob@x.com", "Bob")
    await graph.personal_space(alice)
    await graph.personal_space(bob)
    team = await graph.shared_space("team", alice, bob)
    return alice, bob, team


class SpanCapture(SpanExporter):
    """Collects spans in memory instead of shipping them anywhere."""

    def __init__(self) -> None:
        """Start with no spans."""
        self.spans: list = []

    def export(self, spans) -> SpanExportResult:
        """Record the batch.

        :param spans: spans being exported
        :returns: always success
        """
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        """Nothing to release."""


@pytest.fixture
def captured() -> SpanCapture:
    """Configure Logfire with scrubbing and an in-memory exporter.

    The same configuration production uses, minus the export: Logfire
    becomes the tracer provider, so FastMCP's spans arrive here too.
    ``send_to_logfire=False`` keeps this offline: no credentials, no network,
    nothing that could make the suite depend on a third party being up.

    :returns: the exporter holding whatever was exported
    """
    import logfire

    from reef import telemetry

    sink = SpanCapture()
    logfire.configure(
        service_name="reef-test",
        send_to_logfire=False,
        console=False,
        scrubbing=telemetry.scrubbing(),
        additional_span_processors=[SimpleSpanProcessor(sink)],
    )
    return sink


def caller_for(person) -> Caller:
    """Build the caller the MCP transport would build for this person.

    :param person: a seeded person
    :returns: the caller
    """
    principal = Principal(person_id=person.id, email=person.email)
    return Caller(principal=principal, writer="assistant", session_id=None)


async def save_as(caller: Caller, space: str, path: str, body: str, **kw) -> Engram:
    """Save an engram in a transaction of its own, as a tool call would.

    :param caller: who saves it
    :param space: the caller's name for the space
    :param path: the engram's path
    :param body: its text
    :param kw: further arguments to :func:`reef.engrams.save_engram`
    :returns: the saved engram
    """
    async with transaction_scope():
        return await save_engram(caller.principal, space, path, body, message="x", **kw)


class Store:
    """An object store that keeps nothing and signs fake URLs."""

    async def put(self, key: str, data: bytes, mime: str) -> None:
        """Discard the bytes."""

    async def signed_url(
        self, key: str, expires_in: int, *, mime: str = "", filename: str = ""
    ) -> str:
        """Return a stand-in URL."""
        return f"https://files.example/{key}?ttl={expires_in}"


class MemoryStore:
    """An object store that keeps bytes in memory and gives them back.

    Every instance shares one dict, so a store the code under test makes for
    itself, with ``S3ObjectStore`` patched to this class, reads what a test
    stored. Keys are unique per file, so tests do not see each other's bytes.
    """

    objects: ClassVar[dict[str, bytes]] = {}

    async def put(self, key: str, data: bytes, mime: str) -> None:
        """Keep the bytes.

        :param key: object key
        :param data: raw bytes
        :param mime: content type, ignored here
        """
        self.objects[key] = data

    async def signed_url(
        self, key: str, expires_in: int, *, mime: str = "", filename: str = ""
    ) -> str:
        """Return a stand-in URL.

        :param key: object key
        :param expires_in: lifetime in seconds
        :param mime: the stored content type, ignored here
        :param filename: the stored filename, ignored here
        :returns: a URL that names the key
        """
        return f"https://files.example/{key}?ttl={expires_in}"

    async def get(self, key: str) -> bytes:
        """Return the bytes kept under a key.

        :param key: object key
        :returns: the bytes
        :raises KeyError: when nothing is kept under it
        """
        return self.objects[key]

    async def delete(self, key: str) -> None:
        """Forget the bytes under a key, if any.

        :param key: object key
        """
        self.objects.pop(key, None)


async def things_of(api, kind: str, **params) -> list[dict]:
    """Read the website's one list, and keep the things of one kind.

    :param api: the web client, signed in
    :param kind: ``engram``, ``file`` or ``artifact``
    :param params: further query parameters
    :returns: what the website shows of each, in order
    """
    answer = await api.get("/api/items", params={"kind": kind, **params})
    assert answer.status_code == 200, answer.text
    return [item[kind] for item in answer.json()["items"]]


async def store_as(
    caller: Caller,
    space: str,
    filename: str,
    data: bytes,
    mime: str,
    description: str,
) -> Attachment:
    """Store a file as a tool call would, its bytes kept in a :class:`MemoryStore`.

    :param caller: who stores it
    :param space: the caller's name for the space
    :param filename: the file's name
    :param data: its bytes
    :param mime: the type the caller claims for it
    :param description: what the file is
    :returns: the stored file, ready
    """
    return await add_attachment(
        caller.principal,
        space,
        data,
        mime,
        filename=filename,
        description=description,
        store=MemoryStore(),
    )


async def attach_file(caller: Caller, space: str, description: str) -> str:
    """Store a described PDF and return its key.

    :param caller: who stores it
    :param space: the caller's name for the space
    :param description: what the file is
    :returns: the file's key
    """
    attachment = await add_attachment(
        caller.principal,
        space,
        b"%PDF",
        "application/pdf",
        filename="policy.pdf",
        description=description,
        store=Store(),
    )
    return attachment.object_key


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
