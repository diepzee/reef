"""Signed session tokens for the browser surface.

Format: ``b64url(json payload) . b64url(hmac_sha256(secret, payload))``.
Stdlib only: the token is a MAC over a tiny JSON document, which is all a
session cookie needs — no encryption (contents are non-secret), no new
dependency to vet.

New cookies name a server-side browser session. Its row enforces inactivity,
absolute expiry and individual revocation; the person epoch still ends every
session together. Legacy cookies retain their 30-day ceiling and are adopted
on first use without resetting their original sign-in time.
"""

import base64
import hmac
import json
import time
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

SESSION_TTL_SECONDS = 7 * 24 * 3600

REMEMBERED_TTL_SECONDS = 90 * 24 * 3600
REMEMBERED_MAX_LIFETIME_SECONDS = 365 * 24 * 3600

SESSION_MAX_LIFETIME_SECONDS = 30 * 24 * 3600
"""How long a chain of renewals may run before a fresh sign-in is required.

Counted from the first token's ``iat``, never reset by renewal. Thirty days
is long enough that an ordinary person meets it rarely, and short enough that
a cookie stolen and never noticed stops working by itself.
"""


@dataclass(frozen=True)
class SessionData:
    """The verified contents of a session token."""

    person_id: UUID
    email: str
    expires_at: float
    sid: str | None = None
    issued_at: float | None = None
    epoch: int = 0
    device_id: UUID | None = None


def _b64(data: bytes) -> str:
    """Encode bytes as URL-safe base64 without padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    """Decode URL-safe base64 string (with or without padding) to bytes."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: bytes, secret: str) -> str:
    """Produce a URL-safe base64-encoded HMAC-SHA256 signature."""
    return _b64(hmac.new(secret.encode(), payload, sha256).digest())


def seal(
    person_id: UUID,
    email: str,
    *,
    secret: str,
    now: float | None = None,
    ttl_seconds: int = SESSION_TTL_SECONDS,
    sid: str | None = None,
    issued_at: float | None = None,
    epoch: int = 0,
    device_id: UUID | None = None,
) -> str:
    """Produce a signed session token.

    :param person_id: the person's id
    :param email: the person's email
    :param secret: the signing secret
    :param now: clock override for tests; defaults to wall time
    :param ttl_seconds: lifetime from now
    :param sid: the upstream AuthKit session id, when known; carried so
        logout can end that session too
    :param issued_at: when the *first* token in this renewal chain was
        issued. Renewal must pass the previous token's value through, or the
        absolute ceiling resets on every request and never arrives. Defaults
        to now, which is correct only for a genuinely new session.
    :param epoch: the person's ``session_epoch`` at sign-in, checked against
        the column on every request so a bump ends this token
    :param device_id: stored browser session identifier; its row must also
        be validated before granting access
    :returns: the token string
    """
    issued = time.time() if now is None else now
    doc: dict = {
        "pid": str(person_id),
        "email": email,
        "exp": issued + ttl_seconds,
        "iat": issued if issued_at is None else issued_at,
        "epc": epoch,
    }
    if device_id is not None:
        doc["did"] = str(device_id)
    if sid is not None:
        doc["sid"] = sid
    payload = json.dumps(doc, separators=(",", ":")).encode()
    return f"{_b64(payload)}.{_sign(payload, secret)}"


def unseal(token: str, *, secret: str, now: float | None = None) -> SessionData | None:
    """Verify a token and return its contents, or None.

    None for any defect — bad format, bad signature, expired, or past the
    absolute ceiling — because the caller's only decision is "session or no
    session". The epoch is *returned* rather than checked here: this module
    has no database, and the comparison belongs where the person is looked
    up (see :func:`reef.web.requests.principal_from_request`).

    This checks the signed envelope only. The API also checks the stored
    browser row and person epoch. Legacy envelopes without ``iat`` can be
    decoded, but cannot be adopted into a browser session.

    :param token: the token string
    :param secret: the signing secret
    :param now: clock override for tests; defaults to wall time
    :returns: the session data, or None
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
        pid_str = doc["pid"]
        email = doc["email"]
        exp = doc["exp"]
        sid = doc.get("sid")
        issued_at = doc.get("iat")
        epoch = doc.get("epc", 0)
        device_id = UUID(doc["did"]) if "did" in doc else None
        if not isinstance(pid_str, str) or not isinstance(email, str):
            return None
        if sid is not None and not isinstance(sid, str):
            return None
        if issued_at is not None and not isinstance(issued_at, (int, float)):
            return None
        if isinstance(epoch, bool) or not isinstance(epoch, int):
            return None
        data = SessionData(
            UUID(pid_str),
            email,
            float(exp),
            sid,
            None if issued_at is None else float(issued_at),
            epoch,
            device_id,
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    current = time.time() if now is None else now
    if current >= data.expires_at:
        return None
    if data.issued_at is not None and current >= data.issued_at + (
        REMEMBERED_MAX_LIFETIME_SECONDS
        if data.device_id
        else SESSION_MAX_LIFETIME_SECONDS
    ):
        return None
    return data
