"""The invitation link: where it lands, and that it opens nothing by itself.

reef sends no mail, so an invitation reaches somebody only when the inviter
passes it on. The link they pass on is an ordinary app address. These tests
hold it to that: it lands an invited person in the space after sign-in, and
gives everybody else exactly what they had without it.
"""

import json
import time
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from conftest import _login

from reef.config import get_settings
from reef.invitations import invite_link, relay_instructions
from reef.server import mcp
from reef.web.oidc import (
    _b64,
    _seal_oauth,
    _sign,
    _unseal_oauth,
    safe_return_path,
)
from reef.web.routes_api import register_api_routes
from reef.web.routes_auth import register_auth_routes

CSRF = {"X-Reef-Csrf": "1"}
INVITED = "nora@example.com"


class SwitchableOIDC:
    """A fake OIDC upstream whose signed-in person a test can change."""

    def __init__(self) -> None:
        """Start with nobody signed in upstream."""
        self.claims: dict = {}

    def sign_in_as(self, email: str) -> None:
        """Make the next sign-in come back as ``email``, verified.

        :param email: the address the provider will vouch for
        """
        self.claims = {
            "sub": f"sub_{email}",
            "email": email,
            "email_verified": True,
        }

    async def exchange(self, code, verifier, redirect_uri):
        """Return a fixed access token.

        :param code: the authorization code, unused
        :param verifier: the PKCE verifier, unused
        :param redirect_uri: the callback redirect URI, unused
        :returns: the fake access token
        """
        return "fake-access-token"

    async def userinfo(self, access_token):
        """Return the claims of whoever is signed in upstream.

        :param access_token: the bearer token, unused
        :returns: the current claims
        """
        return self.claims


@pytest_asyncio.fixture
async def site(monkeypatch, graph, seed):
    """Stand up the auth and API routes against a fake OIDC upstream.

    :returns: the HTTP client and the fake upstream
    """
    monkeypatch.setattr(
        get_settings().auth, "workos_authkit_domain", "fake.authkit.app"
    )
    monkeypatch.setattr(get_settings().auth, "workos_client_id", "client_123")
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    monkeypatch.setattr(get_settings().door, "seats", 0)
    monkeypatch.setattr(get_settings().door, "until", "")
    await seed.execute("TRUNCATE open_door_admissions")
    fake = SwitchableOIDC()
    register_auth_routes(mcp, client_factory=lambda: fake)
    register_api_routes(mcp)
    transport = httpx.ASGITransport(app=mcp.http_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://reef.example"
    ) as client:
        yield client, fake


async def _invite_to_team(client, alice) -> dict:
    """Invite :data:`INVITED` into ``team`` as alice, then sign her out.

    :param client: the HTTP client
    :param alice: the owner of ``team``
    :returns: the invite's JSON answer
    """
    _login(client, alice)
    response = await client.post(
        "/api/spaces/team/invites", json={"email": INVITED}, headers=CSRF
    )
    assert response.status_code == 200
    client.cookies.clear()
    return response.json()


async def _open_link(client, fake, link: str, email: str) -> httpx.Response:
    """Open an invitation link signed out, and sign in as ``email``.

    Does what the browser does: the app finds no session, sends the person
    to the login route with the page they were on, and the provider sends
    them back to the callback.

    :param client: the HTTP client, holding no session
    :param fake: the fake upstream
    :param link: the invitation link as the inviter received it
    :param email: the address the person actually signs in with
    :returns: the callback's response
    """
    url = urlparse(link)
    space_id = url.path.rsplit("/", 1)[-1]
    assert (await client.get(f"/api/invited/{space_id}")).status_code == 401
    login = await client.get("/api/auth/login", params={"return_to": url.path})
    assert login.status_code == 302
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    fake.sign_in_as(email)
    return await client.get("/api/auth/callback", params={"code": "c", "state": state})


# --- What the inviter is handed --------------------------------------------


