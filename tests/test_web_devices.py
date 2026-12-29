"""Remembered browsers: real API, stored expiry, isolation and revocation."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from conftest import _login

from reef.web.session import REMEMBERED_TTL_SECONDS, SESSION_TTL_SECONDS, seal, unseal

CSRF = {"x-reef-csrf": "1"}


def use_cookie(api, cookie):
    """Switch browser jars without leaving a preferred host cookie behind."""
    api.cookies.clear()
    api.cookies.set("__Host-reef_session", cookie)


async def browser(api, person, user_agent="Mozilla/5.0 (iPhone) Safari/605.1"):
    """Sign in an independent browser, returning its row and cookie."""
    _login(api, person)
    response = await api.get("/api/me/devices", headers={"user-agent": user_agent})
    assert response.status_code == 200
    current = next(d for d in response.json()["devices"] if d["current"])
    return current, response.cookies["__Host-reef_session"]


async def test_remember_is_opt_in_and_cookie_survives_reopen(api, world):
    """Only an explicit choice extends persistence, carried by HttpOnly cookie."""
    row, cookie = await browser(api, world[0])
    assert row["remembered"] is False
    assert row["label"] == "Safari on iPhone"
    response = await api.patch(
        "/api/me/devices/current", json={"remembered": True}, headers=CSRF
    )
    assert response.status_code == 200
    header = response.headers["set-cookie"]
    assert f"Max-Age={REMEMBERED_TTL_SECONDS}" in header
    assert "HttpOnly" in header and "Secure" in header and "SameSite=lax" in header
    remembered_cookie = response.cookies["__Host-reef_session"]
    use_cookie(api, remembered_cookie)
    devices = (await api.get("/api/me/devices")).json()["devices"]
    assert len(devices) == 1 and devices[0]["remembered"]
    assert (
        unseal(cookie, secret="test-secret").issued_at
        == unseal(remembered_cookie, secret="test-secret").issued_at
    )


async def test_revoke_one_browser_leaves_another_signed_in(api, world):
    """Revocation ends the selected device, not another device of its owner."""
    phone, phone_cookie = await browser(api, world[0])
    _laptop, laptop_cookie = await browser(api, world[0], "Firefox Windows")
    response = await api.delete(f"/api/me/devices/{phone['id']}", headers=CSRF)
    assert response.status_code == 200 and not response.json()["signed_out"]
    use_cookie(api, phone_cookie)
    assert (await api.get("/api/me")).status_code == 401
    assert (await api.post("/api/spaces", json={}, headers=CSRF)).status_code == 401
    use_cookie(api, laptop_cookie)
    assert (await api.get("/api/me")).status_code == 200


async def test_legacy_cookie_cannot_recreate_revoked_device(api, world):
    """An old pre-migration cookie maps to the revoked row on every use."""
    _login(api, world[0])
    legacy = api.cookies["reef_session"]
    row = (await api.get("/api/me/devices")).json()["devices"][0]
    assert (await api.delete(f"/api/me/devices/{row['id']}", headers=CSRF)).json()[
        "signed_out"
    ]
    for _ in range(2):
        use_cookie(api, legacy)
        assert (await api.get("/api/me")).status_code == 401


async def test_logout_is_per_browser(api, world):
    """The account menu logs out here, including copies, leaving other devices."""
    _, phone_cookie = await browser(api, world[0])
    _, laptop_cookie = await browser(api, world[0])
    assert (await api.post("/api/auth/logout", headers=CSRF)).status_code == 200
    use_cookie(api, laptop_cookie)
    assert (await api.get("/api/me")).status_code == 401
    use_cookie(api, phone_cookie)
    assert (await api.get("/api/me")).status_code == 200


async def test_sign_out_everywhere_includes_unseen_legacy_cookies(api, world):
    """Global sign-out covers old cookies that have no stored row yet."""
    legacy = seal(world[0].id, world[0].email, secret="test-secret")
    _, phone_cookie = await browser(api, world[0])
    _, laptop_cookie = await browser(api, world[0])
    response = await api.delete("/api/me/devices", headers=CSRF)
    assert response.json()["signed_out"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    for cookie in (legacy, phone_cookie, laptop_cookie):
        use_cookie(api, cookie)
        assert (await api.get("/api/me")).status_code == 401


async def test_foreign_devices_are_neither_listed_nor_revoked(api, world):
    """Even a known ID grants no control over another person's session."""
    alice, alice_cookie = await browser(api, world[0])
    bob, _ = await browser(api, world[1])
    response = await api.get("/api/me/devices")
    assert [d["id"] for d in response.json()["devices"]] == [bob["id"]]
    assert (
        await api.delete(f"/api/me/devices/{alice['id']}", headers=CSRF)
    ).status_code == 200
    use_cookie(api, alice_cookie)
    assert (await api.get("/api/me")).status_code == 200


