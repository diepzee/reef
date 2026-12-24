"""Sharing review regressions through production-equivalent database rights."""

# ruff: noqa: F811
import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import asyncpg
import pytest
from conftest import _login, caller_for
from fastmcp import Client
from test_artifact_shares import app_role, make, shared_world  # noqa: F401

from reef.config import get_settings
from reef.methods import MethodError
from reef.methods.artifact_sharing import share_artifact
from reef.shares import ShareRefused, shared_export, shared_with

CSRF = {"X-Reef-Csrf": "1"}


async def test_share_times_are_utc_on_http_mcp_and_export(
    api, shared_world, monkeypatch
):
    """Every date leaving the sharing boundary includes its UTC offset."""
    from reef import server
    from reef.shares import export_shares

    alice, _, guest, team, ids = shared_world
    _login(api, alice)
    end = datetime.now(UTC) + timedelta(days=1)
    async with app_role():
        response = await api.post(
            f"/api/artifacts/team/{ids['artifact']}/shares",
            headers=CSRF,
            json={"level": "view", "expires_at": end.isoformat()},
        )
        row = response.json()
        assert row["created_at"].endswith("+00:00")
        assert row["expires_at"].endswith("+00:00")
        token = row["url"].split("#")[1]
        public = (await api.post("/api/shared/link", json={"token": token})).json()
        assert public["created_at"].endswith("+00:00")
        exported = await export_shares(caller_for(alice).principal, [team.id])
        assert exported[0]["created_at"].endswith("+00:00")
        await api.delete(f"/api/shares/{row['id']}", headers=CSRF)
        listed = (await api.get(f"/api/artifacts/team/{ids['artifact']}/shares")).json()
        assert listed["shares"][0]["stopped_at"].endswith("+00:00")
    named = await make(alice, ids["artifact"], email=guest.email)

    async def principal():
        """Authenticate the recipient without broadening database rights."""
        return caller_for(guest).principal

    monkeypatch.setattr(server, "current_principal", principal)
    async with app_role(), Client(server.mcp) as client:
        [opened] = (
            await client.call_tool("open", {"refs": ["share:" + named["id"]]})
        ).data
    assert opened["created_at"].endswith("+00:00")


