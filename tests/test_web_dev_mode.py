"""Local development without a sign-in provider: signing out and back in."""

import httpx

from reef.config import get_settings
from reef.server import mcp
from reef.web.routes_auth import register_auth_routes

CSRF = {"X-Reef-Csrf": "1"}


def _dev_person(monkeypatch, email: str) -> None:
    """Switch on the dev fallback for one person, with no provider set.

    :param monkeypatch: the pytest monkeypatch fixture
    :param email: the dev person's address
    """
    settings = get_settings()
    monkeypatch.setattr(settings.dev, "insecure", True)
    monkeypatch.setattr(settings.dev, "principal_email", email)
    monkeypatch.setattr(settings.auth, "workos_authkit_domain", "")
    monkeypatch.setattr(settings.auth, "workos_client_id", "")


async def test_the_dev_person_survives_signing_out(api, world, monkeypatch):
    """After a sign-out, the cookie the dev fallback sets is still accepted."""
    alice, _bob, _ = world
    _dev_person(monkeypatch, alice.email)
    assert (await api.get("/api/me")).status_code == 200
    assert (await api.post("/api/auth/logout", headers=CSRF)).status_code == 200
    # The first request falls back and sets a cookie; the next ones carry it.
    for _ in range(3):
        answer = await api.get("/api/me")
        assert answer.status_code == 200
        assert answer.json()["email"] == alice.email


async def test_sign_in_without_a_provider_returns_to_the_app(monkeypatch):
    """In dev mode the sign-in address leads back into the app, safely."""
    _dev_person(monkeypatch, "dev@example.test")
    register_auth_routes(mcp)
    transport = httpx.ASGITransport(app=mcp.http_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://reef.example"
    ) as client:
        plain = await client.get("/api/auth/login")
        asked = await client.get("/api/auth/login?return_to=/app/connect")
        outside = await client.get("/api/auth/login?return_to=https://evil.example/")
    assert (plain.status_code, plain.headers["location"]) == (302, "/app")
    assert asked.headers["location"] == "/app/connect"
    assert outside.headers["location"] == "/app"


async def test_dev_sign_in_can_replace_a_revoked_cookie(api, world, monkeypatch):
    """Explicit local sign-in clears the old row's cookie before dev fallback."""
    _dev_person(monkeypatch, world[0].email)
    response = await api.get("/api/me")
    old = response.cookies["reef_session"]
    assert (await api.delete("/api/me/devices", headers=CSRF)).status_code == 200
    api.cookies.clear()
    api.cookies.set("reef_session", old, domain="reef.example", path="/")
    assert (await api.get("/api/me")).status_code == 401
    login = await api.get("/api/auth/login?reauth=1")
    assert login.status_code == 302
    assert (await api.get("/api/me")).status_code == 200