async def test_mutations_require_csrf_and_validate_input(api, world):
    """Consent and revocation cannot be invoked by a cross-origin form."""
    row, _ = await browser(api, world[0])
    assert (
        await api.patch("/api/me/devices/current", json={"remembered": True})
    ).status_code == 403
    assert (await api.delete(f"/api/me/devices/{row['id']}")).status_code == 403
    assert (await api.delete("/api/me/devices")).status_code == 403
    for payload in ({"remembered": "true"}, [], {"remembered": 1}, {}):
        assert (
            await api.patch("/api/me/devices/current", json=payload, headers=CSRF)
        ).status_code == 400


@pytest.mark.parametrize(
    "remembered, column, days",
    [
        (False, "last_seen_at", 8),
        (False, "created_at", 31),
        (True, "last_seen_at", 91),
        (True, "created_at", 366),
    ],
)
async def test_server_expiry_cannot_be_extended_by_cookie(
    api, world, seed, remembered, column, days
):
    """A still-valid signed cookie cannot revive an expired stored session."""
    row, cookie = await browser(api, world[0])
    if remembered:
        response = await api.patch(
            "/api/me/devices/current", json={"remembered": True}, headers=CSRF
        )
        cookie = response.cookies["__Host-reef_session"]
    await seed.execute(
        f"UPDATE browser_sessions SET {column} = CURRENT_TIMESTAMP - $1::interval WHERE id=$2",
        timedelta(days=days),
        UUID(row["id"]),
    )
    use_cookie(api, cookie)
    assert (await api.get("/api/me")).status_code == 401


async def test_remembered_session_works_after_ordinary_limit(api, world, seed):
    """Remembered sign-ins remain usable past day 30 and keep their start."""
    row, _ = await browser(api, world[0])
    response = await api.patch(
        "/api/me/devices/current", json={"remembered": True}, headers=CSRF
    )
    session = unseal(response.cookies["__Host-reef_session"], secret="test-secret")
    started = session.issued_at - 60 * 86400
    await seed.execute(
        "UPDATE browser_sessions SET created_at=created_at - interval '60 days' WHERE id=$1",
        UUID(row["id"]),
    )
    cookie = seal(
        world[0].id,
        world[0].email,
        secret="test-secret",
        issued_at=started,
        device_id=session.device_id,
    )
    use_cookie(api, cookie)
    response = await api.get("/api/me")
    assert response.status_code == 200
    assert (
        unseal(response.cookies["__Host-reef_session"], secret="test-secret").issued_at
        == started
    )
    # Switching back after the ordinary ceiling signs this browser out.
    response = await api.patch(
        "/api/me/devices/current", json={"remembered": False}, headers=CSRF
    )
    assert response.json()["signed_out"]
    use_cookie(api, cookie)
    assert (await api.get("/api/me")).status_code == 401