async def test_confirmation_names_fixed_title_and_future_versions(
    shared_world, monkeypatch
):
    """The question names exactly the version and title the grant will expose."""
    alice, _, _, _, ids = shared_world
    monkeypatch.setattr(get_settings().web, "session_secret", "s" * 64)
    args = {
        "space": "team",
        "artifact": str(ids["artifact"]),
        "version": 1,
        "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }
    async with app_role():
        fixed = await share_artifact(caller_for(alice), "share", **args)
        assert (
            "Budget chart" in fixed["effect"] and "Later title" not in fixed["effect"]
        )
        made = await share_artifact(
            caller_for(alice), "confirm", **args, confirm=fixed["token"]
        )
        assert made["expires_at"].endswith("+00:00")
        stopped = await share_artifact(
            caller_for(alice),
            "stop",
            space="team",
            artifact=str(ids["artifact"]),
            share=made["share_id"],
        )
        assert (
            "Budget chart" in stopped["effect"]
            and "Later title" not in stopped["effect"]
        )
        current = await share_artifact(
            caller_for(alice), "share", space="team", artifact=str(ids["artifact"])
        )
        assert "the current version and every later one" in current["effect"]


@pytest.mark.parametrize(
    "error_type",
    [
        asyncpg.UndefinedFunctionError,
        asyncpg.DeadlockDetectedError,
        asyncpg.InsufficientPrivilegeError,
    ],
)
async def test_unknown_database_faults_keep_their_class(monkeypatch, error_type):
    """An absent grant or deadlock is a server fault, never a share refusal."""
    from reef.models import ArtifactShare
    from reef.shares import _query

    async def broken(*args):
        """Raise a driver error containing text that must not be reported."""
        raise error_type("SECRET_TOKEN_FROM_DATABASE")

    monkeypatch.setattr(ArtifactShare, "raw", broken)
    with pytest.raises(error_type):
        await _query("INSERT INTO artifact_shares VALUES ({})", "secret")


async def test_database_fault_is_uniform_for_valid_tokens_and_private(
    api, shared_world, monkeypatch, caplog, captured
):
    """Existing and absent tokens see the same server fault without error text."""
    from reef.models import ArtifactShare
    from reef.web import public_shares, routes_shares

    alice, _, _, _, ids = shared_world
    made = await make(alice, ids["artifact"])
    failed = []

    async def broken(*args):
        """Emulate a driver fault containing credential data."""
        raise asyncpg.DeadlockDetectedError("PRIVATE_DRIVER_TEXT " + made["token"])

    def record(route, error):
        """Record only the route and exception class passed to the safe logger."""
        failed.append((route, type(error).__name__))

    monkeypatch.setattr(ArtifactShare, "raw", broken)
    for module in (public_shares, routes_shares):
        monkeypatch.setattr(module, "tool_failed", record)
    _login(api, alice)
    async with app_role():
        replies = [
            await api.post("/api/shared/link", json={"token": token})
            for token in (made["token"], "a" * 43)
        ]
        assert {(r.status_code, r.content) for r in replies} == {
            (503, b'{"error":"unavailable"}')
        }
        signed = await api.get("/api/shared")
        assert (
            signed.status_code == 500 and signed.content == b'{"error":"unavailable"}'
        )
    assert failed == [
        ("/api/shared/link", "DeadlockDetectedError"),
        ("/api/shared/link", "DeadlockDetectedError"),
        ("shares.listed", "DeadlockDetectedError"),
    ]
    records = caplog.text + str(
        [(s.name, s.attributes, s.events) for s in captured.spans]
    )
    assert "PRIVATE_DRIVER_TEXT" not in records and made["token"] not in records


async def test_web_list_is_source_free_capped_and_known_first(
    shared_world, graph, seed
):
    """A flood cannot load every source or crowd a known maker out of the web list."""
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.methods import find
    from reef.models import ArtifactShare

    alice, bob, guest, _, ids = shared_world
    await graph.shared_space("friends", bob, guest)
    known = await make(bob, ids["artifact"], email=guest.email, version=1)
    for size in (100, 100, 5):
        extra = uuid4()
        await seed.execute(
            "INSERT INTO artifacts (id,space_id,title,kind,description) VALUES ($1,$2,'Stranger title','html','Description')",
            extra,
            shared_world[3].id,
        )
        await seed.execute(
            "INSERT INTO artifact_versions (id,artifact_id,number,title,description,source) VALUES ($1,$2,1,'Stranger title','Description','Source')",
            uuid4(),
            extra,
        )
        await seed.execute(
            "INSERT INTO artifact_shares (artifact_id,recipient_email,created_by) SELECT $1,$2,$3 FROM generate_series(1,$4::integer)",
            extra,
            guest.email,
            alice.id,
            size,
        )
    async with app_role(), transaction_scope():
        await arm(caller_for(guest).principal)
        rows = await ArtifactShare.raw("SELECT * FROM reef_shared_artifacts()")
        assert len(rows) == 200 and rows[0]["share_id"] == UUID(known["id"])
        assert "source" not in rows[0] and rows[0]["known_maker"] is True
        assert not {"created_by", "space_id"} & rows[0].keys()
        wire = await shared_with(caller_for(guest).principal)
        assert all("known_maker" not in row and "source" not in row for row in wire)
        index = await find.load_index(caller_for(guest), "start")
        assert index["shared_with_you"] == [
            {"title": "Budget chart", "ref": "share:" + known["id"]}
        ]
        assert index["shared_by_others"] == 205
        exported = await shared_export(caller_for(guest).principal)
        assert len(exported) == 206 and all("source" in row for row in exported)
        assert all("known_maker" not in row for row in exported)


async def test_artifact_has_at_most_one_hundred_live_grants(
    shared_world, probe, api, monkeypatch
):
    """The next grant is refused in words until a live one is stopped."""
    from test_artifact_storage import arm_raw

    from reef.shares import stop_share

    alice, _, guest, _, ids = shared_world
    for _ in range(100):
        made = await make(alice, ids["artifact"], email=guest.email)
    with pytest.raises(ShareRefused) as refused:
        await make(alice, ids["artifact"], email=guest.email)
    assert refused.value.code == "share_limit"
    async with probe.transaction():
        await arm_raw(probe, alice)
        with pytest.raises(asyncpg.RaiseError, match="share_limit"):
            async with probe.transaction():
                await probe.execute(
                    "INSERT INTO artifact_shares (artifact_id,recipient_email,created_by) VALUES ($1,$2,$3)",
                    ids["artifact"],
                    guest.email,
                    alice.id,
                )
    monkeypatch.setattr(get_settings().web, "session_secret", "s" * 64)
    args = {"space": "team", "artifact": str(ids["artifact"]), "email": guest.email}
    async with app_role():
        staged = await share_artifact(caller_for(alice), "share", **args)
    with pytest.raises(MethodError, match="100 live shares"):
        async with app_role():
            await share_artifact(
                caller_for(alice), "yes", **args, confirm=staged["token"]
            )
    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    _login(api, alice)
    async with app_role():
        denied = await api.post(
            f"/api/artifacts/team/{ids['artifact']}/shares",
            headers=CSRF,
            json={"email": guest.email, "level": "view"},
        )
        assert (
            denied.status_code == 409 and "100 live shares" in denied.json()["message"]
        )
    async with app_role():
        assert await stop_share(caller_for(alice).principal, made["id"])
    assert await make(alice, ids["artifact"], email=guest.email)


async def test_concurrent_grants_cannot_cross_the_live_limit(shared_world, seed):
    """The database serializes two grants competing for the last free slot."""
    from conftest import probe_dsn
    from test_artifact_storage import arm_raw

    alice, _, guest, _, ids = shared_world
    await seed.execute(
        "INSERT INTO artifact_shares (artifact_id,recipient_email,created_by) SELECT $1,$2,$3 FROM generate_series(1,99)",
        ids["artifact"],
        guest.email,
        alice.id,
    )

    async def insert():
        """Try one direct insert as the production-equivalent role."""
        connection = await asyncpg.connect(probe_dsn())
        try:
            assert await connection.fetchval("SELECT current_user") == "reef_probe"
            async with connection.transaction():
                await arm_raw(connection, alice)
                await connection.execute(
                    "INSERT INTO artifact_shares (artifact_id,recipient_email,created_by) VALUES ($1,$2,$3)",
                    ids["artifact"],
                    guest.email,
                    alice.id,
                )
            return "made"
        except asyncpg.RaiseError as error:
            assert str(error) == "share_limit"
            return "full"
        finally:
            await connection.close()

    assert sorted(await asyncio.gather(insert(), insert())) == ["full", "made"]
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM artifact_shares WHERE artifact_id=$1", ids["artifact"]
        )
        == 100
    )