async def test_a_space_invite_answers_with_a_link_and_a_message(site, world):
    """The inviter gets something to pass on, naming the space by id only."""
    client, _ = site
    alice, _, team = world
    body = await _invite_to_team(client, alice)
    assert body["link"] == f"https://reef.example/app/invited/{team.id}"
    assert body["message"] == (
        "Alice invited you to the space team on reef. "
        f"Open this link and sign in with nora@example.com: {body['link']}"
    )
    assert body["link"] in body["next_step"]


async def test_a_reef_invite_answers_with_a_link_to_the_app_home(site, world):
    """An invitation to reef itself has no space to land in."""
    client, _ = site
    alice, _, _ = world
    _login(client, alice)
    response = await client.post("/api/invites", json={"email": INVITED}, headers=CSRF)
    body = response.json()
    assert body["link"] == "https://reef.example/app"
    assert body["message"] == (
        "Alice invited you to reef. "
        f"Open this link and sign in with nora@example.com: {body['link']}"
    )
    assert body["link"] in body["next_step"]


def test_without_a_site_address_there_is_no_link(monkeypatch):
    """A deployment that does not know its own address invents none."""
    monkeypatch.setattr(get_settings().web, "base_url", "")
    assert invite_link(uuid4()) == ""
    assert "sends no invitation email" in relay_instructions("")


async def test_the_link_carries_no_secret_and_no_address(site, world):
    """The link is the app's address and the space's id, and nothing else.

    No token, so there is nothing in it to steal; and no email address, so
    none reaches a request log or fills in a sign-in page.
    """
    client, _ = site
    alice, _, team = world
    body = await _invite_to_team(client, alice)
    assert body["link"] == invite_link(team.id)
    url = urlparse(body["link"])
    assert (url.query, url.fragment) == ("", "")
    assert "@" not in body["link"]
    # The address is in the words around the link, where it belongs.
    assert f"sign in with {INVITED}" in body["message"]


# --- Opening the link ------------------------------------------------------


async def test_the_invited_person_lands_in_the_space_after_signing_in(site, world):
    """Signed out, open the link, sign in: the space is there."""
    client, fake = site
    alice, _, team = world
    link = (await _invite_to_team(client, alice))["link"]

    callback = await _open_link(client, fake, link, INVITED)
    assert callback.status_code == 303
    assert callback.headers["location"] == f"/app/invited/{team.id}"
    assert "__Host-reef_session" in callback.cookies

    landed = await client.get(f"/api/invited/{team.id}")
    assert landed.json() == {"space": "team"}
    members = await client.get("/api/spaces/team/members")
    assert members.status_code == 200


async def test_a_member_with_another_address_gains_nothing(site, world, graph):
    """Somebody else's link, opened by a person reef knows, opens no space.

    The answer for the invitation's space is the same as for a space that
    does not exist, so the link confirms nothing either.
    """
    client, fake = site
    alice, _, team = world
    carol = await graph.person("carol@example.com", "Carol")
    await graph.personal_space(carol)
    link = (await _invite_to_team(client, alice))["link"]

    callback = await _open_link(client, fake, link, "carol@example.com")
    assert callback.status_code == 303

    refused = await client.get(f"/api/invited/{team.id}")
    nowhere = await client.get(f"/api/invited/{uuid4()}")
    assert refused.status_code == nowhere.status_code == 404
    assert refused.content == nowhere.content
    assert INVITED not in refused.text

    assert (await client.get("/api/spaces/team/members")).status_code == 404
    index = (await client.get("/api/index")).json()
    assert "team" not in {space["alias"] for space in index["spaces"]}


async def test_a_stranger_with_another_address_meets_the_usual_wall(site, world):
    """With the door shut, the link changes nothing for an uninvited address.

    The page names the address they signed in with, never the invited one.
    """
    client, fake = site
    alice, _, team = world
    link = (await _invite_to_team(client, alice))["link"]

    callback = await _open_link(client, fake, link, "stranger@example.com")
    assert callback.status_code == 403
    assert "stranger@example.com" in callback.text
    assert INVITED not in callback.text
    assert "__Host-reef_session" not in callback.cookies
    assert (await client.get(f"/api/invited/{team.id}")).status_code == 401


