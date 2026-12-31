"""OIDC against the AuthKit domain: code exchange, userinfo, and the
short-lived signed cookie that carries the PKCE verifier across the
redirect to AuthKit and back.
"""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Protocol
from urllib.parse import unquote

import httpx

from reef.config import get_settings

OAUTH_COOKIE_TTL_SECONDS = 600

#: Where a sign-in lands when nothing safe was asked for.
DEFAULT_RETURN_PATH = "/app"

#: The whole shape a return path may have: ``/app``, optionally followed by
#: plain path segments and a plain query. An allowlist, so anything it does
#: not name -- a scheme, a host, a backslash, a fragment -- is refused.
_RETURN_PATH = re.compile(r"/app(/[A-Za-z0-9._~%@+-]+)*/?(\?[A-Za-z0-9._~%&=+-]*)?")


def safe_return_path(raw: str | None) -> str:
    """Return ``raw`` if it is a path inside the app, else the app's home.

    The return path arrives in a link anybody can write, and the callback
    redirects to it, so it must never name another site. It is accepted only
    as a relative path under ``/app``. The check runs on the text as sent and
    again on its decoded forms, so ``//``, a backslash or a ``..`` segment
    cannot hide behind percent-encoding, however often it is applied.

    :param raw: the path asked for, straight from the query string
    :returns: the path if it is safe, otherwise :data:`DEFAULT_RETURN_PATH`
    """
    if not raw or len(raw) > 512 or not _RETURN_PATH.fullmatch(raw):
        return DEFAULT_RETURN_PATH
    decoded = raw
    for _ in range(3):
        decoded = unquote(decoded)
        if (
            "//" in decoded
            or "\\" in decoded
            or ".." in decoded
            or any(ord(char) < 0x20 or ord(char) == 0x7F for char in decoded)
        ):
            return DEFAULT_RETURN_PATH
    if "%" in decoded:
        # Still encoded after three rounds: nothing honest looks like that.
        return DEFAULT_RETURN_PATH
    return raw


class OIDCError(Exception):
    """The upstream token or userinfo call failed."""


class OIDCClient(Protocol):
    """What the callback route needs from an OIDC upstream.

    Tests satisfy this structurally with a fake that never touches the
    network; production wires in :class:`AuthKitOIDC`.
    """

    async def exchange(self, code: str, verifier: str, redirect_uri: str) -> str:
        """Exchange an authorization code for an access token.

        :param code: the authorization code
        :param verifier: the PKCE verifier from the login step
        :param redirect_uri: must match the authorize request exactly
        :raises OIDCError: on any upstream failure
        :returns: the access token
        """
        ...

    async def userinfo(self, access_token: str) -> dict:
        """Fetch the OIDC userinfo claims.

        :param access_token: the bearer token from :meth:`exchange`
        :raises OIDCError: on any upstream failure
        :returns: the claims document
        """
        ...


def authkit_domain() -> str:
    """Return the AuthKit base URL with an https scheme.

    :returns: e.g. ``https://foo.authkit.app``, or ``""`` if unconfigured
    """
    domain = get_settings().auth.workos_authkit_domain
    if domain and not domain.startswith("http"):
        domain = f"https://{domain}"
    return domain.rstrip("/")


def token_sid(access_token: str) -> str | None:
    """Peek the ``sid`` claim out of a JWT access token, if there is one.

    No signature check: the token just arrived over TLS straight from the
    token endpoint, and the claim is only used to build the upstream logout
    URL — WorkOS validates the session id on its own side. Opaque or
    malformed tokens simply yield None, which downgrades logout to
    clearing the local session only.

    :param access_token: the bearer token from the code exchange
    :returns: the sid claim, or None when absent or unreadable
    """
    parts = access_token.split(".")
    if len(parts) != 3:
        return None
    try:
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        claims = json.loads(raw)
    except (ValueError, TypeError):
        return None
    sid = claims.get("sid") if isinstance(claims, dict) else None
    return sid if isinstance(sid, str) else None


