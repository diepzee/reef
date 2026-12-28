"""Artifact sharing through the same rights as the production app."""

import asyncio
import hashlib
import json
import sys
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4
from zipfile import ZipFile

import asyncpg
import pytest
from conftest import caller_for, probe_dsn, save_as, wait_for_a_lock
from former_names import without_former_names
from test_artifact_storage import PRIVATE, arm_raw, seed_artifact

from reef.db import DB, transaction_scope

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


@asynccontextmanager
async def app_role():
    """Run service calls with production-equivalent table and function rights."""
    with (
        patch.object(DB, "pool", None),
        patch.object(DB, "config", {"dsn": probe_dsn()}),
    ):
        async with transaction_scope():
            assert (
                await DB.current_transaction.get().connection.fetchval(
                    "SELECT current_user"
                )
            ) == "reef_probe"
            yield


@pytest.fixture
async def shared_world(world, graph, seed):
    """Give an outsider no membership and an artifact two distinct versions."""
    alice, bob, team = world
    guest = await graph.person("guest@example.test", "Guest")
    await graph.personal_space(guest)
    ids = await seed_artifact(seed, team, alice)
    await seed.execute(
        "UPDATE artifacts SET title='Later title', description='Later description', version=2 WHERE id=$1",
        ids["artifact"],
    )
    await seed.execute(
        "INSERT INTO artifact_versions (id, artifact_id, number, title, description, source, message, author_id) VALUES ($1,$2,2,'Later title','Later description','<p>2</p>','Secret message',$3)",
        uuid4(),
        ids["artifact"],
        alice.id,
    )
    return alice, bob, guest, team, ids


async def make(person, artifact, **options):
    """Make a share under the constrained app role."""
    from reef.shares import make_share

    async with app_role():
        return await make_share(
            caller_for(person).principal, "team", str(artifact), **options
        )


async def read_link(token):
    """Read a link without an armed person under the constrained app role."""
    from reef.shares import read_by_token

    async with app_role():
        return await read_by_token(token)


async def read_named(person, identifier):
    """Read a named share under the constrained app role."""
    from reef.shares import read_shared

    async with app_role():
        return await read_shared(caller_for(person).principal, str(identifier))


async def test_link_keeps_only_a_hash_and_returns_one_safe_version(
    shared_world, seed, caplog, captured
):
    """S2.4/S2.5: the link returns the covered version and no context."""
    alice, _, _, _, ids = shared_world
    made = await make(alice, ids["artifact"], version=1)
    token = made["token"]
    assert len(token) == 43
    digest = hashlib.sha256(token.encode()).hexdigest()
    row = dict(await seed.fetchrow("SELECT * FROM artifact_shares"))
    assert row["token_hash"] == digest and token not in str(row)
    found = await read_link(token)
    assert set(found) == {
        "title",
        "description",
        "kind",
        "source",
        "version",
        "created_at",
        "level",
        "keeps_data",
        "shows_data",
    }
    assert found | {"created_at": None} == {
        "title": "Budget chart",
        "description": "Spending per month",
        "kind": "html",
        "source": "<p>1</p>",
        "version": 1,
        "created_at": None,
        "level": "view",
        "keeps_data": False,
        "shows_data": False,
    }
    assert await read_link("never-existing") is None
    assert await read_link("a" * 43) is None
    records = caplog.text + str([span.attributes for span in captured.spans])
    assert token not in records and digest not in records
    assert await seed.fetchval("SELECT count(*) FROM call_log") == 0


