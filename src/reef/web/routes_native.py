"""Versioned native HTTP surface and browser-to-app sign-in handoff.

The native app keeps its verifier; only its S256 challenge visits the browser.
The callback carries state only. Credentials travel in POST responses and are
never put in a redirect. Short-lived grants use the existing encrypted volume
store. Consumption is serialized in the serving process, matching Reef's single
app process/volume deployment; multi-process serving needs an atomic shared store.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import re
from functools import lru_cache
from html import escape
from urllib.parse import urlencode, urlsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

from reef.access import Principal, arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.identity import person_session_epoch
from reef.models import BrowserSession
from reef.oauth_store import build_oauth_store
from reef.web import devices, native_session
from reef.web.oidc import _seal_oauth, _unseal_oauth
from reef.web.requests import Unauthenticated
from reef.web.routes_api import BadRequest, api
from reef.web.session import unseal

CALLBACK = "me.reefwith.ios.development://sign-in"
COLLECTION = "native-sign-in-v1"
_lock = asyncio.Lock()
_registered: set[int] = set()


@lru_cache(maxsize=1)
def grant_store():
    """Persist grants encrypted, without changing assistant OAuth collections."""
    settings = get_settings()
    if not settings.auth.oauth_store_dir or not settings.auth.jwt_signing_key:
        raise RuntimeError("Native grant storage is not configured")
    return build_oauth_store(
        settings.auth.oauth_store_dir, settings.auth.jwt_signing_key
    )


async def body(request: Request) -> dict:
    """Bound the small authentication payload before parsing it."""
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 4096:
            raise BadRequest("Sign-in request is too large.")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise BadRequest("Invalid sign-in request.") from None
    if not isinstance(value, dict):
        raise BadRequest("Invalid sign-in request.")
    return value


def public_request(value):
    """Validate the signed, ten-minute request (contains no account authority)."""
    if not isinstance(value, str) or len(value) > 2048:
        raise BadRequest("Start sign-in again.")
    decoded = _unseal_oauth(value, secret=native_session.secret("request"))
    if decoded is None:
        raise BadRequest("Start sign-in again.")
    state, challenge, _ = decoded
    return state, challenge, hashlib.sha256(value.encode()).hexdigest()


async def begin(request: Request):
    """Create a stateless request; unauthenticated callers allocate no storage."""
    try:
        settings = get_settings()
        origin = urlsplit(settings.web.base_url)
        if (
            not settings.web.session_secret
            or origin.scheme != "https"
            or not origin.hostname
            or origin.username is not None
            or origin.password is not None
            or origin.query
            or origin.fragment
            or origin.path not in ("", "/")
        ):
            raise RuntimeError("Native sign-in needs a configured HTTPS origin")
        grant_store()
    except (RuntimeError, ValueError):
        return JSONResponse({"error": "auth_unconfigured"}, status_code=503)
    try:
        data = await body(request)
        challenge, state = data.get("challenge"), data.get("state")
        if not isinstance(challenge, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{43}", challenge
        ):
            raise BadRequest("Invalid sign-in challenge.")
        if not isinstance(state, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{43,128}", state
        ):
            raise BadRequest("Invalid sign-in state.")
        token = _seal_oauth(state, challenge, secret=native_session.secret("request"))
        origin = get_settings().web.base_url.rstrip("/")
        return JSONResponse(
            {
                "request": token,
                "authorization_url": f"{origin}/app/native-connect?{urlencode({'request': token})}",
                "expires_in": 600,
            },
            headers={"Cache-Control": "no-store"},
        )
    except BadRequest as error:
        return JSONResponse(
            {"error": "bad_request", "detail": str(error)}, status_code=400
        )


async def consent(request, principal):
    """Show the account and require an explicit same-origin approval."""
    token = request.query_params.get("request")
    public_request(token)
    # The request contains only state and a public challenge, not credentials.
    encoded = json.dumps(token).replace("<", "\\u003c")
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in to Reef for iPhone</title>
<style>body{{font:17px system-ui;max-width:28rem;margin:10vh auto;padding:24px;color:#242422;background:#f8f6f1}}button{{font:inherit;padding:12px 20px;cursor:pointer}}p{{line-height:1.5}}</style>
<h1>Sign in to Reef for iPhone</h1><p>Continue as <strong>{escape(principal.email)}</strong>?</p><p>Only continue if you started this from the Reef app. You can revoke this iPhone in Settings.</p><button id="approve">Continue</button><p id="status" role="status"></p>
<script>document.getElementById('approve').onclick=async()=>{{const b=document.getElementById('approve');b.disabled=true;try{{const r=await fetch('/api/native/v1/approve',{{method:'POST',headers:{{'Content-Type':'application/json','X-Reef-Csrf':'1'}},body:JSON.stringify({{request:{encoded}}})}});if(!r.ok)throw Error();const v=await r.json();location.href=v.callback_url;}}catch{{document.getElementById('status').textContent='Sign-in did not finish. Return to Reef and try again.';b.disabled=false;}}}};</script></html>""",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        },
    )


async def authorize(request):
    """Use the existing AuthKit browser flow, without exporting its cookies."""
    response = await api(consent)(request)
    if response.status_code == 401:
        return RedirectResponse(
            "/api/auth/login?"
            + urlencode({"return_to": str(request.url.path) + "?" + request.url.query}),
            status_code=302,
        )
    return response


