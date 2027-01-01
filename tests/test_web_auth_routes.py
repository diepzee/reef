"""Auth route flow with a fake OIDC upstream."""

import base64
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import pytest_asyncio

from reef.config import get_settings
from reef.server import mcp
from reef.web import oidc
from reef.web.oidc import OIDCError
from reef.web.routes_auth import register_auth_routes
from reef.web.session import seal, unseal


def _jwt_with_sid(sid: str) -> str:
    """Assemble an unsigned JWT-shaped access token carrying ``sid``."""

    def seg(doc: dict) -> str:
        raw = json.dumps(doc, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{seg({'alg': 'RS256'})}.{seg({'sub': 'sub_1', 'sid': sid})}.fakesig"


class RaisingOIDC:
    """A fake OIDC client whose token exchange always fails upstream."""

    async def exchange(self, code, verifier, redirect_uri):
        """Raise, simulating a failed call to the token endpoint.

        :param code: the authorization code, unused
        :param verifier: the PKCE verifier, unused
        :param redirect_uri: the callback redirect URI, unused
        :raises OIDCError: always
        """
        raise OIDCError("token endpoint unreachable")

    async def userinfo(self, access_token):
        """Never reached; exchange always raises first.

        :param access_token: unused
        :raises OIDCError: always
        """
        raise OIDCError("unreachable")


class FakeOIDC:
    """A stand-in OIDC client that never calls the network."""

    def __init__(self, claims: dict, token: str = "fake-access-token"):
        """Store the claims userinfo should return.

        :param claims: the userinfo claims to hand back
        :param token: the access token exchange should return
        """
        self.claims = claims
        self.token = token
        self.exchanged: list[tuple[str, str, str]] = []

    async def exchange(self, code, verifier, redirect_uri):
        """Record the exchange call and return the configured token.

        :param code: the authorization code
        :param verifier: the PKCE verifier
        :param redirect_uri: the callback redirect URI
        :returns: the configured fake access token
        """
        self.exchanged.append((code, verifier, redirect_uri))
        return self.token

    async def userinfo(self, access_token):
        """Return the stored claims for the expected fake token.

        :param access_token: the bearer token from :meth:`exchange`
        :returns: the stored claims
        """
        assert access_token == self.token
        return self.claims


@pytest_asyncio.fixture
async def web(monkeypatch, graph):
    """Wire a fake OIDC client into the auth routes against a seeded member.

    :returns: a tuple of the HTTP client, the fake OIDC client, and the
        already-invited member person
    """
    monkeypatch.setattr(
        get_settings().auth, "workos_authkit_domain", "fake.authkit.app"
    )
    monkeypatch.setattr(get_settings().auth, "workos_client_id", "client_123")
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    person = await graph.person("member@example.com", "Member")
    fake = FakeOIDC(
        {"sub": "sub_1", "email": "member@example.com", "email_verified": True}
    )
    register_auth_routes(mcp, client_factory=lambda: fake)
    transport = httpx.ASGITransport(app=mcp.http_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://reef.example"
    ) as client:
        yield client, fake, person


async def test_login_redirects_to_authkit(web):
    """The login route redirects to AuthKit with PKCE and CSRF-state params."""
    client, _fake, _ = web
    response = await client.get("/api/auth/login")
    assert response.status_code == 302
    url = urlparse(response.headers["location"])
    assert url.hostname == "fake.authkit.app"
    query = parse_qs(url.query)
    assert query["client_id"] == ["client_123"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["https://reef.example/api/auth/callback"]
    assert "__Host-reef_oauth" in response.cookies


async def test_callback_binds_and_sets_session(web):
    """A matching callback exchanges the code and sets the session cookie."""
    client, fake, _person = web
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "code_abc", "state": state}
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/app"
    assert "__Host-reef_session" in response.cookies
    assert fake.exchanged[0][0] == "code_abc"


async def test_callback_rejects_bad_state(web):
    """A state mismatch is rejected before any exchange happens."""
    client, _, _ = web
    await client.get("/api/auth/login")
    response = await client.get(
        "/api/auth/callback", params={"code": "c", "state": "wrong"}
    )
    assert response.status_code == 400


async def test_callback_unknown_email_gets_403(web):
    """An email nobody invited is denied with a plain-language 403 page."""
    client, fake, _ = web
    fake.claims = {"sub": "sub_2", "email": "stranger@x.com", "email_verified": True}
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    assert response.status_code == 403
    # The page must name the address that was refused: people hold several
    # accounts, and "not invited" is useless without knowing which identity.
    assert "stranger@x.com" in response.text
    assert "invite" in response.text.lower()


async def test_denied_page_escapes_the_address_it_reflects(web):
    """A hostile address must not become markup in the denied page.

    The value comes from verified OIDC claims, so this is defence in depth
    rather than a known hole — but reflecting an identity string into a page
    is not somewhere to reason about whether escaping is needed.
    """
    client, fake, _ = web
    hostile = "<script>alert(1)</script>@x.com"
    fake.claims = {"sub": "sub_x", "email": hostile, "email_verified": True}
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    assert response.status_code == 403
    assert "<script>" not in response.text
    assert "&lt;script&gt;" in response.text


async def test_login_sets_secure_oauth_cookie_by_default(web):
    """The OAuth cookie is Secure by default, tied to the deploy mode.

    Regression test: this used to derive ``secure`` from
    ``request.url.scheme``, which is always ``"http"`` behind Railway's
    TLS-terminating proxy and so never actually set ``Secure`` in
    production.
    """
    client, _fake, _ = web
    response = await client.get("/api/auth/login")
    set_cookie = next(
        h
        for h in response.headers.get_list("set-cookie")
        if h.startswith("__Host-reef_oauth=")
    )
    assert "Secure" in set_cookie


async def test_login_omits_secure_oauth_cookie_with_dev_insecure(monkeypatch, web):
    """REEF_DEV_INSECURE=1 drops Secure so local plain-HTTP dev keeps working."""
    monkeypatch.setattr(get_settings().dev, "insecure", True)
    client, _fake, _ = web
    response = await client.get("/api/auth/login")
    set_cookie = next(
        h
        for h in response.headers.get_list("set-cookie")
        if h.startswith("reef_oauth=")
    )
    assert "Secure" not in set_cookie


async def test_callback_sets_secure_session_cookie_by_default(web):
    """The session cookie set on a successful callback is Secure by default."""
    client, _fake, _person = web
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "code_abc", "state": state}
    )
    set_cookie = next(
        h
        for h in response.headers.get_list("set-cookie")
        if h.startswith("__Host-reef_session=")
    )
    assert "Secure" in set_cookie


