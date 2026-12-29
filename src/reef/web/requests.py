"""Request-level auth for the web surface: cookie to principal, CSRF."""

from uuid import UUID

from starlette.requests import Request
from starlette.responses import Response

from reef.access import Principal
from reef.config import get_settings
from reef.web.session import SESSION_TTL_SECONDS, SessionData, seal, unseal

SESSION_COOKIE = "reef_session"

#: What the session cookie was called before the rename. Still read, so that
#: nobody is signed out by the deploy that renames it: the next response
#: reissues the session under the new name and clears this one. Removable
#: with the plain reef_session fallback on 2026-12-31, or seven days after
#: release if the planned 2026-12-24 release moves.
FORMER_SESSION_COOKIE = "rif_session"
CSRF_HEADER = "x-reef-csrf"

#: What the header was called before the rename. Still accepted, because a
#: browser holding the previous build of the app keeps sending it: the header
#: is a contract between two things that deploy at different moments, and
#: rejecting the old name would turn every write into a 403 until the person
#: happened to reload. Removable once no client sends it.
FORMER_CSRF_HEADER = "x-rif-csrf"
_MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


class Unauthenticated(Exception):
    """No valid session on the request."""


class CsrfRejected(Exception):
    """A mutating request without the CSRF header."""


def session_from_request(request: Request) -> SessionData | None:
    """Return the verified session on this request, if there is one.

    :param request: the incoming request
    :returns: the session data, or None when absent or invalid
    """
    token = cookie_from_request(request, SESSION_COOKIE)
    if token is None:
        token = request.cookies.get(FORMER_SESSION_COOKIE)
    if not token:
        return None
    return unseal(token, secret=get_settings().web.session_secret)


def has_session_cookie(request: Request) -> bool:
    """Whether this browser presented a session, including an expired one."""
    return (
        cookie_from_request(request, SESSION_COOKIE) is not None
        or FORMER_SESSION_COOKIE in request.cookies
    )


def principal_from_request(request: Request) -> Principal:
    """Resolve the principal from the session cookie.

    Dev fallback: with ``REEF_DEV_INSECURE=1`` and ``REEF_DEV_PRINCIPAL_EMAIL``
    set, an anonymous request resolves to the dev person — mirroring the
    stdio fallback in ``reef.auth`` and equally dead in production, where
    neither variable is set.

    :param request: the incoming request
    :raises Unauthenticated: when no valid session exists
    :returns: the authenticated principal
    """
    data = session_from_request(request)
    if data is not None:
        return Principal(person_id=data.person_id, email=data.email)
    if get_settings().dev.insecure:
        email = get_settings().dev.principal_email or None
        if email:
            # Local dev only: person lookup happens in the handler's
            # transaction, in the api() wrapper in routes_api.py.
            raise _DevFallback(email)
    raise Unauthenticated


class _DevFallback(Exception):
    """Internal: carries the dev email to the handler wrapper."""

    def __init__(self, email: str) -> None:
        """Initialize with a dev email."""
        self.email = email


def require_csrf(request: Request) -> None:
    """Reject mutating requests that lack the CSRF header.

    :param request: the incoming request
    :raises CsrfRejected: for a mutation without ``X-Reef-Csrf: 1``
    """
    if request.method not in _MUTATING:
        return
    sent = request.headers.get(CSRF_HEADER) or request.headers.get(FORMER_CSRF_HEADER)
    if sent != "1":
        raise CsrfRejected


def cookie_secure() -> bool:
    """Return whether session-family cookies should be marked ``Secure``.

    Railway terminates TLS at a proxy in front of the app; uvicorn's
    proxy-header trust is not configured, so every request the app sees
    arrives as plain ``http`` regardless of what the browser used. That
    makes ``request.url.scheme`` unreliable as a security signal -- deriving
    ``Secure`` from it means the flag silently never fires in production.
    Instead, ``Secure`` is tied to the same escape hatch that already gates
    the plaintext-HTTP boot guard in ``reef.server.main``: on by default, and
    off only when ``REEF_DEV_INSECURE=1`` deliberately opts into local
    development over plain HTTP.

    :returns: True unless ``REEF_DEV_INSECURE=1`` is set
    """
    return not get_settings().dev.insecure


def cookie_name(name: str, *, secure: bool | None = None) -> str:
    """Use a host-only name for each secure session-family cookie.

    :param name: the plain cookie name
    :param secure: the Secure flag; omitted uses the deployment setting
    :returns: the name to set
    """
    if secure is None:
        secure = cookie_secure()
    return f"__Host-{name}" if secure else name


def cookie_from_request(request: Request, name: str) -> str | None:
    """Read the host-only cookie first, including an empty or invalid value.

    Legacy reads may go on 2026-12-31, seven days after the planned
    2026-12-24 release. Move that date if the release is later. Plain names
    must remain readable in local development after the migration ends.

    :param request: the incoming request
    :param name: the plain cookie name
    :returns: the preferred value, or None when neither name is present
    """
    preferred = f"__Host-{name}"
    if preferred in request.cookies:
        return request.cookies[preferred]
    return request.cookies.get(name)


def clear_cookie(response: Response, name: str) -> None:
    """Clear both names, keeping the host-prefix requirements on deletion.

    :param response: the response that clears the cookies
    :param name: the plain cookie name
    """
    response.delete_cookie(f"__Host-{name}", path="/", secure=True, httponly=True)
    response.delete_cookie(name, path="/")


def session_sid(request: Request) -> str | None:
    """Read the upstream AuthKit session id off the request's session cookie.

    :param request: the incoming request
    :returns: the sid the session was sealed with, or None
    """
    data = session_from_request(request)
    return data.sid if data else None


def set_session_cookie(
    response: Response,
    principal: Principal,
    *,
    secure: bool,
    sid: str | None = None,
    issued_at: float | None = None,
    epoch: int = 0,
    device_id: UUID | None = None,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> None:
    """Renew the cookie up to its stored browser session’s deadline.

    ``issued_at`` is the load-bearing argument. Renewing a session means
    sealing a new token, and a new token's ``iat`` defaults to now — so a
    renewal that does not pass the previous value through restarts the
    absolute ceiling on every request, and the ceiling never arrives. Callers
    renewing an existing session must pass the value they read off the
    incoming cookie; only a genuinely new sign-in leaves it None.

    :param response: the response to set the cookie on
    :param principal: the authenticated person
    :param secure: whether to mark the cookie Secure (https requests)
    :param sid: the upstream AuthKit session id to carry, when known
    :param issued_at: when this renewal chain began; None starts a new one
    :param epoch: the person's current ``session_epoch``
    :param device_id: the stored browser session, absent for legacy cookies
    :param ttl_seconds: remaining lifetime permitted by the stored session
    """
    token = seal(
        principal.person_id,
        principal.email,
        secret=get_settings().web.session_secret,
        sid=sid,
        issued_at=issued_at,
        epoch=epoch,
        device_id=device_id,
        ttl_seconds=ttl_seconds,
    )
    response.set_cookie(
        cookie_name(SESSION_COOKIE, secure=secure),
        token,
        max_age=ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    if secure:
        response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(FORMER_SESSION_COOKIE)


def clear_session_cookie(response: Response) -> None:
    """Remove the session cookie, under its current and its former name.

    :param response: the response to clear the cookies on
    """
    clear_cookie(response, SESSION_COOKIE)
    response.delete_cookie(FORMER_SESSION_COOKIE)