async def test_disabling_remember_shortens_old_cookies_too(api, world, seed):
    """A saved long-lived cookie obeys the shorter server-side preference."""
    row, _ = await browser(api, world[0])
    response = await api.patch(
        "/api/me/devices/current", json={"remembered": True}, headers=CSRF
    )
    old = response.cookies["__Host-reef_session"]
    response = await api.patch(
        "/api/me/devices/current", json={"remembered": False}, headers=CSRF
    )
    assert f"Max-Age={SESSION_TTL_SECONDS}" in response.headers["set-cookie"]
    await seed.execute(
        "UPDATE browser_sessions SET last_seen_at=last_seen_at - interval '8 days' WHERE id=$1",
        UUID(row["id"]),
    )
    use_cookie(api, old)
    assert (await api.get("/api/me")).status_code == 401


async def test_missing_stored_session_never_becomes_a_new_one(api, world):
    """A signed device ID must have a live matching row, not just a signature."""
    use_cookie(
        api, seal(world[0].id, world[0].email, secret="test-secret", device_id=uuid4())
    )
    assert (await api.get("/api/me")).status_code == 401


async def test_device_rows_are_owner_only_under_application_role(api, world, probe):
    """The real non-owner DB role cannot read, change or mint a foreign device."""
    import asyncpg

    row, _ = await browser(api, world[0])
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(world[1].id)
        )
        assert await probe.fetch("SELECT * FROM browser_sessions") == []
        assert (
            await probe.execute(
                "UPDATE browser_sessions SET remembered=true WHERE id=$1",
                UUID(row["id"]),
            )
            == "UPDATE 0"
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute(
                    "INSERT INTO browser_sessions (person_id, label) VALUES ($1, 'forged')",
                    world[0].id,
                )
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(world[0].id)
        )
        assert len(await probe.fetch("SELECT * FROM browser_sessions")) == 1


async def test_deleted_person_removes_browser_records(api, graph, seed):
    """Session metadata follows the account's existing cascade deletion."""
    person = await graph.person("no-spaces@example.test", "Test person")
    row, cookie = await browser(api, person)
    await seed.execute("DELETE FROM persons WHERE id=$1", person.id)
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM browser_sessions WHERE id=$1", UUID(row["id"])
        )
        == 0
    )
    use_cookie(api, cookie)
    assert (await api.get("/api/me")).status_code == 401


async def test_provider_logout_is_returned_for_current_device(api, world):
    """Self-revocation ends the provider browser session as normal logout does."""
    _login(api, world[0])
    use_cookie(
        api, seal(world[0].id, world[0].email, secret="test-secret", sid="ses_test")
    )
    row = (await api.get("/api/me/devices")).json()["devices"][0]
    result = (await api.delete(f"/api/me/devices/{row['id']}", headers=CSRF)).json()
    assert result["signed_out"]
    assert "session_id=ses_test" in result["logout_url"]


async def test_revoked_browser_cannot_silently_sign_in_again(api, world):
    """New clients stop on 401; cached clients cannot auto-login via the provider."""
    row, cookie = await browser(api, world[0])
    await api.delete(f"/api/me/devices/{row['id']}", headers=CSRF)
    use_cookie(api, cookie)
    denied = await api.get("/api/me")
    assert denied.status_code == 401
    assert denied.headers["x-reef-session-ended"] == "1"
    login = await api.get("/api/auth/login?return_to=/app/settings")
    assert login.status_code == 302
    assert login.headers["location"] == "/app/signed-out?return_to=%2Fapp%2Fsettings"


async def test_expired_cookie_also_stops_automatic_sign_in(api, world):
    """Expiry does not turn the revoked-cookie guard into an automatic login."""
    use_cookie(api, seal(world[0].id, world[0].email, secret="test-secret", now=1000))
    denied = await api.get("/api/me")
    assert denied.status_code == 401
    assert denied.headers["x-reef-session-ended"] == "1"
    assert (
        (await api.get("/api/auth/login"))
        .headers["location"]
        .startswith("/app/signed-out?")
    )