async def test_recipient_can_stop_only_their_own_named_share(api, shared_world):
    """Recipient removal uses CSRF, closes access and appears stopped to members."""
    alice, bob, guest, _, ids = shared_world
    mine = await make(alice, ids["artifact"], email=guest.email)
    other = await make(alice, ids["artifact"], email=bob.email)
    _login(api, guest)
    async with app_role():
        assert (await api.delete(f"/api/shared/{mine['id']}")).status_code == 403
        assert (
            await api.delete(f"/api/shared/{other['id']}", headers=CSRF)
        ).status_code == 404
        assert (
            await api.delete(f"/api/shared/{uuid4()}", headers=CSRF)
        ).status_code == 404
        assert (
            await api.delete(f"/api/shared/{mine['id']}", headers=CSRF)
        ).status_code == 204
        assert (await api.get(f"/api/shared/{mine['id']}")).status_code == 404
    _login(api, alice)
    async with app_role():
        rows = (await api.get(f"/api/artifacts/team/{ids['artifact']}/shares")).json()[
            "shares"
        ]
    assert next(row for row in rows if row["id"] == mine["id"])["stopped_at"]


@pytest.mark.parametrize("level", ["view", "comment"])
async def test_sql_edit_itself_refuses_non_edit_grants(
    shared_world, probe, seed, level
):
    """Direct SQL under the app role cannot bypass the grant's edit check."""
    from test_artifact_storage import arm_raw

    alice, _, guest, _, ids = shared_world
    made = await make(alice, ids["artifact"], email=guest.email, level=level)
    async with probe.transaction():
        await arm_raw(probe, guest)
        assert (
            await probe.fetch(
                "SELECT * FROM reef_edit_shared_artifact($1,2,'Changed','Changed','Changed')",
                UUID(made["id"]),
            )
            == []
        )
    assert (
        await seed.fetchval(
            "SELECT version FROM artifacts WHERE id=$1", ids["artifact"]
        )
        == 2
    )
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM artifact_versions WHERE artifact_id=$1",
            ids["artifact"],
        )
        == 2
    )


async def test_recipient_removal_survives_an_operator_unblock(api, shared_world, seed):
    """Removing an owned grant works while blocked and cannot revive on unblock."""
    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email)
    await seed.execute(
        "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", ids["artifact"]
    )
    _login(api, guest)
    async with app_role():
        assert (
            await api.delete(f"/api/shared/{share['id']}", headers=CSRF)
        ).status_code == 204
    await seed.execute(
        "UPDATE artifacts SET shares_blocked_at=NULL WHERE id=$1", ids["artifact"]
    )
    async with app_role():
        assert (await api.get(f"/api/shared/{share['id']}")).status_code == 404
