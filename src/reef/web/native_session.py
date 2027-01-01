"""Native credentials: separate audience, existing server-side device authority.

Access lasts 15 minutes. A Keychain-held renewal credential follows the existing
90-day idle / one-year absolute remembered-device policy. Renewing never resets
original sign-in. Neither credential is accepted as a browser cookie or MCP token.
"""

from datetime import UTC

from starlette.requests import Request

from reef.config import get_settings
from reef.web import devices
from reef.web.session import SessionData, seal, unseal

ACCESS_SECONDS = 15 * 60
PREFIX = "reef_native_v1."


def secret(kind: str) -> str:
    """Domain-separate the existing session signer from browser credentials."""
    return f"reef-native-v1:{kind}:{get_settings().web.session_secret}"


def from_request(request: Request, kind: str = "access") -> SessionData | None:
    """Accept only the explicit Authorization header; never cookies or URLs."""
    if not get_settings().web.session_secret:
        return None
    header = request.headers.get("authorization", "")
    prefix = f"Bearer {PREFIX}"
    if not header.startswith(prefix) or len(header) > 4096:
        return None
    session = unseal(header[len(prefix) :], secret=secret(kind))
    return session if session and session.device_id else None


def credentials(principal, row: dict) -> dict:
    """Issue credentials only after the caller has validated the stored device."""
    remaining = devices.cookie_lifetime(row)
    issued = row["created_at"].replace(tzinfo=UTC).timestamp()
    result = {
        "token_type": "Bearer",
        "expires_in": min(ACCESS_SECONDS, remaining),
        "refresh_expires_in": remaining,
        "device_id": str(row["id"]),
    }
    for kind, lifetime in (("access", result["expires_in"]), ("refresh", remaining)):
        result[f"{kind}_token"] = PREFIX + seal(
            principal.person_id,
            principal.email,
            secret=secret(kind),
            ttl_seconds=lifetime,
            issued_at=issued,
            epoch=row["epoch"],
            device_id=row["id"],
        )
    return result