async def test_through_the_open_door_a_stranger_still_gets_no_space(
    monkeypatch, site, world
):
    """With open sign-up they may join reef as themselves, and only that."""
    client, fake = site
    alice, _, team = world
    link = (await _invite_to_team(client, alice))["link"]
    monkeypatch.setattr(get_settings().door, "cohort", "*")
    monkeypatch.setattr(get_settings().door, "per_hour", 500)
    monkeypatch.setattr(get_settings().door, "seats", 500)
    monkeypatch.setattr(get_settings().door, "until", "2099-01-01")

    callback = await _open_link(client, fake, link, "stranger@example.com")
    assert callback.status_code == 200
    assert INVITED not in callback.text
    joined = await client.post("/api/auth/join", headers=CSRF)
    assert joined.status_code == 200

    assert (await client.get(f"/api/invited/{team.id}")).status_code == 404
    assert (await client.get("/api/spaces/team/members")).status_code == 404


async def test_the_invited_person_gets_in_while_the_door_is_open(
    monkeypatch, site, world
):
    """Open sign-up does not get in the way of a real invitation."""
    client, fake = site
    alice, _, team = world
    link = (await _invite_to_team(client, alice))["link"]
    monkeypatch.setattr(get_settings().door, "cohort", "*")
    monkeypatch.setattr(get_settings().door, "per_hour", 500)
    monkeypatch.setattr(get_settings().door, "seats", 500)
    monkeypatch.setattr(get_settings().door, "until", "2099-01-01")

    callback = await _open_link(client, fake, link, INVITED)
    assert callback.headers["location"] == f"/app/invited/{team.id}"
    assert (await client.get(f"/api/invited/{team.id}")).json() == {"space": "team"}


async def test_a_malformed_space_id_is_simply_not_found(site, world):
    """The lookup takes an id from a link anybody can edit."""
    client, _ = site
    alice, _, _ = world
    _login(client, alice)
    response = await client.get("/api/invited/not-a-uuid")
    assert response.status_code == 404


# --- The return path: never another site -----------------------------------

SAFE_PATHS = [
    "/app",
    "/app/",
    "/app/invited/0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10",
    "/app/s/team",
    "/app/s/my%20space/engram/notes/a.md",
    "/app/s/team?tab=files",
    # Each of these looks like a way out and is not one: a browser reads
    # every one as a path segment on this origin, never as a host. An encoded
    # look-alike slash stays encoded, and a single dot goes nowhere.
    "/app/@evil",
    "/app/%E2%81%84evil",
    "/app/%EF%BC%8Fevil",
    "/app/%2e",
]


@pytest.mark.parametrize("path", SAFE_PATHS)
async def test_a_kept_path_is_a_redirect_on_this_origin(site, world, path):
    """End to end, every kept path leaves as a relative ``/app`` redirect."""
    client, fake = site
    login = await client.get("/api/auth/login", params={"return_to": path})
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    fake.sign_in_as("alice@x.com")
    callback = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    location = callback.headers["location"]
    assert location == path
    assert urlparse(location).netloc == ""
    assert httpx.URL("https://reef.example").join(location).host == "reef.example"


UNSAFE_PATHS = [
    None,
    "",
    "https://evil.example",
    "https://evil.example/app",
    "http:evil.example",
    "//evil.example",
    "//evil.example/app",
    "/\\evil.example",
    "\\\\evil.example",
    "/app//evil.example",
    "/app/\\evil.example",
    "/app\\@evil.example",
    "/app@evil.example",
    "/app.evil.example",
    "/apple",
    "/api/auth/logout",
    "/",
    "app",
    "/app/../api/export",
    "/app/%2e%2e/api/export",
    "/app/%2f%2fevil.example",
    "/app/%252f%252fevil.example",
    "/app/%5cevil.example",
    "/app/%255cevil.example",
    "/app/%0d%0aSet-Cookie:x=1",
    "/app/\r\nLocation: https://evil.example",
    "/app/s/team#https://evil.example",
    "/app?next=https://evil.example",
    "/app/ evil",
    "javascript:alert(1)",
    "/app/" + "a" * 600,
    "/app/%00",
    "/app/%09x",
    "/app/%25252f%25252f",
    "/app/%2525252f%2525252f",
    "/app/%25",
    "%25",
    "/app;x",
    "/app/\u2044evil",
    "/app/\uff0fevil",
]