def pkce_pair() -> tuple[str, str]:
    """Return a fresh (verifier, challenge) PKCE pair.

    :returns: verifier and its S256 challenge
    """
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return verifier, challenge


def _b64(data: bytes) -> str:
    """Encode bytes as URL-safe base64 without padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    """Decode a URL-safe base64 string (with or without padding) to bytes."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: bytes, secret: str) -> str:
    """Produce a URL-safe base64-encoded HMAC-SHA256 signature."""
    return _b64(hmac.new(secret.encode(), payload, hashlib.sha256).digest())


def _seal_oauth(
    state: str,
    verifier: str,
    *,
    secret: str,
    now: float | None = None,
    return_to: str = DEFAULT_RETURN_PATH,
) -> str:
    """Seal the login-time state and PKCE verifier into a signed cookie value.

    Mirrors ``reef.web.session.seal``'s HMAC format but with its own short
    (10-minute) lifetime and its own tiny payload shape, since it protects a
    different, much shorter-lived secret than a person session.

    :param state: the CSRF state issued at login
    :param verifier: the PKCE verifier issued at login
    :param secret: the signing secret
    :param now: clock override for tests; defaults to wall time
    :param return_to: the app path to land on after sign-in, already checked
        by :func:`safe_return_path`
    :returns: the token string
    """
    issued = time.time() if now is None else now
    payload = json.dumps(
        {
            "st": state,
            "vf": verifier,
            "rt": return_to,
            "exp": issued + OAUTH_COOKIE_TTL_SECONDS,
        },
        separators=(",", ":"),
    ).encode()
    return f"{_b64(payload)}.{_sign(payload, secret)}"


def _unseal_oauth(
    token: str, *, secret: str, now: float | None = None
) -> tuple[str, str, str] | None:
    """Verify a sealed oauth cookie and return what it carries, or None.

    None for any defect -- bad format, bad signature, expired -- because the
    caller's only decision is whether the callback may proceed.

    :param token: the cookie value
    :param secret: the signing secret
    :param now: clock override for tests; defaults to wall time
    :returns: the (state, verifier, return path) triple, or None
    """
    parts = token.rsplit(".", 1)
    if len(parts) != 2:
        return None
    try:
        payload = _unb64(parts[0])
    except ValueError:
        return None
    if not hmac.compare_digest(_sign(payload, secret), parts[1]):
        return None
    try:
        doc = json.loads(payload)
        state = doc["st"]
        verifier = doc["vf"]
        exp = doc["exp"]
        if not isinstance(state, str) or not isinstance(verifier, str):
            return None
        return_to = doc.get("rt")
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    current = time.time() if now is None else now
    if current >= float(exp):
        return None
    # Checked again on the way out, though the signature already vouches for
    # it: the redirect is the dangerous act, so it does its own checking.
    return (
        state,
        verifier,
        safe_return_path(return_to if isinstance(return_to, str) else None),
    )


def seal_join(
    email: str,
    subject: str,
    display_name: str,
    *,
    secret: str,
    now: float | None = None,
    return_to: str = DEFAULT_RETURN_PATH,
) -> str:
    """Seal verified claims so they survive the click on the open door.

    The stranger meeting the launch wall has no session -- that instant is
    the only time reef has ever seen them -- so their proven identity has to
    ride the round trip somewhere. Signed and short-lived, exactly like the
    oauth cookie, and for the same reason: the payload is authority, and an
    unsigned one would let anybody type themselves an account.

    :param email: the verified address from the claims
    :param subject: the provider's durable subject claim
    :param display_name: how members will see them
    :param secret: the signing secret
    :param now: clock override for tests; defaults to wall time
    :returns: the token string
    """
    issued = time.time() if now is None else now
    payload = json.dumps(
        {
            "verified": True,
            "em": email,
            "sb": subject,
            "dn": display_name,
            "rt": safe_return_path(return_to),
            "exp": issued + OAUTH_COOKIE_TTL_SECONDS,
        },
        separators=(",", ":"),
    ).encode()
    return f"{_b64(payload)}.{_sign(payload, secret)}"