async def approve(request, principal):
    """Bind the request to a distinct remembered device after browser consent."""
    data = await body(request)
    state, challenge, key = public_request(data.get("request"))
    async with _lock:
        store = grant_store()
        existing = await store.get(key, collection=COLLECTION)
        if existing is not None and existing.get("person_id") != str(
            principal.person_id
        ):
            raise BadRequest("Start a new sign-in for this account.")
        if existing is None:
            async with transaction_scope():
                await arm(principal)
                row = await devices.create_device(
                    principal, request, request.state.device["epoch"]
                )
                await BrowserSession.update(
                    {
                        BrowserSession.label: "Reef for iPhone",
                        BrowserSession.remembered: True,
                    }
                ).where(BrowserSession.id == row["id"])
                row.update(label="Reef for iPhone", remembered=True)
            # Commit the device before publishing credentials to the app.
            await store.put(
                key,
                {
                    "person_id": str(principal.person_id),
                    "challenge": challenge,
                    "credentials": native_session.credentials(principal, row),
                },
                collection=COLLECTION,
                ttl=600,
            )
    return {"callback_url": CALLBACK + "?" + urlencode({"state": state})}


async def exchange(request):
    """Consume once using the verifier, not the public browser request alone."""
    try:
        data = await body(request)
        _, challenge, key = public_request(data.get("request"))
        verifier = data.get("verifier")
        if not isinstance(verifier, str) or not re.fullmatch(
            r"[A-Za-z0-9._~-]{43,128}", verifier
        ):
            raise BadRequest("Start sign-in again.")
        actual = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        if not hmac.compare_digest(challenge, actual):
            raise BadRequest("Start sign-in again.")
        async with _lock:
            store = grant_store()
            row = await store.get(key, collection=COLLECTION)
            if row is None or "credentials" not in row:
                raise BadRequest("Sign-in has expired or was already completed.")
            # Leave a marker so revisiting consent cannot recreate the grant.
            await store.put(
                key,
                {"consumed": True, "person_id": row["person_id"]},
                collection=COLLECTION,
                ttl=600,
            )
        # Issue fresh lifetimes at exchange, not at the earlier consent click.
        saved = unseal(
            row["credentials"]["refresh_token"].removeprefix(native_session.PREFIX),
            secret=native_session.secret("refresh"),
        )
        if saved is None:
            raise BadRequest("Start sign-in again.")
        principal = Principal(person_id=saved.person_id, email=saved.email)
        async with transaction_scope():
            if await person_session_epoch(principal.person_id) != saved.epoch:
                raise BadRequest("Device access has ended.")
            await arm(principal)
            try:
                device = await devices.resolve_device(principal, request, saved)
            except Unauthenticated:
                raise BadRequest("Device access has ended.") from None
            issued = native_session.credentials(principal, device)
        return JSONResponse(issued, headers={"Cache-Control": "no-store"})
    except BadRequest as error:
        return JSONResponse(
            {"error": "invalid_grant", "detail": str(error)},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )


async def refresh(request, principal):
    """Renew only while the original stored sign-in remains live."""
    return native_session.credentials(principal, request.state.device)


async def logout(request, principal):
    """Revoke both kinds of credentials, without signing out other devices."""
    await devices.revoke_device(principal, request.state.device["id"])
    return {"ok": True}


async def revoke(request, principal):
    """Use native device authority without reading unrelated browser cookies."""
    from uuid import UUID

    try:
        key = UUID(request.path_params["device_id"])
    except ValueError:
        raise BadRequest("That device could not be found.") from None
    await devices.revoke_device(principal, key)
    return {"ok": True, "signed_out": key == request.state.device["id"]}


async def put_engram(request, principal):
    """Native saves must carry the version they read, including zero on create."""
    from reef.web import routes_api as web

    data = await web._json_body(request)
    version = data.get("expected_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 0:
        raise BadRequest("Native saves require expected_version.")
    return await web._put_engram(request, principal)


async def upload(request, principal):
    """Use the person's upload route, never record a native action as an assistant."""
    from reef.web import routes_api as web

    if "idempotency-key" in request.headers:
        return JSONResponse(
            {
                "error": "unsupported_idempotency",
                "detail": "Durable upload keys are not supported by this API version yet.",
            },
            status_code=400,
        )
    return await web._add_file(request, principal)


def register_native_routes(mcp):
    """Expose explicit versioned routes, reusing existing permission handlers."""
    if id(mcp) in _registered:
        return
    _registered.add(id(mcp))
    from reef.web import routes_api as web

    prefix = "/api/native/v1"
    mcp.custom_route(prefix + "/sign-in", methods=["POST"])(begin)
    mcp.custom_route("/app/native-connect", methods=["GET"])(authorize)
    mcp.custom_route(prefix + "/approve", methods=["POST"])(
        api(approve, own_transactions=True)
    )
    mcp.custom_route(prefix + "/token", methods=["POST"])(exchange)
    mcp.custom_route(prefix + "/refresh", methods=["POST"])(
        api(refresh, native_kind="refresh")
    )
    mcp.custom_route(prefix + "/logout", methods=["POST"])(
        api(logout, native_kind="refresh")
    )
    for path, methods, handler in (
        ("/me", ["GET"], web._me),
        ("/me/storage", ["GET"], web._storage),
        ("/me/devices", ["GET"], web._devices),
        ("/me/devices/{device_id}", ["DELETE"], revoke),
        ("/index", ["GET"], web._index),
        ("/folders", ["GET"], web._list_folders),
        ("/items", ["GET"], web._list_items),
        ("/engrams/{space}/{path:path}", ["GET"], web._get_engram),
        ("/engrams/{space}/{path:path}", ["PUT"], put_engram),
        ("/files/{space}/{key:path}", ["GET"], web._open_file),
    ):
        mcp.custom_route(prefix + path, methods=methods)(
            api(handler, native_kind="access", retry_on_deadlock=True)
        )
    mcp.custom_route(prefix + "/spaces/{space}/files", methods=["POST"])(
        api(upload, native_kind="access", own_transactions=True)
    )
