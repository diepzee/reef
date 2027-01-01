"""Completed signups, real commits, and offline notification payloads."""

import asyncio

import asyncpg
import pytest
from test_open_door import _open, _walk_to_the_wall
from test_open_door import door as _door_fixture
from test_web_auth_routes import web as _web_fixture

from reef import signup_alerts
from reef.access import AccessDenied, Principal
from reef.auth import principal_from_claims
from reef.db import DB, retry_deadlock, transaction_scope
from reef.invitations import invite_to_reef
from reef.models import Person, TestAccount
from reef.spaces import invite
from reef.web import devices

door = _door_fixture
web = _web_fixture


@pytest.fixture(autouse=True)
def monitoring(monkeypatch, captured):
    """Enable only the new hook; captured never sends telemetry remotely."""
    monkeypatch.setattr(signup_alerts, "is_configured", lambda: True)
    return captured


def events(captured):
    """Return only completed signup records, excluding other instrumentation."""
    return [s for s in captured.spans if s.name == signup_alerts.EVENT]


def claims(email="new@example.test", subject="subject-new"):
    """Verified synthetic claims; never a production signup."""
    return {"email": email, "sub": subject, "email_verified": True}


async def test_invite_then_first_committed_binding_only(graph, monitoring):
    owner = await graph.person("owner@example.test", "Owner", subject="owner")
    await graph.shared_space("team", owner)
    principal = Principal(person_id=owner.id, email=owner.email)
    async with transaction_scope():
        await invite_to_reef(principal, "new@example.test")
    assert not events(monitoring)  # Pending allowlist entry is not a signup.

    async with transaction_scope():
        await principal_from_claims(claims())
        assert not events(monitoring)
    assert len(events(monitoring)) == 1
    async with transaction_scope():
        await principal_from_claims(claims())
        await invite(principal, "team", "new@example.test")
    assert len(events(monitoring)) == 1  # Login and membership are not new people.


@pytest.mark.parametrize("explicit", [False, True])
async def test_rolled_back_binding_is_not_a_signup(graph, monitoring, explicit):
    await graph.person("new@example.test", "New")
    if explicit:
        async with transaction_scope():
            await principal_from_claims(claims())
            await DB.current_transaction.get().rollback()
    else:
        with pytest.raises(RuntimeError, match="later operation"):
            async with transaction_scope():
                await principal_from_claims(claims())
                raise RuntimeError("later operation")
    assert not events(monitoring)
    async with transaction_scope():
        await principal_from_claims(claims())
    assert len(events(monitoring)) == 1


async def test_deadlock_retry_emits_only_committed_attempt(graph, monitoring):
    await graph.person("new@example.test", "New")
    attempts = 0

    async def operation():
        nonlocal attempts
        attempts += 1
        async with transaction_scope():
            await principal_from_claims(claims())
            if attempts == 1:
                raise asyncpg.DeadlockDetectedError("synthetic deadlock")

    await retry_deadlock(operation)
    assert attempts == 2
    assert len(events(monitoring)) == 1


async def test_two_close_signups_are_two_events(graph, monitoring):
    for n in range(2):
        await graph.person(f"new{n}@example.test", f"New {n}")
        async with transaction_scope():
            await principal_from_claims(claims(f"new{n}@example.test", f"sub-{n}"))
    assert len(events(monitoring)) == 2
    assert len({s.context.span_id for s in events(monitoring)}) == 2


async def test_racing_first_signins_emit_once(graph, monitoring):
    await graph.person("new@example.test", "New")

    async def login():
        try:
            async with transaction_scope():
                await principal_from_claims(claims())
        except AccessDenied:
            pass  # The existing atomic bind may refuse the losing request.

    await asyncio.gather(login(), login())
    assert len(events(monitoring)) == 1


async def test_flagged_test_account_is_excluded(graph, seed, monitoring):
    person = await graph.person("new@example.test", "New")
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES($1)", person.id)
    async with transaction_scope():
        await principal_from_claims(claims())
    assert not events(monitoring)


async def test_refused_identity_is_excluded(monitoring):
    with pytest.raises(AccessDenied):
        async with transaction_scope():
            await principal_from_claims(claims())
    assert not events(monitoring)