@pytest.mark.parametrize("level", ["view", "comment", "edit"])
async def test_named_reads_are_narrow_and_direct_tables_stay_closed(
    shared_world, probe, level
):
    """S2.2/S2.5: an address gets a share, never its space or raw tables."""
    alice, bob, guest, _, ids = shared_world
    made = await make(alice, ids["artifact"], email=guest.email.upper(), level=level)
    found = await read_named(guest, made["id"])
    assert found["source"] == "<p>2</p>" and found["level"] == level
    assert set(found) == {
        "share_id",
        "title",
        "description",
        "kind",
        "source",
        "version",
        "created_at",
        "level",
        "keeps_data",
    }
    assert await read_named(bob, made["id"]) is None
    assert await read_named(guest, uuid4()) is None
    async with probe.transaction():
        await arm_raw(probe, guest)
        for table in (
            "artifacts",
            "artifact_versions",
            "artifact_sources",
            "artifact_shares",
        ):
            assert await probe.fetchval(f"SELECT count(id) FROM {table}") == 0
        assert await probe.fetchval("SELECT count(*) FROM engrams") == 0


@pytest.mark.parametrize(
    "cause", ["stop", "expire", "block", "artifact", "space", "leave", "demote"]
)
async def test_links_and_named_shares_close_on_the_next_request(
    shared_world, seed, cause
):
    """S2.3/S2.4: former writers cannot keep reading their own links."""
    from reef.shares import stop_share

    alice, bob, guest, team, ids = shared_world
    link = await make(bob, ids["artifact"])
    named = await make(bob, ids["artifact"], email=guest.email)
    assert await read_link(link["token"])
    assert await read_named(guest, named["id"])
    if cause == "stop":
        async with app_role():
            for share in (link, named):
                assert await stop_share(caller_for(alice).principal, share["id"])
    elif cause == "expire":
        await seed.execute(
            "UPDATE artifact_shares SET expires_at=now()-interval '1 second'"
        )
    elif cause == "block":
        await seed.execute(
            "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", ids["artifact"]
        )
    elif cause == "artifact":
        await seed.execute("DELETE FROM artifacts WHERE id=$1", ids["artifact"])
    elif cause == "space":
        await seed.execute("DELETE FROM spaces WHERE id=$1", team.id)
    elif cause == "leave":
        await seed.execute(
            "DELETE FROM memberships WHERE person_id=$1 AND space_id=$2",
            bob.id,
            team.id,
        )
    else:
        await seed.execute(
            "UPDATE memberships SET role='viewer' WHERE person_id=$1 AND space_id=$2",
            bob.id,
            team.id,
        )
    assert await read_link(link["token"]) is None
    assert await read_named(guest, named["id"]) is None


async def test_fixed_and_latest_follow_only_their_covered_version(shared_world):
    """S2.6: fixed metadata stays fixed and latest has no history access."""
    from reef.artifacts import save_artifact

    alice, _, guest, _, ids = shared_world
    fixed = await make(alice, ids["artifact"], email=guest.email, version=1)
    latest = await make(alice, ids["artifact"], email=guest.email)
    fixed_link = await make(alice, ids["artifact"], version=1)
    latest_link = await make(alice, ids["artifact"])
    assert (await read_named(guest, fixed["id"]))["title"] == "Budget chart"
    assert (await read_named(guest, latest["id"]))["title"] == "Later title"
    async with app_role():
        await save_artifact(
            caller_for(alice).principal,
            "team",
            artifact=str(ids["artifact"]),
            expected_version=2,
            title="Third title",
            description="Third description",
            kind="html",
            source="<p>3</p>",
            message="New version",
            channel="web",
        )
    for row in (
        await read_named(guest, fixed["id"]),
        await read_link(fixed_link["token"]),
    ):
        assert (row["title"], row["description"], row["source"], row["version"]) == (
            "Budget chart",
            "Spending per month",
            "<p>1</p>",
            1,
        )
    for row in (
        await read_named(guest, latest["id"]),
        await read_link(latest_link["token"]),
    ):
        assert (row["title"], row["description"], row["source"], row["version"]) == (
            "Third title",
            "Third description",
            "<p>3</p>",
            3,
        )


