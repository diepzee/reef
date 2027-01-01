"""Browser OIDC login: the authorization-code + PKCE dance against AuthKit.

Five plain Starlette routes, registered onto the FastMCP server via
``custom_route``: ``GET /api/auth/login`` starts the redirect, ``GET
/api/auth/callback`` binds the returning code to a principal and opens a
session, ``POST /api/auth/join`` admits a stranger while the launch door is
open (:mod:`reef.opendoor`), ``POST /api/auth/join/cancel`` cancels consent,
and ``POST /api/auth/logout`` clears the session.
"""

import hmac
import secrets
from collections.abc import Callable
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from reef import audit, onboarding, signup_alerts
from reef.access import AccessDenied, Principal, arm
from reef.acquisition import entry_from_return_path
from reef.auth import principal_from_claims, verified_email
from reef.config import get_settings
from reef.db import transaction_scope
from reef.identity import person_session_epoch
from reef.models import Person
from reef.opendoor import admit, door_policy, in_cohort
from reef.spaces import ensure_personal_space
from reef.web import devices, oidc
from reef.web.oidc import (
    OAUTH_COOKIE_TTL_SECONDS,
    AuthKitOIDC,
    OIDCClient,
    OIDCError,
    _seal_oauth,
    _sign,
    _unseal_oauth,
    authkit_domain,
    pkce_pair,
    safe_return_path,
    seal_join,
    token_sid,
    unseal_join,
)
from reef.web.requests import (
    CsrfRejected,
    Unauthenticated,
    clear_cookie,
    clear_session_cookie,
    cookie_from_request,
    cookie_name,
    cookie_secure,
    has_session_cookie,
    require_csrf,
    session_from_request,
    session_sid,
    set_session_cookie,
)

# WorkOS's session-logout endpoint: ends the AuthKit session named by the
# sid claim, then redirects the browser to ``return_to``. Ending only reef's
# own cookie is not enough — the SPA bounces any unauthenticated visit
# straight back into /api/auth/login, where a live AuthKit session silently
# re-issues a code and signs the user right back in.
WORKOS_LOGOUT_URL = "https://api.workos.com/user_management/sessions/logout"

OAUTH_COOKIE = "reef_oauth"

#: Carries the verified claims across the click on the open door. Separate
#: from OAUTH_COOKIE because it outlives the callback that set it.
OPEN_DOOR_COOKIE = "reef_join"

#: Placeholder in ``site/invite-only.html`` where the rejected address goes.
_EMAIL_SLOT = "__EMAIL__"

#: Shown if the page is missing from the image, so a deployment packaging
#: mistake still explains itself rather than serving a blank 403.
_DENIED_FALLBACK = (
    "This site is invite-only. You get in when someone already using it "
    "invites the address you signed in with."
)


def _open_door_page(email: str, return_to: str) -> str:
    """Render the launch page, naming the address that will be admitted.

    Falls back to the plain refusal if the page is missing from the image:
    a packaging mistake should shut the door, never open it wider than the
    operator asked for.

    :param email: the verified address the button will admit
    :returns: the page's HTML
    """
    path = Path(get_settings().web.site_dir) / "open-door.html"
    try:
        template = path.read_text(encoding="utf-8")
    except OSError:
        return _DENIED_FALLBACK
    login_url = "/api/auth/login?" + urlencode(
        {"return_to": safe_return_path(return_to)}
    )
    return template.replace(_EMAIL_SLOT, escape(email)).replace(
        "__LOGIN_URL__", escape(login_url, quote=True)
    )


def _wall(claims: dict, return_to: str) -> Response:
    """Return what an uninvited but verified visitor should see.

    One place verifies eligibility before offering personal signup. A refusal
    clears any older consent so switching identities cannot reuse it.

    :param claims: the verified OIDC claims
    :returns: the 403 refusal, or a 200 page carrying the sealed claims
    """
    email = verified_email(claims)
    subject = claims.get("sub") if isinstance(claims, dict) else None
    policy = door_policy()
    if (
        not policy.is_open
        or not email
        or not isinstance(subject, str)
        or not subject.strip()
        or len(subject) > 255
        or not in_cohort(email)
    ):
        response = HTMLResponse(
            _denied_page(email), status_code=403, headers={"Cache-Control": "no-store"}
        )
        clear_cookie(response, OPEN_DOOR_COOKIE)
        clear_cookie(response, OAUTH_COOKIE)
        return response
    response = HTMLResponse(
        _open_door_page(email, return_to), headers={"Cache-Control": "no-store"}
    )
    clear_cookie(response, OAUTH_COOKIE)
    name = claims.get("name")
    display_name = (
        name if isinstance(name, str) and name.strip() else email.split("@")[0]
    )
    response.set_cookie(
        cookie_name(OPEN_DOOR_COOKIE),
        seal_join(
            email,
            subject,
            display_name[:255],
            secret=get_settings().web.session_secret,
            return_to=safe_return_path(return_to),
        ),
        max_age=OAUTH_COOKIE_TTL_SECONDS,
        httponly=True,
        # Lax is doing real work, not ceremony: it is what stops a
        # cross-site POST from carrying this cookie to the join route. The
        # CSRF header is the other half, and neither is sufficient alone --
        # the header because a plain form cannot set one, this because a
        # top-level navigation still sends it.
        samesite="lax",
        secure=cookie_secure(),
    )
    return response


