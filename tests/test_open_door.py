"""The launch exception: a door that admits strangers, and closes itself."""

import asyncio
from datetime import date
from urllib.parse import parse_qs, urlparse

import asyncpg
import httpx
import pytest
import pytest_asyncio
from conftest import seed_dsn
from test_web_auth_routes import FakeOIDC

from reef.config import get_settings
from reef.opendoor import admit, door_policy
from reef.server import mcp
from reef.web.routes_auth import register_auth_routes


def _env(monkeypatch, seats: str | None, until: str | None) -> None:
    """Set or clear the two settings the door reads.

    They are read through the settings, as ``REEF_OPEN_SEATS`` and
    ``REEF_OPEN_UNTIL`` would be. Set on the settings object, not in the
    environment: rebuilding the settings would drop what the fixtures set.

    :param monkeypatch: pytest's patcher
    :param seats: value for ``REEF_OPEN_SEATS``, or None to leave it unset
    :param until: value for ``REEF_OPEN_UNTIL``, or None to leave it unset
    """
    door = get_settings().door
    monkeypatch.setattr(door, "seats", int(seats) if seats is not None else 0)
    monkeypatch.setattr(door, "until", until if until is not None else "")
    monkeypatch.setattr(door, "cohort", "*")
    monkeypatch.setattr(door, "per_hour", 500)


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Drop the settings singleton around each test, so each starts clean.

    :yields: nothing; the cache is cleared before and after
    """
    from reef.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture(autouse=True)
async def _reset_admission_budget(seed):
    """The anonymous hourly ledger intentionally outlives deleted accounts."""
    await seed.execute("TRUNCATE open_door_admissions")


def test_door_is_closed_when_nothing_is_configured(monkeypatch):
    """An unconfigured deployment -- production today -- admits nobody."""
    _env(monkeypatch, None, None)
    assert door_policy().is_open is False


def test_door_is_closed_when_only_seats_are_set(monkeypatch):
    """Seats without a date is a door with no closing time, so it stays shut."""
    _env(monkeypatch, "500", None)
    policy = door_policy()
    assert policy.is_open is False
    assert "REEF_OPEN_UNTIL" in policy.reason


def test_door_is_closed_when_only_a_date_is_set(monkeypatch):
    """A date without seats is an unbounded door, so it stays shut."""
    _env(monkeypatch, None, "2026-08-27")
    policy = door_policy()
    assert policy.is_open is False
    assert "REEF_OPEN_SEATS" in policy.reason


def test_door_is_open_when_both_are_set_and_the_date_is_ahead(monkeypatch):
    """The launch configuration: seats to spend and a day to stop on."""
    _env(monkeypatch, "500", "2026-08-27")
    policy = door_policy(today=date(2026, 8, 20))
    assert policy.is_open is True
    assert policy.seats == 500


def test_door_is_open_on_the_closing_day_itself(monkeypatch):
    """``until`` is inclusive: the door closes when that day ends, not starts."""
    _env(monkeypatch, "500", "2026-08-27")
    assert door_policy(today=date(2026, 8, 27)).is_open is True


def test_door_closes_itself_the_day_after(monkeypatch):
    """The whole point of the date: nobody has to remember to flip it back."""
    _env(monkeypatch, "500", "2026-08-27")
    policy = door_policy(today=date(2026, 8, 28))
    assert policy.is_open is False
    assert "2026-08-27" in policy.reason


def test_zero_seats_closes_the_door(monkeypatch):
    """The off switch that does not need a redeploy to remove the date."""
    _env(monkeypatch, "0", "2026-08-27")
    assert door_policy(today=date(2026, 8, 20)).is_open is False


def test_an_unparseable_date_closes_the_door(monkeypatch):
    """A typo in the date must fail closed, and say so rather than admitting."""
    _env(monkeypatch, "500", "27-08-2026")
    policy = door_policy(today=date(2026, 8, 20))
    assert policy.is_open is False
    assert "27-08-2026" in policy.reason


# --- Admission, against the real database --------------------------------
#
# Real PostgreSQL rather than mocks, for the same reason the invite budget
# tests give: the seat ceiling is enforced inside a function, under a lock,
# and a mocked repository would let every assertion here pass while nothing
# was enforced in production.


def _open(monkeypatch, seats: int = 500) -> None:
    """Open the door with ``seats`` and a date comfortably ahead.

    :param monkeypatch: pytest's environment patcher
    :param seats: the ceiling to configure
    """
    _env(monkeypatch, str(seats), "2099-01-01")


async def _row(seed, email: str) -> dict | None:
    """Read a person row through the policy-free connection.

    :param seed: the seeding connection
    :param email: the address to look up
    :returns: the row, or None
    """
    return await seed.fetchrow(
        "SELECT id, email, subject, display_name, joined_open_door, "
        "invited_by_person_id FROM persons WHERE email = $1",
        email,
    )


async def test_an_admitted_stranger_lands_bound_and_flagged(monkeypatch, seed):
    """The launch path: no invitation anywhere, and they still get in."""
    _open(monkeypatch)
    identity = await admit("stranger@example.test", "sub-stranger", "Stranger")
    assert identity is not None
    assert identity.email == "stranger@example.test"

    row = await _row(seed, "stranger@example.test")
    assert row["subject"] == "sub-stranger"
    assert row["joined_open_door"] is True
    # Nobody invited them, and the flag is what stops that being read as
    # "founding person" by anything counting inviterless rows.
    assert row["invited_by_person_id"] is None


async def test_a_closed_door_admits_nobody_and_writes_nothing(monkeypatch, seed):
    """Production today. The refusal must not leave a half-made row behind."""
    _env(monkeypatch, None, None)
    assert await admit("stranger@example.test", "sub-stranger", "Stranger") is None
    assert await _row(seed, "stranger@example.test") is None


async def test_the_seat_ceiling_refuses_the_one_past_it(monkeypatch, seed):
    """The limit that holds while nobody is awake to enforce it."""
    _open(monkeypatch, seats=2)
    assert await admit("first@example.test", "sub-1", "First") is not None
    assert await admit("second@example.test", "sub-2", "Second") is not None

    assert await admit("third@example.test", "sub-3", "Third") is None
    assert await _row(seed, "third@example.test") is None


async def test_a_genuine_invitation_is_bound_without_spending_a_seat(
    monkeypatch, seed, household
):
    """The race between being invited for real and clicking the button.

    Somebody invited between the OIDC callback and the click already has an
    unbound row. Binding it is right; charging them a launch seat is not,
    because the seat ceiling exists to bound *strangers*.
    """
    _open(monkeypatch, seats=1)
    await seed.execute(
        "INSERT INTO persons (id, email, display_name, invited_by_person_id) "
        "VALUES (gen_random_uuid(), 'invited@example.test', 'Invited', $1)",
        household["wouter"].id,
    )

    identity = await admit("invited@example.test", "sub-invited", "Invited")
    assert identity is not None
    row = await _row(seed, "invited@example.test")
    assert row["subject"] == "sub-invited"
    # Not flagged, so it does not count against the ceiling...
    assert row["joined_open_door"] is False
    assert row["invited_by_person_id"] == household["wouter"].id
    # ...which the single remaining seat proves is still there to spend.
    assert await admit("stranger@example.test", "sub-stranger", "Stranger") is not None


async def test_an_already_bound_address_is_refused_rather_than_rebound(
    monkeypatch, seed, household
):
    """A live account must never be handed to whoever signs in with its address.

    ``reef_person_bind`` matches only unbound rows for this reason; the open
    door needs the same rule, or it becomes an account-takeover route for
    anyone who can prove control of an address a member already uses.
    """
    _open(monkeypatch)
    await seed.execute(
        "UPDATE persons SET subject = 'sub-real' WHERE email = $1",
        household["wouter"].email,
    )
    assert await admit(household["wouter"].email, "sub-attacker", "Not Wouter") is None
    row = await _row(seed, household["wouter"].email)
    assert row["subject"] == "sub-real"


async def test_concurrent_admissions_cannot_oversell_the_last_seat(monkeypatch, seed):
    """Why the count and the insert are one statement under a lock.

    Two admissions racing on the final seat both see it free if the ceiling
    is checked in Python and the insert follows -- the same check-then-act
    the invite budget documents. Run on two connections, because an advisory
    transaction lock serialises nothing when both callers share one.
    """
    _open(monkeypatch, seats=1)
    call = ("SELECT * FROM reef_open_door_admit($1, $2, $3, 1, 500)",)

    async def attempt(nth: int) -> bool:
        """Admit on a connection of its own.

        :param nth: distinguishes the two racers' addresses
        :returns: whether this attempt got the seat
        """
        connection = await asyncpg.connect(seed_dsn())
        try:
            async with connection.transaction():
                rows = await connection.fetch(
                    call[0], f"racer{nth}@example.test", f"sub-{nth}", f"Racer {nth}"
                )
            return bool(rows)
        finally:
            await connection.close()

    got = await asyncio.gather(attempt(1), attempt(2))
    assert sorted(got) == [False, True]

    seated = await seed.fetchval("SELECT count(*) FROM persons WHERE joined_open_door")
    assert seated == 1


# --- The wall, and the button on it --------------------------------------


@pytest_asyncio.fixture
async def door(monkeypatch, graph):
    """Wire the auth routes to a fake OIDC upstream returning a stranger.

    :returns: the HTTP client and the fake OIDC client
    """
    monkeypatch.setattr(
        get_settings().auth, "workos_authkit_domain", "fake.authkit.app"
    )
    monkeypatch.setattr(get_settings().auth, "workos_client_id", "client_123")
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    fake = FakeOIDC(
        {
            "sub": "sub_stranger",
            "email": "stranger@example.test",
            "email_verified": True,
            "name": "A Stranger",
        }
    )
    register_auth_routes(mcp, client_factory=lambda: fake)
    transport = httpx.ASGITransport(app=mcp.http_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://reef.example"
    ) as client:
        yield client, fake


async def _walk_to_the_wall(client, return_to="/app") -> httpx.Response:
    """Complete a login and callback for an uninvited address.

    :param client: the HTTP client
    :returns: the callback's response
    """
    login = await client.get("/api/auth/login", params={"return_to": return_to})
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    return await client.get("/api/auth/callback", params={"code": "c", "state": state})


async def test_a_closed_door_still_shows_the_invite_only_wall(monkeypatch, door):
    """The behaviour every deployment has today must be exactly preserved."""
    client, _ = door
    _env(monkeypatch, None, None)
    response = await _walk_to_the_wall(client)
    assert response.status_code == 403
    assert "stranger@example.test" in response.text
    assert "__Host-reef_join" not in response.cookies


@pytest.mark.parametrize("secure", [True, False])
async def test_an_open_door_offers_the_button_instead_of_the_wall(
    monkeypatch, door, secure
):
    """The launch path: the dead end becomes a way in."""
    client, _ = door
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().dev, "insecure", not secure)
    response = await _walk_to_the_wall(client)
    assert response.status_code == 200
    assert "/api/auth/join" in response.text
    # The claims have to survive the click, and this cookie is the only
    # place they can: the person has no session yet, by definition.
    name = "__Host-reef_join" if secure else "reef_join"
    assert name in response.cookies
    header = next(
        header
        for header in response.headers.get_list("set-cookie")
        if header.startswith(name + "=")
    )
    assert ("Secure" in header) is secure
    assert "Path=/" in header and "Domain=" not in header


async def test_the_button_admits_and_opens_a_session(monkeypatch, door, seed):
    """Pressing it produces an account, a personal space, and a session."""
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)

    response = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "__Host-reef_session" in response.cookies
    for name in ("reef_join", "__Host-reef_join"):
        assert any(
            header.startswith(name + "=") and "Max-Age=0" in header
            for header in response.headers.get_list("set-cookie")
        )

    row = await _row(seed, "stranger@example.test")
    assert row["joined_open_door"] is True
    spaces = await seed.fetchval(
        "SELECT count(*) FROM spaces WHERE owner_person_id = $1 AND kind = 'personal'",
        row["id"],
    )
    assert spaces == 1


async def test_the_button_needs_the_csrf_header(monkeypatch, door, seed):
    """Same rule as every other mutation; no exception for being logged out."""
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)

    response = await client.post("/api/auth/join")
    assert response.status_code == 403
    assert await _row(seed, "stranger@example.test") is None


async def test_joining_without_the_sealed_claims_is_refused(monkeypatch, door, seed):
    """Posting straight at the route admits nobody: the claims are the proof."""
    client, _ = door
    _open(monkeypatch)
    response = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 403
    assert await _row(seed, "stranger@example.test") is None


async def test_tampered_claims_are_refused(monkeypatch, door, seed):
    """The cookie is signed, so an edited address must not become an account."""
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)
    client.cookies.clear()
    client.cookies.set(
        "__Host-reef_join", "eyJlbSI6ICJhZG1pbkBleGFtcGxlLnRlc3QifQ.forged"
    )

    response = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 403
    assert await _row(seed, "admin@example.test") is None


async def test_a_door_that_shuts_between_page_and_click_refuses(monkeypatch, door):
    """The seats can run out while somebody is reading the engram.

    The button is not authority to enter -- the ceiling is checked again when
    it is pressed, because that is the moment a seat is actually spent.
    """
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)
    _env(monkeypatch, None, None)

    response = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 403


async def test_a_member_cannot_forge_the_flag_the_ceiling_counts(probe, household):
    """The seat count must not be writable by the people it bounds.

    ``persons_self_update`` admits the whole of a person's own row, because
    row security cannot say *which column*. Left there, any member could set
    their own ``joined_open_door`` and burn launch seats on rows that never
    came through the door -- not an escalation, but the ceiling is the one
    number this whole design leans on, so it should not be writable by the
    population it limits.

    Through the probe, which neither owns the tables nor bypasses RLS: the
    suite's own role is the owner, and an owner ignores column grants
    entirely, so this same assertion would pass vacuously anywhere else.
    """
    person = household["wouter"]
    await probe.execute("SELECT set_config('app.person_id', $1, false)", str(person.id))
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await probe.execute(
                "UPDATE persons SET joined_open_door = true WHERE id = $1", person.id
            )
        # The columns a person legitimately rewrites on themselves still work,
        # or this narrowing would have broken the profile and logout paths.
        await probe.execute(
            "UPDATE persons SET display_name = 'Renamed' WHERE id = $1", person.id
        )
    finally:
        await probe.execute("SELECT set_config('app.person_id', '', false)")


@pytest.mark.parametrize("setting,value", [("cohort", ""), ("per_hour", 0)])
def test_missing_rollout_bounds_close_the_door(monkeypatch, setting, value):
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().door, setting, value)
    assert not door_policy().is_open


async def test_exact_email_cohort_rechecked_at_consent(monkeypatch, door, seed):
    client, _ = door
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().door, "cohort", "other@example.test")
    assert (await _walk_to_the_wall(client)).status_code == 403
    monkeypatch.setattr(get_settings().door, "cohort", " Stranger@Example.Test ")
    assert (await _walk_to_the_wall(client)).status_code == 200
    monkeypatch.setattr(get_settings().door, "cohort", "other@example.test")
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert await _row(seed, "stranger@example.test") is None


@pytest.mark.parametrize("verified", [None, False, "true", "false", 1, [], {}])
async def test_unknown_verification_never_seals_consent(
    monkeypatch, door, seed, verified
):
    client, fake = door
    _open(monkeypatch)
    fake.claims["email_verified"] = verified
    response = await _walk_to_the_wall(client)
    assert response.status_code == 403
    assert not client.cookies.get("__Host-reef_join")
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert await _row(seed, "stranger@example.test") is None


@pytest.mark.parametrize(
    "claim,value",
    [
        ("email", []),
        ("email", 42),
        ("email", "no-address"),
        ("email", " x@example.test"),
        ("sub", []),
        ("sub", {}),
        ("sub", 42),
        ("sub", " "),
        ("sub", "x" * 256),
    ],
)
async def test_malformed_identity_fails_safely(monkeypatch, door, claim, value):
    client, fake = door
    _open(monkeypatch)
    fake.claims[claim] = value
    response = await _walk_to_the_wall(client)
    assert response.status_code == 403
    assert not client.cookies.get("__Host-reef_join")


@pytest.mark.parametrize(
    "return_to",
    [
        "/app?entry=guide-pdf",
        "/app/invited/abc?entry=invitation",
        "/app/s/team?tab=files",
        "https://evil.example/app",
        "//evil.example",
        "/app/%252f%252fevil.example",
        "/app/../api",
    ],
)
async def test_join_preserves_only_validated_destination(monkeypatch, door, return_to):
    from reef.web.oidc import safe_return_path

    client, _ = door
    _open(monkeypatch)
    wall = await _walk_to_the_wall(client, return_to)
    assert wall.status_code == 200
    assert not client.cookies.get("__Host-reef_oauth")
    joined = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert joined.json()["return_to"] == safe_return_path(return_to)


async def test_cancel_discards_consent_without_creating_account(
    monkeypatch, door, seed
):
    client, _ = door
    _open(monkeypatch)
    await _walk_to_the_wall(client, "/app?entry=home")
    assert (await client.post("/api/auth/join/cancel")).status_code == 403
    assert client.cookies.get("__Host-reef_join")
    response = await client.post("/api/auth/join/cancel", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 200
    assert not client.cookies.get("__Host-reef_join")
    assert await _row(seed, "stranger@example.test") is None
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403


async def test_expired_consent_can_restart_at_original_destination(
    monkeypatch, door, seed
):
    from reef.web.oidc import seal_join

    client, _ = door
    _open(monkeypatch)
    path = "/app?entry=guide-pdf"
    wall = await _walk_to_the_wall(client, path)
    assert "return_to=%2Fapp%3Fentry%3Dguide-pdf" in wall.text
    client.cookies.clear()
    client.cookies.set(
        "__Host-reef_join",
        seal_join(
            "stranger@example.test",
            "sub_stranger",
            "Stranger",
            secret="test-secret",
            now=0,
            return_to=path,
        ),
    )
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert await _row(seed, "stranger@example.test") is None
    client.cookies.clear()
    assert (await _walk_to_the_wall(client, path)).status_code == 200
    assert (await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})).json()[
        "return_to"
    ] == path


async def test_spent_consent_cannot_reopen_revoked_sessions(monkeypatch, door, seed):
    client, _ = door
    _open(monkeypatch)
    path = "/app?entry=home"
    await _walk_to_the_wall(client, path)
    consent = client.cookies.get("__Host-reef_join")
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 200
    row = await _row(seed, "stranger@example.test")
    await seed.execute(
        "UPDATE persons SET session_epoch = session_epoch + 1 WHERE id = $1", row["id"]
    )
    client.cookies.clear()
    client.cookies.set("__Host-reef_join", consent)
    replay = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert replay.status_code == 403
    assert "__Host-reef_session" not in replay.cookies
    # Recovery from a lost response uses a fresh provider sign-in.
    client.cookies.clear()
    login = await _walk_to_the_wall(client, path)
    assert login.status_code == 303
    assert login.headers["location"] == path
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM persons WHERE email = 'stranger@example.test'"
        )
        == 1
    )
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM spaces WHERE owner_person_id = $1 AND kind = 'personal'",
            row["id"],
        )
        == 1
    )


async def test_hourly_cap_refuses_then_recovers_without_spending_another_seat(
    monkeypatch, seed
):
    _open(monkeypatch, seats=3)
    monkeypatch.setattr(get_settings().door, "per_hour", 1)
    first = await admit("first@example.test", "sub-first", "First")
    assert first is not None
    assert await admit("second@example.test", "sub-second", "Second") is None
    await seed.execute(
        "UPDATE open_door_admissions SET admitted_at = LOCALTIMESTAMP - interval '61 minutes'",
    )
    assert await admit("second@example.test", "sub-second", "Second") is not None


@pytest.mark.parametrize(
    "same_email,same_subject",
    [(False, False), (True, True), (False, True), (True, False)],
)
async def test_concurrent_hourly_admissions_and_identity_retries(
    seed, same_email, same_subject
):
    async def attempt(nth):
        connection = await asyncpg.connect(seed_dsn())
        try:
            return await connection.fetch(
                "SELECT * FROM reef_open_door_admit($1, $2, 'Racer', 10, $3)",
                f"racer{1 if same_email else nth}@example.test",
                f"sub-{1 if same_subject else nth}",
                10 if same_email or same_subject else 1,
            )
        finally:
            await connection.close()

    got = await asyncio.gather(attempt(1), attempt(2))
    assert sorted(bool(rows) for rows in got) == [False, True]
    assert (
        await seed.fetchval("SELECT count(*) FROM persons WHERE joined_open_door") == 1
    )


async def test_existing_subject_cannot_bind_a_second_invitation(
    monkeypatch, seed, household
):
    _open(monkeypatch)
    await seed.execute(
        "UPDATE persons SET subject = 'bound-sub' WHERE id = $1", household["wouter"].id
    )
    await seed.execute(
        "INSERT INTO persons (id, email, display_name) VALUES (gen_random_uuid(), 'second@example.test', 'Second')"
    )
    assert await admit("second@example.test", "bound-sub", "Second") is None
    assert (await _row(seed, "second@example.test"))["subject"] is None


async def test_signup_measurement_and_audit_record_one_admission(
    monkeypatch, door, seed
):
    from reef import audit

    client, _ = door
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)
    events = []
    monkeypatch.setattr(
        audit, "record", lambda action, **data: events.append((action, data))
    )
    await _walk_to_the_wall(client, "/app?entry=home")
    consent = client.cookies.get("__Host-reef_join")
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 200
    row = await _row(seed, "stranger@example.test")
    measured = await seed.fetch(
        "SELECT person_id, verified FROM onboarding WHERE person_id = $1", row["id"]
    )
    assert len(measured) == 1 and measured[0]["verified"] is not None
    assert [event for event in events if event[0] == audit.OPEN_DOOR_ADMITTED] == [
        (audit.OPEN_DOOR_ADMITTED, {"actor": row["id"]})
    ]
    client.cookies.clear()
    client.cookies.set("__Host-reef_join", consent)
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert len([event for event in events if event[0] == audit.OPEN_DOOR_ADMITTED]) == 1


async def test_hourly_limit_also_applies_at_join(monkeypatch, door, seed):
    client, _ = door
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().door, "per_hour", 1)
    await _walk_to_the_wall(client)
    assert await admit("other@example.test", "sub_other", "Other") is not None
    response = await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 403
    assert response.json()["error"] == "door_closed"
    assert "__Host-reef_session" not in response.cookies
    assert await _row(seed, "stranger@example.test") is None


async def test_second_login_discards_consent_for_previous_address(
    monkeypatch, door, seed
):
    client, fake = door
    _open(monkeypatch)
    await _walk_to_the_wall(client)
    fake.claims["email_verified"] = False
    login = await client.get("/api/auth/login")
    assert not client.cookies.get("__Host-reef_join")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    assert (
        await client.get("/api/auth/callback", params={"code": "c", "state": state})
    ).status_code == 403
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 403
    assert await _row(seed, "stranger@example.test") is None


async def test_failed_personal_creation_rolls_back_admission_and_can_retry(
    monkeypatch, door, seed
):
    from reef.web import routes_auth

    client, _ = door
    _open(monkeypatch, seats=1)
    await _walk_to_the_wall(client)
    create = routes_auth.ensure_personal_space

    async def fail(*args):
        raise RuntimeError("synthetic creation failure")

    monkeypatch.setattr(routes_auth, "ensure_personal_space", fail)
    with pytest.raises(RuntimeError, match="synthetic creation failure"):
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    assert await _row(seed, "stranger@example.test") is None
    monkeypatch.setattr(routes_auth, "ensure_personal_space", create)
    assert (
        await client.post("/api/auth/join", headers={"X-Reef-Csrf": "1"})
    ).status_code == 200


async def test_deleting_an_account_does_not_reset_hourly_admission(monkeypatch, seed):
    _open(monkeypatch, seats=1)
    monkeypatch.setattr(get_settings().door, "per_hour", 1)
    first = await admit("first@example.test", "first", "First")
    assert first is not None
    await seed.execute("DELETE FROM persons WHERE id = $1", first.person_id)
    assert await admit("first@example.test", "first", "First") is None
    assert await seed.fetchval("SELECT count(*) FROM open_door_admissions") == 1


async def test_members_cannot_read_or_reset_admission_budget(probe):
    for query in (
        "SELECT * FROM open_door_admissions",
        "DELETE FROM open_door_admissions",
    ):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await probe.fetch(query)