async def test_callback_omits_secure_session_cookie_with_dev_insecure(monkeypatch, web):
    """REEF_DEV_INSECURE=1 also drops Secure from the renewed session cookie."""
    client, _fake, _person = web
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    monkeypatch.setattr(get_settings().dev, "insecure", True)
    response = await client.get(
        "/api/auth/callback", params={"code": "code_abc", "state": state}
    )
    set_cookie = next(
        h
        for h in response.headers.get_list("set-cookie")
        if h.startswith("reef_session=")
    )
    assert "Secure" not in set_cookie


async def test_login_unconfigured_is_503(monkeypatch):
    """Login 503s cleanly when AuthKit is not configured.

    Unset all three env vars ``login`` checks -- domain, client id, and base
    URL -- rather than relying on whatever the ambient test environment
    happens to leave unset.
    """
    monkeypatch.setattr(get_settings().auth, "workos_authkit_domain", "")
    monkeypatch.setattr(get_settings().auth, "workos_client_id", "")
    monkeypatch.setattr(get_settings().web, "base_url", "")
    register_auth_routes(mcp, client_factory=lambda: FakeOIDC({}))
    transport = httpx.ASGITransport(app=mcp.http_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://reef.example"
    ) as client:
        response = await client.get("/api/auth/login")
    assert response.status_code == 503
    assert response.json() == {"error": "auth_unconfigured"}


async def test_callback_oidc_upstream_error_is_502(web):
    """An OIDC exchange failure maps to a 502, not a raw exception."""
    client, _fake, _ = web
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    register_auth_routes(mcp, client_factory=lambda: RaisingOIDC())
    response = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    assert response.status_code == 502
    assert response.json() == {"error": "oidc_upstream"}


async def test_callback_stores_sid_in_session(web):
    """A JWT access token's sid claim lands in the sealed session cookie."""
    client, _fake, _person = web
    jwt_fake = FakeOIDC(
        {"sub": "sub_1", "email": "member@example.com", "email_verified": True},
        token=_jwt_with_sid("ses_abc"),
    )
    register_auth_routes(mcp, client_factory=lambda: jwt_fake)
    login = await client.get("/api/auth/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "code_abc", "state": state}
    )
    assert response.status_code == 303
    data = unseal(response.cookies["__Host-reef_session"], secret="test-secret")
    assert data is not None
    assert data.sid == "ses_abc"