async def test_event_has_no_customer_fields(graph, monitoring):
    person = await graph.person("new@example.test", "Private display name")
    async with transaction_scope():
        await principal_from_claims(claims())
    [event] = events(monitoring)
    payload = repr(dict(event.attributes))
    for private in (
        person.email,
        str(person.id),
        "Private display name",
        "subject-new",
    ):
        assert private not in payload
    assert not event.events
    assert event.attributes["logfire.msg"] == signup_alerts.EVENT
    assert all(key.startswith(("logfire.", "code.")) for key in event.attributes)


async def test_missing_telemetry_skips_even_the_exclusion_query(
    graph, monitoring, monkeypatch
):
    await graph.person("new@example.test", "New")
    monkeypatch.setattr(signup_alerts, "is_configured", lambda: False)

    def forbidden():
        raise AssertionError("No notification query when telemetry is disabled")

    monkeypatch.setattr(TestAccount, "exists", forbidden)
    async with transaction_scope():
        await principal_from_claims(claims())
    assert not events(monitoring)


async def test_failed_exclusion_query_does_not_abort_signup(
    graph, monitoring, monkeypatch
):
    person = await graph.person("new@example.test", "New")

    class BrokenQuery:
        def where(self, _condition):
            return Person.raw("SELECT 1 / 0")

    monkeypatch.setattr(TestAccount, "exists", BrokenQuery)
    async with transaction_scope():
        await principal_from_claims(claims())
        assert await Person.exists().where(Person.id == person.id)
    assert not events(monitoring)
    assert any(s.name == "reef.signup.notification_skipped" for s in monitoring.spans)


async def test_export_failure_does_not_undo_signup(
    graph, seed, monitoring, monkeypatch
):
    person = await graph.person("new@example.test", "New")

    def fail():
        raise RuntimeError("export unavailable")

    monkeypatch.setattr(signup_alerts, "_record", fail)
    async with transaction_scope():
        await principal_from_claims(claims())
    assert (
        await seed.fetchval("SELECT subject FROM persons WHERE id=$1", person.id)
        == "subject-new"
    )


async def test_public_signup_and_repeated_post(door, monkeypatch, monitoring):
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)
    assert not events(monitoring)
    response = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 200
    assert len(events(monitoring)) == 1
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert len(events(monitoring)) == 1


async def test_public_signup_rolls_back_after_queued_event(
    door, monkeypatch, monitoring, seed
):
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)

    async def fail(*args):
        raise RuntimeError("device creation failed")

    monkeypatch.setattr(devices, "create_device", fail)
    with pytest.raises(RuntimeError, match="device creation failed"):
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert not events(monitoring)
    assert not await seed.fetchval(
        "SELECT count(*) FROM persons WHERE email='stranger@example.test'"
    )


async def test_public_refusal_does_not_notify(door, monkeypatch, monitoring):
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)
    from reef.config import get_settings

    monkeypatch.setattr(get_settings().door, "seats", 0)
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert not events(monitoring)


@pytest.mark.parametrize("fail_device", [False, True])
async def test_invited_browser_signup_waits_for_device_commit(
    web, monkeypatch, monitoring, seed, fail_device
):
    client, _, person = web
    if fail_device:

        async def fail(*args):
            raise RuntimeError("device creation failed")

        monkeypatch.setattr(devices, "create_device", fail)
        with pytest.raises(RuntimeError, match="device creation failed"):
            await _walk_to_the_wall(client)
        assert not events(monitoring)
        assert (
            await seed.fetchval("SELECT subject FROM persons WHERE id=$1", person.id)
            is None
        )
    else:
        assert (await _walk_to_the_wall(client)).status_code == 303
        assert len(events(monitoring)) == 1
        client.cookies.clear()  # A fresh browser repeats the provider login.
        assert (await _walk_to_the_wall(client)).status_code == 303
        assert len(events(monitoring)) == 1


async def test_existing_app_grants_allow_only_own_test_flag(graph, seed, probe):
    """The hook uses current production-equivalent grants, no new permission."""
    own = await graph.person("own@example.test", "Own")
    other = await graph.person("other@example.test", "Other")
    await seed.execute(
        "INSERT INTO test_accounts(person_id) VALUES($1), ($2)", own.id, other.id
    )
    async with probe.transaction():
        await probe.execute("SELECT set_config('app.person_id', $1, true)", str(own.id))
        rows = await probe.fetch("SELECT person_id FROM test_accounts")
        assert [row["person_id"] for row in rows] == [own.id]