async def test_operator_block_cannot_be_set_or_cleared_by_the_app(
    shared_world, probe, seed
):
    """Table-wide privileges must not bypass the operator-only column."""
    alice, _, _, team, ids = shared_world
    async with probe.transaction():
        await arm_raw(probe, alice)
        for sql, args in [
            (
                "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1",
                [ids["artifact"]],
            ),
            (
                "INSERT INTO artifacts (id,space_id,title,kind,description,shares_blocked_at) VALUES ($1,$2,'x','html','x',now())",
                [uuid4(), team.id],
            ),
        ]:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with probe.transaction():
                    await probe.execute(sql, *args)
    await seed.execute(
        "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", ids["artifact"]
    )
    async with probe.transaction():
        await arm_raw(probe, alice)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute(
                    "UPDATE artifacts SET shares_blocked_at=NULL WHERE id=$1",
                    ids["artifact"],
                )


async def test_a_recipients_assistant_gets_the_address_of_the_shared_page(
    shared_world, monkeypatch
):
    """Opening and changing a share both name a page the recipient can open."""
    from reef.config import get_settings
    from reef.methods.artifact_sharing import correct_shared, open_shared

    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    ref, address = (
        f"share:{share['id']}",
        f"https://reef.example/app/shared/{share['id']}",
    )
    async with app_role():
        found = await open_shared(caller_for(guest).principal, ref)
        changed = await correct_shared(
            caller_for(guest), ref, found["source"], "<b>new</b>", None
        )
    assert found["url"] == changed["url"] == address