async def test_logout_requires_csrf(web):
    """A logout POST without the CSRF header is rejected with 403."""
    client, _fake, _ = web
    response = await client.post("/api/auth/logout")
    assert response.status_code == 403
    assert response.json() == {"error": "csrf"}


async def test_logout_clears_session(web):
    """A logout POST with the CSRF header succeeds and deletes the cookie."""
    client, _fake, _ = web
    client.cookies.set("reef_session", "some-token")
    response = await client.post("/api/auth/logout", headers={"x-reef-csrf": "1"})
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    set_cookie_headers = response.headers.get_list("set-cookie")
    assert any(
        header.startswith("reef_session=") and "Max-Age=0" in header
        for header in set_cookie_headers
    )


async def test_logout_returns_upstream_logout_url_when_sid_known(web):
    """With a sid in the session, logout hands back the WorkOS logout URL."""
    client, _fake, person = web
    token = seal(person.id, "member@example.com", secret="test-secret", sid="ses_abc")
    client.cookies.set("reef_session", token)
    response = await client.post("/api/auth/logout", headers={"x-reef-csrf": "1"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    url = urlparse(body["logout_url"])
    assert url.hostname == "api.workos.com"
    assert url.path == "/user_management/sessions/logout"
    query = parse_qs(url.query)
    assert query["session_id"] == ["ses_abc"]
    assert query["return_to"] == ["https://reef.example/app/signed-out"]
    set_cookie_headers = response.headers.get_list("set-cookie")
    assert any(
        header.startswith("reef_session=") and "Max-Age=0" in header
        for header in set_cookie_headers
    )


async def test_logout_without_sid_has_no_logout_url(web):
    """A session without a sid (legacy cookie) logs out locally only."""
    client, _fake, person = web
    token = seal(person.id, "member@example.com", secret="test-secret")
    client.cookies.set("reef_session", token)
    response = await client.post("/api/auth/logout", headers={"x-reef-csrf": "1"})
    assert response.status_code == 200
    assert "logout_url" not in response.json()


PICTURE = b"\x89PNG\r\n\x1a\nprovider-picture"


async def _sign_in(client: httpx.AsyncClient) -> httpx.Response:
    """Run the login and callback steps with the fake provider.

    :param client: the HTTP client from the ``web`` fixture
    :returns: the callback response
    """
    login = await client.get("/api/auth/login?reauth=1")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    return await client.get(
        "/api/auth/callback", params={"code": "code_abc", "state": state}
    )


def _provider_picture(monkeypatch, result: tuple[str, bytes] | None) -> list[str]:
    """Replace the picture download with a fixed result.

    :param monkeypatch: the pytest monkeypatch fixture
    :param result: what the download should return
    :returns: the addresses that were asked for
    """
    asked: list[str] = []

    async def fake_fetch(url, *, max_bytes, mimes):
        """Record the address and return the fixed result."""
        asked.append(url)
        return result

    monkeypatch.setattr(oidc, "fetch_picture", fake_fetch)
    return asked


async def _stored_picture(graph, person) -> tuple[str | None, bytes | None]:
    """Read a person's stored picture type and bytes.

    :param graph: the graph fixture, for its privileged connection
    :param person: the person to read
    :returns: the stored type and bytes
    """
    row = await graph._connection.fetchrow(
        "SELECT avatar_mime, avatar_bytes FROM persons WHERE id = $1", person.id
    )
    return row["avatar_mime"], row["avatar_bytes"]


async def test_sign_in_adopts_the_provider_picture(monkeypatch, web, graph):
    """A person without a picture gets the one their provider names."""
    client, fake, person = web
    fake.claims["picture"] = "https://pictures.example/me.png"
    asked = _provider_picture(monkeypatch, ("image/png", PICTURE))
    assert (await _sign_in(client)).status_code == 303
    assert asked == ["https://pictures.example/me.png"]
    assert await _stored_picture(graph, person) == ("image/png", PICTURE)


async def test_sign_in_keeps_an_uploaded_picture(monkeypatch, web, graph):
    """A picture the person already has is not replaced or even downloaded."""
    client, fake, person = web
    await graph._connection.execute(
        "UPDATE persons SET avatar_mime = 'image/webp', avatar_bytes = $2 WHERE id = $1",
        person.id,
        b"own",
    )
    fake.claims["picture"] = "https://pictures.example/me.png"
    asked = _provider_picture(monkeypatch, ("image/png", PICTURE))
    assert (await _sign_in(client)).status_code == 303
    assert asked == []
    assert await _stored_picture(graph, person) == ("image/webp", b"own")


async def test_sign_in_respects_a_removed_picture(monkeypatch, web, graph):
    """A person who removed their picture does not get the provider's back."""
    client, fake, person = web
    await graph._connection.execute(
        "UPDATE persons SET avatar_mime = '' WHERE id = $1", person.id
    )
    fake.claims["picture"] = "https://pictures.example/me.png"
    asked = _provider_picture(monkeypatch, ("image/png", PICTURE))
    assert (await _sign_in(client)).status_code == 303
    assert asked == []
    assert await _stored_picture(graph, person) == ("", None)


async def test_sign_in_succeeds_without_a_usable_picture(monkeypatch, web, graph):
    """A failed download or a missing claim never blocks sign-in."""
    client, fake, person = web
    asked = _provider_picture(monkeypatch, None)
    assert (await _sign_in(client)).status_code == 303
    assert asked == []
    fake.claims["picture"] = "https://pictures.example/me.png"
    assert (await _sign_in(client)).status_code == 303
    assert asked == ["https://pictures.example/me.png"]
    assert await _stored_picture(graph, person) == (None, None)


async def test_signup_retries_and_returning_signin(web, seed, monkeypatch):
    """Retries share an attempt and later sign-ins leave no new start."""
    client, _, person = web
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)
    await client.get("/api/auth/login")
    for _ in range(2):
        login = await client.get("/api/auth/login?reauth=1")
        state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
        response = await client.get(
            "/api/auth/callback", params={"code": "abc", "state": state}
        )
        assert response.status_code == 303
        assert "reef_signup" not in client.cookies
        assert "__Host-reef_signup" not in client.cookies
        rows = await seed.fetch(
            "SELECT person_id, verified >= started AS ok FROM onboarding"
        )
        assert len(rows) == 1
        assert rows[0]["person_id"] == person.id and rows[0]["ok"]


@pytest.mark.parametrize("secure", [True, False])
async def test_login_cookie_family_flags_and_clearing(web, monkeypatch, secure):
    """OAuth and signup cookies share session naming and clearing rules."""
    from http.cookies import SimpleCookie

    client, _, _ = web
    monkeypatch.setattr(get_settings().dev, "insecure", not secure)
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)
    response = await client.get("/api/auth/login")
    prefix = "__Host-" if secure else ""
    cookies = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        cookies.load(header)
    assert set(cookies) == {
        prefix + "reef_oauth",
        prefix + "reef_signup",
        "reef_join",
        "__Host-reef_join",
    }
    for name in ("reef_join", "__Host-reef_join"):
        assert cookies[name]["max-age"] == "0"
    for name in (prefix + "reef_oauth", prefix + "reef_signup"):
        cookie = cookies[name]
        assert bool(cookie["secure"]) is secure
        assert cookie["path"] == "/"
        assert not cookie["domain"]
        assert cookie["httponly"]
    state = parse_qs(urlparse(response.headers["location"]).query)["state"][0]
    callback = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    assert callback.status_code == 303
    for name in (
        "reef_oauth",
        "reef_signup",
        "__Host-reef_oauth",
        "__Host-reef_signup",
    ):
        assert any(
            header.startswith(name + "=") and "Max-Age=0" in header
            for header in callback.headers.get_list("set-cookie")
        )


async def test_explicit_sign_in_replaces_an_ended_session(web):
    """The signed-out screen's link permits a fresh provider authentication."""
    client, _fake, person = web
    client.cookies.set(
        "__Host-reef_session",
        seal(person.id, person.email, secret="test-secret", now=1000),
    )
    blocked = await client.get("/api/auth/login?return_to=/app/settings")
    assert blocked.headers["location"] == "/app/signed-out?return_to=%2Fapp%2Fsettings"
    login = await client.get("/api/auth/login?reauth=1&return_to=/app/settings")
    assert login.status_code == 302
    url = urlparse(login.headers["location"])
    assert url.hostname == "fake.authkit.app"
    state = parse_qs(url.query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "fresh_code", "state": state}
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/app/settings"
    assert (
        unseal(response.cookies["__Host-reef_session"], secret="test-secret").device_id
        is not None
    )