async def _adopt_provider_picture(principal: Principal, claims: dict) -> None:
    """Give a person the picture their sign-in provider has, if they have none.

    A picture the person uploaded stays, and so does their choice to have
    none: removing a picture leaves ``avatar_mime`` as an empty string, and
    only a row where it is still null is filled here. The download happens
    outside any transaction, so a slow provider holds no database connection.

    :param principal: the person who just signed in
    :param claims: the verified OIDC claims, which may carry ``picture``
    """
    # Imported here: routes_api imports this module.
    from reef.web.routes_api import AVATAR_MAX_BYTES, AVATAR_MIMES

    url = claims.get("picture")
    if not isinstance(url, str) or not url:
        return
    async with transaction_scope():
        await arm(principal)
        person = await Person.objects().where(Person.id == principal.person_id).first()
    if person is None or person.avatar_mime is not None or person.avatar_bytes:
        return
    picture = await oidc.fetch_picture(
        url, max_bytes=AVATAR_MAX_BYTES, mimes=AVATAR_MIMES
    )
    if picture is None:
        return
    mime, raw = picture
    async with transaction_scope():
        await arm(principal)
        await Person.update({Person.avatar_mime: mime, Person.avatar_bytes: raw}).where(
            (Person.id == principal.person_id) & Person.avatar_mime.is_null()
        )


def _denied_page(email: str | None) -> str:
    """Render the invite-only page, naming the address that was refused.

    Showing the address matters: people routinely hold several Google
    accounts and pick the wrong one, and "not invited" is unhelpful if you
    cannot see *which* identity was refused.

    The value arrives in verified OIDC claims rather than raw user input,
    but it is escaped regardless — reflecting an identity string into a page
    is not somewhere to reason about whether escaping is needed.

    :param email: the address that was refused, if the claims carried one
    :returns: the page's HTML
    """
    shown = escape(email) if email else "an address this site doesn't recognise"
    path = Path(get_settings().web.site_dir) / "invite-only.html"
    try:
        template = path.read_text(encoding="utf-8")
    except OSError:
        return _DENIED_FALLBACK
    return template.replace(_EMAIL_SLOT, shown)


# Servers this module has registered routes on, so repeated calls (every
# test that wants its own fake OIDC client) don't append duplicate
# Starlette routes -- FastMCP has no route-replacement API, and a duplicate
# route would just shadow the later registration's client_factory forever.
_registered: set[int] = set()
# The client factory each registered server should use right now. Kept
# separate from `_registered` so a later call can swap the factory (as
# tests do) even though the routes themselves are only appended once.
_factories: dict[int, Callable[[], OIDCClient]] = {}


def _signup_attempt(request: Request) -> str | None:
    """Validate the retry cookie independently of the OAuth session."""
    token = cookie_from_request(request, onboarding.COOKIE) or ""
    key, _, signature = token.partition(".")
    if len(key) != 36 or not token.isascii():
        return None
    expected = _sign(f"signup:{key}".encode(), get_settings().web.session_secret)
    return key if secrets.compare_digest(expected, signature) else None