@pytest.mark.parametrize("level", ["view", "comment", "edit"])
async def test_named_edit_requires_edit_and_keeps_history_private(
    shared_world, probe, seed, level
):
    """Only a live latest edit grant can append, with an expected version."""
    from reef.artifacts import ArtifactRefused
    from reef.shares import edit_shared

    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level=level)
    async with app_role():
        result = await edit_shared(
            caller_for(guest).principal,
            share["id"],
            expected_version=2,
            title="Edited",
            description="New chart",
            source="<b>🐟</b>  \r\n",
        )
    if level != "edit":
        assert result is None
        return
    assert result["version"] == 3 and result["source"] == "<b>🐟</b>  \r\n"
    row = await seed.fetchrow(
        "SELECT author_id, source FROM artifact_versions WHERE artifact_id=$1 AND number=3",
        ids["artifact"],
    )
    assert row["author_id"] == guest.id
    assert (
        await seed.fetchval("SELECT kind FROM artifacts WHERE id=$1", ids["artifact"])
        == "html"
    )
    async with app_role():
        with pytest.raises(ArtifactRefused, match="version_conflict"):
            await edit_shared(
                caller_for(guest).principal,
                share["id"],
                expected_version=2,
                title="Stale",
                description="Stale",
                source="stale",
            )
    async with probe.transaction():
        await arm_raw(probe, guest)
        assert (
            await probe.execute("DELETE FROM artifacts WHERE id=$1", ids["artifact"])
            == "DELETE 0"
        )
        assert (
            await probe.execute(
                "UPDATE artifacts SET space_id=$1 WHERE id=$2", uuid4(), ids["artifact"]
            )
            == "UPDATE 0"
        )
        assert (
            await probe.fetch(
                "SELECT * FROM artifact_versions WHERE artifact_id=$1", ids["artifact"]
            )
            == []
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute(
                    "INSERT INTO artifact_shares (id,artifact_id,created_by,recipient_email) VALUES ($1,$2,$3,'another@example.test')",
                    uuid4(),
                    ids["artifact"],
                    guest.id,
                )


@pytest.mark.parametrize("change", ["level", "version", "maker", "hash"])
async def test_share_constraints_and_column_grants_are_not_service_conventions(
    shared_world, probe, change
):
    """Raw app SQL cannot make writable links, fixed edits or forged grants."""
    alice, bob, guest, _, ids = shared_world
    values = {
        "email": None,
        "hash": "a" * 64,
        "level": "view",
        "version": None,
        "maker": alice.id,
    }
    if change == "level":
        values["level"] = "edit"
    elif change == "version":
        values.update(email=guest.email, hash=None, level="edit", version=1)
    elif change == "maker":
        values["maker"] = bob.id
    else:
        values["hash"] = "not-a-hash"
    async with probe.transaction():
        await arm_raw(probe, alice)
        with pytest.raises(
            (asyncpg.CheckViolationError, asyncpg.InsufficientPrivilegeError)
        ):
            async with probe.transaction():
                await probe.execute(
                    "INSERT INTO artifact_shares (id,artifact_id,recipient_email,token_hash,level,version,created_by) VALUES ($1,$2,$3,$4,$5,$6,$7)",
                    uuid4(),
                    ids["artifact"],
                    values["email"],
                    values["hash"],
                    values["level"],
                    values["version"],
                    values["maker"],
                )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.fetch("SELECT token_hash FROM artifact_shares")


async def test_existing_discovery_does_not_change_with_a_named_share(shared_world):
    """Shared grants cannot enter recall, search, load_index or catch_up."""
    from reef.methods import connector, find

    alice, _, guest, _, ids = shared_world
    caller = caller_for(guest)
    async with app_role():
        before = (
            await find.recall(caller, "look", "Later title"),
            await connector.search(caller, "look", "Later title"),
            await find.load_index(caller, "look"),
            await find.catch_up(caller, "look", since="2026-01-01T00:00:00"),
        )
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    assert await read_named(guest, share["id"])
    async with app_role():
        after = (
            await find.recall(caller, "look", "Later title"),
            await connector.search(caller, "look", "Later title"),
            await find.load_index(caller, "look"),
            await find.catch_up(caller, "look", since="2026-01-01T00:00:00"),
        )
    assert after[2].pop("shared_by_others") == 1
    assert before == after


async def test_account_erasure_removes_created_and_received_shares(
    shared_world, seed, graph
):
    """S2.9: a later account at that address starts with no earlier grant."""
    from reef.account import delete_account_rows

    alice, bob, guest, _, ids = shared_world
    link = await make(bob, ids["artifact"])
    received = await make(alice, ids["artifact"], email=bob.email)
    kept = await make(alice, ids["artifact"], email=guest.email)
    async with app_role():
        await delete_account_rows(caller_for(bob).principal)
    assert await read_link(link["token"]) is None
    assert await seed.fetchval("SELECT count(*) FROM artifact_shares") == 1
    later = await graph.person(bob.email, "Later Bob")
    assert await read_named(later, received["id"]) is None
    assert await read_named(guest, kept["id"])


async def test_export_contains_grants_but_never_tokens_or_hashes(shared_world):
    """S2.9: member exports include grants; recipient exports stay narrow."""
    from reef.export import build_full_dump, build_json_export

    alice, _, guest, _, ids = shared_world
    link = await make(alice, ids["artifact"])
    named = await make(alice, ids["artifact"], email=guest.email, version=1)
    async with app_role():
        export = await build_json_export(caller_for(alice).principal)
        dump = await build_full_dump(caller_for(alice).principal)
        received = json.loads(await build_json_export(caller_for(guest).principal))
    assert len(json.loads(export)["artifact_shares"]) == 2
    with ZipFile(BytesIO(dump)) as archive:
        assert len(json.loads(archive.read("data/artifact-shares.json"))) == 2
        all_bytes = b"".join(archive.read(name) for name in archive.namelist())
    for secret in (link["token"], hashlib.sha256(link["token"].encode()).hexdigest()):
        assert secret.encode() not in export + all_bytes
    [visible] = received["shared_artifacts"]
    assert visible == await read_named(guest, named["id"])


async def test_operator_block_covers_future_shares_and_can_be_undone(
    shared_world, seed, probe
):
    """An operator block cannot be bypassed by making a fresh share."""
    from block_artifact_shares import set_block

    from reef.shares import ShareRefused

    alice, _, _, _, ids = shared_world
    assert await set_block(seed, ids["artifact"], True)
    with pytest.raises(ShareRefused):
        await make(alice, ids["artifact"])
    assert await set_block(seed, ids["artifact"], False)
    link = await make(alice, ids["artifact"])
    with pytest.raises(PermissionError):
        await set_block(probe, ids["artifact"], True)
    assert await set_block(seed, ids["artifact"], True)
    assert await read_link(link["token"]) is None
    with pytest.raises(ShareRefused):
        await make(alice, ids["artifact"])
    assert await set_block(seed, ids["artifact"], False)
    assert await read_link(link["token"])


@pytest.mark.parametrize(
    "field, value",
    [
        ("title", "x" * 201),
        ("description", "x" * 2001),
        ("source", "x" * 100001),
        ("title", "\u2003\u00a0"),
        ("description", "\t\n"),
        ("source", "\x1c\x1f"),
    ],
)
async def test_database_edit_enforces_the_save_limits(
    shared_world, probe, field, value
):
    """The narrow SQL function cannot bypass the service's size or blank checks."""
    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    values = {"title": "OK", "description": "OK", "source": "OK"} | {field: value}
    async with probe.transaction():
        await arm_raw(probe, guest)
        with pytest.raises(asyncpg.RaiseError, match=f"artifact_{field}"):
            async with probe.transaction():
                await probe.fetch(
                    "SELECT * FROM reef_edit_shared_artifact($1,2,$2,$3,$4)",
                    UUID(share["id"]),
                    *values.values(),
                )


async def test_edit_waits_for_stop_and_cannot_write_after_it(shared_world, probe, seed):
    """Stopping and editing serialize on the same share row."""
    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    editor = await asyncpg.connect(probe_dsn())
    try:
        async with probe.transaction(), editor.transaction():
            await arm_raw(probe, alice)
            await arm_raw(editor, guest)
            await probe.execute(
                "UPDATE artifact_shares SET stopped_at=now() WHERE id=$1",
                UUID(share["id"]),
            )
            pending = asyncio.create_task(
                editor.fetch(
                    "SELECT * FROM reef_edit_shared_artifact($1,2,'Changed','Changed','Changed')",
                    UUID(share["id"]),
                )
            )
            await wait_for_a_lock(seed)
            # Commit the stop while the editor is waiting for its row lock.
            await probe.execute("COMMIT")
            assert await asyncio.wait_for(pending, 5) == []
        assert (
            await seed.fetchval(
                "SELECT version FROM artifacts WHERE id=$1", ids["artifact"]
            )
            == 2
        )
    finally:
        await editor.close()


async def test_wrong_recipient_cannot_lock_an_edit_grant(shared_world, probe):
    """A known share id does not let a stranger hold its write lock."""
    alice, bob, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    writer = await asyncpg.connect(probe_dsn())
    try:
        async with probe.transaction(), writer.transaction():
            await arm_raw(probe, bob)
            await arm_raw(writer, alice)
            assert (
                await probe.fetch(
                    "SELECT * FROM reef_edit_shared_artifact($1,2,'x','x','x')",
                    UUID(share["id"]),
                )
                == []
            )
            await writer.execute("SET LOCAL lock_timeout='200ms'")
            assert (
                await writer.execute(
                    "UPDATE artifact_shares SET stopped_at=now() WHERE id=$1",
                    UUID(share["id"]),
                )
                == "UPDATE 1"
            )
    finally:
        await writer.close()


async def test_private_copy_guard_applies_to_shared_edit(shared_world, seed):
    """A named edit cannot copy a personal engram without the share ceremony."""
    from reef.engrams import PrivateContentLeak
    from reef.shares import edit_shared

    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    await save_as(caller_for(guest), "personal", "house.md", f"# House\n\n{PRIVATE}")
    async with app_role():
        with pytest.raises(PrivateContentLeak):
            await edit_shared(
                caller_for(guest).principal,
                share["id"],
                expected_version=2,
                title="House",
                description="House",
                source=f"<p>{PRIVATE}</p>",
            )
    assert (
        await seed.fetchval(
            "SELECT version FROM artifacts WHERE id=$1", ids["artifact"]
        )
        == 2
    )


async def test_members_manage_shares_but_viewers_only_list(shared_world, graph, probe):
    """Any writer may stop a share; a viewer can only see safe management data."""
    from reef.access import ReadOnlyMembership
    from reef.shares import list_shares, stop_share

    alice, bob, guest, team, ids = shared_world
    await graph.add_membership(guest, team, "viewer", alias="team")
    share = await make(alice, ids["artifact"])
    async with app_role():
        rows = await list_shares(
            caller_for(guest).principal, "team", str(ids["artifact"])
        )
        assert len(rows) == 1 and "token_hash" not in rows[0] and "token" not in rows[0]
        assert not await stop_share(caller_for(guest).principal, share["id"])
    with pytest.raises(ReadOnlyMembership):
        await make(guest, ids["artifact"])
    async with app_role():
        assert await stop_share(caller_for(bob).principal, share["id"])
    async with probe.transaction():
        await arm_raw(probe, alice)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute(
                    "UPDATE artifact_shares SET stopped_at=NULL WHERE id=$1",
                    UUID(share["id"]),
                )


async def test_verified_address_is_read_from_database_each_time(shared_world, seed):
    """A stale principal address cannot keep reading after the verified one changes."""
    from reef.shares import shared_with

    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email)
    assert await read_named(guest, share["id"])
    await seed.execute(
        "UPDATE persons SET email='changed@example.test' WHERE id=$1", guest.id
    )
    assert await read_named(guest, share["id"]) is None
    async with app_role():
        assert await shared_with(caller_for(guest).principal) == []