def unseal_join(
    token: str, *, secret: str, now: float | None = None
) -> tuple[str, str, str, str] | None:
    """Verify a sealed join cookie and return its claims, or None.

    None for any defect -- bad format, bad signature, expired, wrong shape --
    because the caller's only decision is whether to admit.

    :param token: the cookie value
    :param secret: the signing secret
    :param now: clock override for tests; defaults to wall time
    :returns: the (email, subject, display_name, return path) tuple, or None
    """
    parts = token.rsplit(".", 1)
    if len(parts) != 2:
        return None
    try:
        payload = _unb64(parts[0])
    except ValueError:
        return None
    if not hmac.compare_digest(_sign(payload, secret), parts[1]):
        return None
    try:
        doc = json.loads(payload)
        if doc.get("verified") is not True:
            return None
        email = doc["em"]
        subject = doc["sb"]
        display_name = doc["dn"]
        exp = float(doc["exp"])
        return_to = doc.get("rt")
        if not all(
            isinstance(v, str) and 0 < len(v) <= 255
            for v in (email, subject, display_name)
        ):
            return None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    current = time.time() if now is None else now
    if not current < exp < current + OAUTH_COOKIE_TTL_SECONDS + 1:
        return None
    return (
        email,
        subject,
        display_name,
        safe_return_path(return_to if isinstance(return_to, str) else None),
    )


#: Longest reef waits for a provider picture before signing in without it.
PICTURE_TIMEOUT_SECONDS = 3.0


async def fetch_picture(
    url: str, *, max_bytes: int, mimes: frozenset[str]
) -> tuple[str, bytes] | None:
    """Download the picture a sign-in provider names for a person.

    Never raises: a picture is a nicety, and sign-in must not fail or wait
    long for one. Only ``https`` is fetched and redirects are not followed,
    so the address in the claims is the only one reef ever contacts.

    :param url: the ``picture`` claim
    :param max_bytes: largest picture to accept
    :param mimes: content types to accept
    :returns: content type and bytes, or None when there is nothing usable
    """
    if not url.startswith("https://"):
        return None
    try:
        async with (
            httpx.AsyncClient(timeout=PICTURE_TIMEOUT_SECONDS) as client,
            client.stream("GET", url) as response,
        ):
            mime = (
                response.headers.get("content-type", "").split(";")[0].strip().lower()
            )
            if response.status_code != 200 or mime not in mimes:
                return None
            raw = b""
            async for chunk in response.aiter_bytes():
                raw += chunk
                if len(raw) > max_bytes:
                    return None
    except httpx.HTTPError:
        return None
    return (mime, raw) if raw else None


class AuthKitOIDC:
    """The real OIDC client; tests substitute a fake via the protocol."""

    async def exchange(self, code: str, verifier: str, redirect_uri: str) -> str:
        """Exchange an authorization code for an access token.

        :param code: the authorization code
        :param verifier: the PKCE verifier from the login step
        :param redirect_uri: must match the authorize request exactly
        :raises OIDCError: on any upstream failure
        :returns: the access token
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{authkit_domain()}/oauth2/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": get_settings().auth.workos_client_id,
                    "code_verifier": verifier,
                    "redirect_uri": redirect_uri,
                },
            )
        if response.status_code != 200:
            raise OIDCError(f"token endpoint returned {response.status_code}")
        token = response.json().get("access_token")
        if not token:
            raise OIDCError("token response carried no access_token")
        return token

    async def userinfo(self, access_token: str) -> dict:
        """Fetch the OIDC userinfo claims.

        :param access_token: the bearer token from :meth:`exchange`
        :raises OIDCError: on any upstream failure
        :returns: the claims document
        """
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{authkit_domain()}/oauth2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code != 200:
            raise OIDCError(f"userinfo returned {response.status_code}")
        return response.json()