def register_auth_routes(
    mcp, client_factory: Callable[[], OIDCClient] = AuthKitOIDC
) -> None:
    """Register the login, callback, and logout routes on ``mcp``.

    :param mcp: the FastMCP server to register the routes on
    :param client_factory: builds the :class:`OIDCClient` each request
        uses; defaults to the real AuthKit client
    """
    _factories[id(mcp)] = client_factory
    if id(mcp) in _registered:
        return
    _registered.add(id(mcp))

    async def login(request: Request) -> Response:
        """Redirect to AuthKit with a fresh PKCE challenge and CSRF state.

        ``return_to`` is the app path to land on afterwards; anything but a path under
        ``/app`` is replaced by ``/app``. ``reauth=1`` marks an explicit
        Sign in click after an existing session ended; it grants no access
        and is not passed on to the provider. Who the person is, and what
        they may see, is decided only by the address the provider verifies.

        :param request: the incoming request
        :returns: a 302 redirect, or 503 if auth is unconfigured; in local
            development without a provider, a 302 straight back into the app
        """
        # Also covers cached clients which still redirect every 401 here.
        # Only the explicit Sign in link may replace an existing session.
        if has_session_cookie(request) and request.query_params.get("reauth") != "1":
            query = urlencode(
                {"return_to": safe_return_path(request.query_params.get("return_to"))}
            )
            return RedirectResponse(f"/app/signed-out?{query}", status_code=302)
        domain = authkit_domain()
        client_id = get_settings().auth.workos_client_id
        base_url = get_settings().web.base_url
        if not domain or not client_id or not base_url:
            dev = get_settings().dev
            if dev.insecure and dev.principal_email:
                # Local development has no provider to sign in through, and
                # needs none: every request is the dev person already. Send
                # the browser back into the app, so "Sign in" after a local
                # sign-out works.
                response = RedirectResponse(
                    safe_return_path(request.query_params.get("return_to")),
                    status_code=302,
                )
                clear_session_cookie(response)
                return response
            return JSONResponse({"error": "auth_unconfigured"}, status_code=503)
        state = secrets.token_hex(32)
        verifier, challenge = pkce_pair()
        redirect_uri = f"{base_url}/api/auth/callback"
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "openid profile email",
        }
        response = RedirectResponse(
            f"{domain}/oauth2/authorize?{urlencode(params)}", status_code=302
        )
        clear_cookie(response, OPEN_DOOR_COOKIE)
        token = _seal_oauth(
            state,
            verifier,
            secret=get_settings().web.session_secret,
            return_to=safe_return_path(request.query_params.get("return_to")),
        )
        response.set_cookie(
            cookie_name(OAUTH_COOKIE),
            token,
            max_age=OAUTH_COOKIE_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=cookie_secure(),
        )
        if onboarding.enabled():
            key = await onboarding.start(
                _signup_attempt(request),
                entry=entry_from_return_path(request.query_params.get("return_to")),
            )
            signature = _sign(
                f"signup:{key}".encode(), get_settings().web.session_secret
            )
            response.set_cookie(
                cookie_name(onboarding.COOKIE),
                f"{key}.{signature}",
                max_age=1800,
                httponly=True,
                secure=cookie_secure(),
                samesite="lax",
            )
        return response

    async def callback(request: Request) -> Response:
        """Bind the returning code to a principal and open a session.

        :param request: the incoming request, carrying ``code`` and
            ``state`` query params and the ``reef_oauth`` cookie
        :returns: 303 to the return path sealed at login (``/app`` unless a
            safe app path was asked for) with a session cookie on success; 400 on
            state mismatch, 403 if the email isn't invited, 502 on upstream
            failure
        """
        code = request.query_params.get("code")
        state = request.query_params.get("state")
        oauth_token = cookie_from_request(request, OAUTH_COOKIE)
        unsealed = (
            _unseal_oauth(oauth_token, secret=get_settings().web.session_secret)
            if oauth_token
            else None
        )
        if not code or not state or unsealed is None:
            return JSONResponse({"error": "oauth_state"}, status_code=400)
        stored_state, verifier, return_to = unsealed
        if not hmac.compare_digest(stored_state, state):
            return JSONResponse({"error": "oauth_state"}, status_code=400)

        client = _factories[id(mcp)]()
        redirect_uri = f"{get_settings().web.base_url}/api/auth/callback"
        try:
            access_token = await client.exchange(code, verifier, redirect_uri)
            claims = await client.userinfo(access_token)
        except OIDCError:
            return JSONResponse({"error": "oidc_upstream"}, status_code=502)

        try:
            async with transaction_scope():
                principal = await principal_from_claims(
                    claims, signup_attempt=_signup_attempt(request)
                )
                # Sealed into the cookie and compared on every later request,
                # so a bump ends this session. Read here rather than assumed
                # zero: a person who has revoked before is past zero, and a
                # cookie carrying the wrong epoch would be dead on arrival.
                epoch = await person_session_epoch(principal.person_id) or 0
                await arm(principal)
                device = await devices.create_device(principal, request, epoch)
        except AccessDenied:
            # principal_from_claims is deliberately untouched by the launch
            # exception: its rule stays "unknown subject, no allowlist row,
            # denied". Admission is a separate and explicit act, so a
            # misconfigured flag can never make this callback quietly mint
            # accounts -- the most it can do is offer a button.
            return _wall(claims, return_to)

        await _adopt_provider_picture(principal, claims)

        response = RedirectResponse(return_to, status_code=303)
        # A genuinely new session, so issued_at is left to default to now:
        # this is the one place that starts a renewal chain rather than
        # continuing one.
        set_session_cookie(
            response,
            principal,
            secure=cookie_secure(),
            sid=token_sid(access_token),
            epoch=epoch,
            device_id=device["id"],
        )
        clear_cookie(response, OAUTH_COOKIE)
        clear_cookie(response, OPEN_DOOR_COOKIE)
        clear_cookie(response, onboarding.COOKIE)
        return response

    async def logout(request: Request) -> Response:
        """End this browser's session and hand back the upstream logout URL.

        Legacy sessions are adopted under the same stable identity used on
        API requests, so their old copied cookies cannot resurrect access.
        The explicit Settings action handles signing out everywhere.
        """
        try:
            require_csrf(request)
        except CsrfRejected:
            return JSONResponse({"error": "csrf"}, status_code=403)
        body: dict = {"ok": True}
        session = session_from_request(request)
        if session is not None:
            async with transaction_scope():
                principal = Principal(person_id=session.person_id, email=session.email)
                await arm(principal)
                epoch = await person_session_epoch(session.person_id)
                if epoch == session.epoch:
                    try:
                        device = await devices.resolve_device(
                            principal, request, session
                        )
                    except Unauthenticated:
                        pass
                    else:
                        await devices.revoke_device(principal, device["id"])
        sid = session_sid(request)
        if sid:
            query = urlencode(
                {
                    "session_id": sid,
                    "return_to": (f"{get_settings().web.base_url}/app/signed-out"),
                }
            )
            body["logout_url"] = f"{WORKOS_LOGOUT_URL}?{query}"
        response = JSONResponse(body)
        clear_session_cookie(response)
        return response

    async def join(request: Request) -> Response:
        """Admit a verified stranger through the open door, if it is open.

        The launch exception's only entry point. Everything it needs arrives
        in the sealed cookie the wall set, because the caller has no session
        -- and everything it grants is checked here rather than there: the
        seats can run out while somebody reads the page, so the button is an
        offer, never authority.

        :param request: the incoming request; must carry the CSRF header and
            the sealed claims cookie
        :returns: ``{"ok": true}`` with a session cookie on success; 403 for
            a missing header, missing or defective claims, or a door that is
            shut or full
        """
        try:
            require_csrf(request)
        except CsrfRejected:
            return JSONResponse({"error": "csrf"}, status_code=403)
        sealed = cookie_from_request(request, OPEN_DOOR_COOKIE)
        unsealed = (
            unseal_join(sealed, secret=get_settings().web.session_secret)
            if sealed
            else None
        )
        if unsealed is None:
            return JSONResponse({"error": "no_claims"}, status_code=403)
        email, subject, display_name, return_to = unsealed

        async with transaction_scope():
            identity = await admit(email, subject, display_name)
            if identity is None:
                return JSONResponse({"error": "door_closed"}, status_code=403)
            principal = Principal(person_id=identity.person_id, email=identity.email)
            # Armed before onboarding, for the reason principal_from_claims
            # spells out: ensure_personal_space inserts a space and a
            # membership, and those inserts are checked against the armed
            # principal.
            await arm(principal)
            await ensure_personal_space(identity.person_id, identity.email)
            await onboarding.identify(principal, _signup_attempt(request), new=True)
            await signup_alerts.after_signup(principal)
            audit.record(audit.OPEN_DOOR_ADMITTED, actor=identity.person_id)
            epoch = await person_session_epoch(identity.person_id) or 0
            device = await devices.create_device(principal, request, epoch)

        response = JSONResponse({"ok": True, "return_to": safe_return_path(return_to)})
        set_session_cookie(
            response,
            principal,
            secure=cookie_secure(),
            epoch=epoch,
            device_id=device["id"],
        )
        # The claims have been spent. Leaving the cookie would let a second
        # POST run the whole admission again, which the unique index on
        # email would refuse -- as a 403 rather than anything worse, but a
        # spent credential should not outlive its use.
        clear_cookie(response, OPEN_DOOR_COOKIE)
        clear_cookie(response, onboarding.COOKIE)
        return response

    async def cancel_join(request: Request) -> Response:
        """Cancel this browser's pending consent without creating an account."""
        try:
            require_csrf(request)
        except CsrfRejected:
            return JSONResponse({"error": "csrf"}, status_code=403)
        response = JSONResponse({"ok": True})
        clear_cookie(response, OPEN_DOOR_COOKIE)
        clear_cookie(response, OAUTH_COOKIE)
        clear_cookie(response, onboarding.COOKIE)
        return response

    mcp.custom_route("/api/auth/join/cancel", methods=["POST"])(cancel_join)
    mcp.custom_route("/api/auth/login", methods=["GET"])(login)
    mcp.custom_route("/api/auth/callback", methods=["GET"])(callback)
    mcp.custom_route("/api/auth/join", methods=["POST"])(join)
    mcp.custom_route("/api/auth/logout", methods=["POST"])(logout)
