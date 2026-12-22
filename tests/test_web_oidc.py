"""The sid-claim peek used to build the upstream logout URL."""

import base64
import json

import httpx

from reef.web import oidc
from reef.web.oidc import token_sid


def _jwt(payload: dict) -> str:
    """Assemble an unsigned JWT-shaped token around ``payload``."""

    def seg(doc: dict) -> str:
        raw = json.dumps(doc, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{seg({'alg': 'RS256'})}.{seg(payload)}.fakesig"


def test_token_sid_extracts_claim():
    """A JWT access token's sid claim comes back out."""
    assert token_sid(_jwt({"sub": "user_1", "sid": "ses_abc"})) == "ses_abc"


def test_token_sid_none_when_claim_missing():
    """A JWT without a sid claim yields None."""
    assert token_sid(_jwt({"sub": "user_1"})) is None


def test_token_sid_none_for_opaque_token():
    """A non-JWT (opaque) access token yields None, not an exception."""
    assert token_sid("fake-access-token") is None
    assert token_sid("") is None
    assert token_sid("a.%%%not-base64%%%.c") is None


def test_token_sid_none_for_non_string_claim():
    """A sid claim that isn't a string yields None."""
    assert token_sid(_jwt({"sid": 42})) is None


def _picture_client(monkeypatch, handler) -> None:
    """Route the picture download through a fake transport.

    :param monkeypatch: the pytest monkeypatch fixture
    :param handler: answers each outgoing request
    """
    real = httpx.AsyncClient

    def client(**kwargs):
        """Build a client that never reaches the network."""
        return real(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(oidc.httpx, "AsyncClient", client)


async def _fetch(url: str = "https://pictures.example/me.png"):
    """Download with a small size limit and two accepted types."""
    return await oidc.fetch_picture(
        url, max_bytes=10, mimes=frozenset({"image/png", "image/jpeg"})
    )


async def test_fetch_picture_returns_type_and_bytes(monkeypatch):
    """A small picture of an accepted type comes back whole."""
    _picture_client(
        monkeypatch,
        lambda request: httpx.Response(
            200, content=b"12345", headers={"content-type": "image/png; q=1"}
        ),
    )
    assert await _fetch() == ("image/png", b"12345")


async def test_fetch_picture_refuses_what_it_should_not_store(monkeypatch):
    """Other types, large files, redirects, errors and plain http give None."""
    answers = {
        "/svg": httpx.Response(
            200, content=b"x", headers={"content-type": "image/svg+xml"}
        ),
        "/big": httpx.Response(
            200, content=b"x" * 11, headers={"content-type": "image/png"}
        ),
        "/moved": httpx.Response(302, headers={"location": "https://other.example/"}),
        "/empty": httpx.Response(
            200, content=b"", headers={"content-type": "image/png"}
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        """Answer by path, or fail to connect."""
        if request.url.path == "/down":
            raise httpx.ConnectError("down")
        return answers[request.url.path]

    _picture_client(monkeypatch, handler)
    for path in ("/svg", "/big", "/moved", "/empty", "/down"):
        assert await _fetch(f"https://pictures.example{path}") is None
    assert await _fetch("http://pictures.example/me.png") is None