@pytest.mark.parametrize("path", SAFE_PATHS)
def test_a_path_inside_the_app_is_kept(path):
    """Ordinary app addresses survive sign-in unchanged."""
    assert safe_return_path(path) == path


@pytest.mark.parametrize("path", UNSAFE_PATHS)
def test_anything_else_falls_back_to_the_app_home(path):
    """No absolute URL, ``//``, backslash or encoded variant gets through."""
    assert safe_return_path(path) == "/app"


@pytest.mark.parametrize("path", [p for p in UNSAFE_PATHS if p])
async def test_the_callback_never_redirects_off_the_app(site, world, path):
    """The same list, end to end: the redirect after sign-in stays home."""
    client, fake = site
    login = await client.get("/api/auth/login", params={"return_to": path})
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    fake.sign_in_as("alice@x.com")
    callback = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/app"


def test_a_return_path_forged_into_a_signed_cookie_is_still_checked():
    """The redirect does its own checking, whatever the cookie says."""
    token = _seal_oauth("s", "v", secret="k", return_to="https://evil.example")
    assert _unseal_oauth(token, secret="k") == ("s", "v", "/app")


def test_a_cookie_sealed_before_return_paths_existed_lands_at_home():
    """A sign-in already under way during a deploy must not break."""
    payload = json.dumps({"st": "s", "vf": "v", "exp": time.time() + 60}).encode()
    token = f"{_b64(payload)}.{_sign(payload, 'k')}"
    assert _unseal_oauth(token, secret="k") == ("s", "v", "/app")


# --- No sign-in hint -------------------------------------------------------


async def test_a_login_hint_in_the_query_is_ignored_and_not_forwarded(site):
    """The login route passes no address on to the provider, asked or not.

    A hint would put an email address in request logs and telemetry, and
    would let a link fill in somebody else's address on the sign-in page.
    """
    client, _ = site
    login = await client.get(
        "/api/auth/login",
        params={"login_hint": "nora@example.com", "return_to": "/app/s/team"},
    )
    assert login.status_code == 302
    assert "nora" not in login.headers["location"]
    query = parse_qs(urlparse(login.headers["location"]).query)
    assert set(query) == {
        "response_type",
        "client_id",
        "redirect_uri",
        "state",
        "code_challenge",
        "code_challenge_method",
        "scope",
    }


async def test_revoked_invitation_does_not_return_with_personal_signup(
    monkeypatch, site, world
):
    client, fake = site
    alice, _, team = world
    link = (await _invite_to_team(client, alice))["link"]
    _login(client, alice)
    removed = await client.delete(f"/api/spaces/team/members/{INVITED}", headers=CSRF)
    assert removed.status_code == 200
    client.cookies.clear()
    monkeypatch.setattr(get_settings().door, "cohort", "*")
    monkeypatch.setattr(get_settings().door, "per_hour", 1)
    monkeypatch.setattr(get_settings().door, "seats", 1)
    monkeypatch.setattr(get_settings().door, "until", "2099-01-01")
    callback = await _open_link(client, fake, link, INVITED)
    assert callback.status_code == 200
    joined = await client.post("/api/auth/join", headers=CSRF)
    assert joined.status_code == 200
    assert joined.json()["return_to"] == f"/app/invited/{team.id}"
    assert (await client.get(f"/api/invited/{team.id}")).status_code == 404
    assert (await client.get("/api/spaces/team/members")).status_code == 404