async def test_leaving_and_rejoining_does_not_revive_a_makers_link(
    shared_world, seed, graph
):
    """A former member cannot keep a secret link alive by later rejoining."""
    _, bob, _, team, ids = shared_world
    share = await make(bob, ids["artifact"])
    await seed.execute(
        "DELETE FROM memberships WHERE person_id=$1 AND space_id=$2", bob.id, team.id
    )
    assert await read_link(share["token"]) is None
    await graph.add_membership(bob, team, "member", alias="team")
    assert await read_link(share["token"]) is None


async def test_function_rights_and_search_path_are_closed(seed):
    """Only established app roles execute the narrow, fixed-path helpers."""
    names = [
        "reef_link_artifact",
        "reef_shared_artifact",
        "reef_shared_artifacts",
        "reef_edit_shared_artifact",
    ]
    rows = await seed.fetch(
        "SELECT p.oid, proname, prosecdef, proconfig, r.rolname FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner WHERE proname=ANY($1)",
        names,
    )
    assert len(rows) == len(names)
    for row in rows:
        assert row["prosecdef"] and row["rolname"] == "reef_authz"
        assert row["proconfig"] == ["search_path=pg_catalog, pg_temp"]
        assert await seed.fetchval(
            "SELECT has_function_privilege('reef_probe',$1::oid,'EXECUTE')", row["oid"]
        )
        assert not await seed.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_proc, LATERAL aclexplode(proacl) a WHERE oid=$1 AND a.grantee=0 AND privilege_type='EXECUTE')",
            row["oid"],
        )


def test_frozen_migration_contains_the_current_share_policy():
    """The migration must carry all current sharing rules as fixed SQL."""
    from reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000 import STATEMENTS
    from reef.share_schema import share_statements

    frozen = without_former_names(STATEMENTS)
    assert all(statement in frozen for statement in share_statements())
    listing = next(
        sql
        for sql in STATEMENTS
        if sql.startswith("CREATE OR REPLACE FUNCTION public.reef_shared_artifacts()")
    )
    assert "known_maker boolean" in listing


async def test_database_errors_do_not_expose_link_credentials(
    shared_world, monkeypatch, caplog, captured
):
    """Even a rejected insert returns and records no token or hash."""
    from reef.shares import ShareRefused

    alice, _, _, _, ids = shared_world
    token = "s" * 43
    digest = hashlib.sha256(token.encode()).hexdigest()
    monkeypatch.setattr("reef.shares.secrets.token_urlsafe", lambda _: token)
    with pytest.raises(ShareRefused) as refused:
        await make(alice, ids["artifact"], version=999)
    assert str(refused.value) == "share_unavailable"
    records = caplog.text + str([span.attributes for span in captured.spans])
    assert token not in records and digest not in records
