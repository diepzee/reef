"""The JSON API: reads (``/api/me``, ``/api/index``, engram and file fetch),
writes (engram save), and space administration (create, invite, members,
removal).

Every route goes through :func:`api`, which opens the request's single
transaction, resolves the principal (including the dev fallback), enforces
CSRF on browser mutations, maps domain exceptions onto the Global Constraints
error table, and renews browser sessions on success. Binary CLI uploads use
verified bearer credentials instead of cookies.
"""

import asyncio
import base64
import binascii
import json
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, nullcontext
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode
from uuid import UUID

from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from reef import (
    calllog,
    dreams,
    filetext,
    folders,
    items,
    library,
    memory_settings,
    onboarding,
    thumbnails,
    usage,
    workload,
)
from reef.access import (
    AccessDenied,
    Principal,
    ReadOnlyMembership,
    alias_map,
    arm,
    resolve_space,
    resolve_writable_space,
)
from reef.account import delete_account_rows
from reef.appearance import AppearanceError, get_appearances, set_appearance
from reef.artifacts import (
    ArtifactRefused,
    artifacts_from,
    delete_artifact,
    get_artifact,
    versions_of,
)
from reef.attachments import S3ObjectStore, erase_objects, get_attachment
from reef.config import get_settings
from reef.context import build_index, latest_editors
from reef.db import (
    StorageLimitExceeded,
    TransactionBusy,
    retry_deadlock,
    transaction_scope,
)
from reef.engrams import (
    EngramNotFound,
    EngramTooLarge,
    InvalidPath,
    PrivateContentLeak,
    ProtectedPath,
    VersionConflict,
    delete_engram,
    get_engram,
    save_engram,
    validate_body,
)
from reef.export import build_full_dump, build_json_export, build_markdown_archive
from reef.gather_provenance import markings
from reef.graph import graph_things
from reef.home import home
from reef.identity import person_by_email, person_session_epoch, revoke_sessions
from reef.invitations import (
    INVITE_BUDGET,
    INVITE_WINDOW_DAYS,
    InviteBudgetExceeded,
    invite_to_reef,
    invites_left,
)
from reef.limits import FILENAME_CHARS, TAG_BATCH_WEB
from reef.links import RelationRefused
from reef.methods import MESSAGES, Caller, MethodError, outcome_of
from reef.methods.artifacts import read_artifact, undo_artifact
from reef.methods.capture import keep_file
from reef.methods.tagging import change_tags
from reef.models import (
    AccessKind,
    BrowserSession,
    CallLog,
    Engram,
    Membership,
    Person,
    Space,
)
from reef.relations import InvalidRelations, take_block
from reef.releasenotes import feed_as_json, is_unread, load_feed
from reef.spaces import (
    SpaceError,
    create_space,
    delete_space,
    invite,
    leave_space,
    member_roster,
    outside_model_settings,
    remove_member,
    rename_space,
    space_owner,
)
from reef.tags import TagsRefused, tags_in_use
from reef.web import devices
from reef.web.requests import (
    CsrfRejected,
    Unauthenticated,
    _DevFallback,
    clear_session_cookie,
    cookie_secure,
    has_session_cookie,
    principal_from_request,
    require_csrf,
    session_from_request,
    session_sid,
    set_session_cookie,
)
from reef.web.routes_auth import WORKOS_LOGOUT_URL

# Servers this module has registered routes on, so repeated calls (every
# test that wants a fresh app) don't append duplicate Starlette routes --
# mirrors the pattern in reef.web.routes_auth.
_registered: set[int] = set()
# Private response marker consumed by :func:`api`: an erased account must
# clear its session rather than receive the wrapper's usual sliding renewal.
_ACCOUNT_DELETED_HEADER = "x-reef-account-deleted"


class BadRequest(Exception):
    """Raised when a request's JSON body is malformed, absent, or mistyped.

    Every write handler raises this instead of reaching into the domain
    layer with untrusted shapes: :func:`api` maps it to a 400
    ``{"error": "bad_request", "detail": ...}`` so a bare int, a JSON syntax
    error, or a wrong-typed field never reaches ``save_engram`` or the
    database driver. The message becomes the ``detail`` and is shown to the
    person, so write it for them: name what is wrong and what would fix it.
    """


async def _json_body(request: Request) -> dict:
    """Parse a request's JSON body and require it to be an object.

    :param request: the incoming request
    :raises BadRequest: if the body is not valid JSON, or parses to
        anything other than a JSON object (a bare int, list, or string)
    :returns: the parsed body
    """
    try:
        payload = await request.json()
    except json.JSONDecodeError:
        raise BadRequest("request body is not valid JSON") from None
    if not isinstance(payload, dict):
        raise BadRequest("request body must be a JSON object")
    return payload


def _require_str(payload: dict, key: str) -> str:
    """Fetch a required string field from a parsed JSON body.

    :param payload: the parsed request body
    :param key: the field name
    :raises BadRequest: if the key is absent or not a string
    :returns: the field's value
    """
    if key not in payload or not isinstance(payload[key], str):
        raise BadRequest(f"{key!r} is required and must be a string")
    return payload[key]


def _optional_str(payload: dict, key: str) -> str | None:
    """Fetch an optional, nullable string field from a parsed JSON body.

    :param payload: the parsed request body
    :param key: the field name
    :raises BadRequest: if present and neither a string nor null
    :returns: the field's value, or None if absent or null
    """
    value = payload.get(key)
    if value is not None and not isinstance(value, str):
        raise BadRequest(f"{key!r} must be a string or null")
    return value


def _optional_tags(payload: dict, key: str = "tags") -> list[str] | None:
    """Fetch an optional, nullable list of tags from a parsed JSON body.

    :param payload: the parsed request body
    :param key: the field name
    :raises BadRequest: if present and not a list of strings
    :returns: the tag list, or None if absent or null
    """
    tags = payload.get(key)
    if tags is not None and (
        not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)
    ):
        raise BadRequest(f"{key!r} must be a list of strings or null")
    return tags


#: Refusals of a method in words for a person. The method's own messages speak
#: to an assistant, about "the person" and about tools.
_FOR_PEOPLE = {
    "invalid_filename": f"The file name is empty or longer than {FILENAME_CHARS} characters.",
    "invalid_mime": "Reef does not recognise this type of file.",
    "read_only": "You can read this space, but not change it.",
    "nothing_to_undo": "This is already the current version.",
    "no_such_version": "This version does not exist.",
    "tag_log": "Reef sets the tag log itself. You cannot add or remove it here.",
    "tag_refs": f"Choose 1 to {TAG_BATCH_WEB} things to tag.",
    "protected_path": "This engram belongs to Reef, so it cannot be tagged.",
    "use_instruct": "This engram belongs to Reef, so it cannot be tagged.",
    "version_conflict": "This was just changed. Reload the page and try again.",
    "private_content": (
        "That version holds text from your personal space, so it cannot come "
        "back in a shared one."
    ),
}


#: Bytes a form may hold besides its file: the other fields and the boundaries.
_FORM_ROOM = 100_000


def _optional_int(payload: dict, key: str) -> int | None:
    """Fetch an optional, nullable integer field from a parsed JSON body.

    Booleans are rejected even though ``bool`` is a subtype of ``int`` in
    Python -- a request body that means to send a version number never
    means ``true``/``false``.

    :param payload: the parsed request body
    :param key: the field name
    :raises BadRequest: if present and not an integer
    :returns: the field's value, or None if absent or null
    """
    value = payload.get(key)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise BadRequest(f"{key!r} must be an integer or null")
    return value


def _work_scope(
    request: Request,
    principal: Principal,
    handler: Callable,
    *,
    native_kind: str | None = None,
):
    """Keep recovery separate and classify polling without trusting caller hints."""
    from reef.web.workload import status_request

    if handler.__name__ == "_delete_account":
        return nullcontext()
    if native_kind == "refresh":
        from reef.web.routes_native import logout

        # Only authenticated self-revocation is recovery, never arbitrary writes.
        # The API wrapper has already checked the epoch and stored device.
        if handler is logout:
            return nullcontext()
    kind = (
        "export"
        if handler.__name__ in {"_export", "_dump"}
        else "status"
        if status_request(request, handler.__name__)
        else "work"
    )
    return workload.operation(principal, kind=kind)


def api(
    handler: Callable,
    *,
    retry_on_deadlock: bool = False,
    own_transactions: bool = False,
    bearer_only: bool = False,
    native_kind: str | None = None,
) -> Callable:
    """Wrap a handler with transaction, auth, CSRF, errors, and renewal.

    :param handler: async ``(request, principal) -> Response | dict``
    :param retry_on_deadlock: retry the complete request transaction once
    :param own_transactions: let file storage commit its own two transactions
    :param bearer_only: require the serving provider's verified bearer token,
        ignoring browser cookies and never creating or renewing a browser session
    :param native_kind: native access or refresh credential; no cookie fallback
    :returns: a Starlette-compatible endpoint
    """

    assert not (bearer_only and native_kind)

    async def endpoint(request: Request) -> Response:
        """Run ``handler`` inside the standard request pipeline.

        :param request: the incoming request
        :returns: the mapped response
        """
        bearer = None
        if bearer_only:
            from reef.web.routes_test_account import principal_from_bearer

            try:
                bearer = await principal_from_bearer(request)
            except AccessDenied:
                return JSONResponse({"error": "unauthenticated"}, status_code=401)
        elif not native_kind:
            try:
                require_csrf(request)
            except CsrfRejected:
                return JSONResponse({"error": "csrf"}, status_code=403)
        session = None if bearer_only or native_kind else session_from_request(request)
        if native_kind:
            from reef.web.native_session import from_request

            session = from_request(request, native_kind)

        async def run() -> tuple[Principal, int, Response | dict]:
            """Resolve identity and run the handler in a fresh transaction.

            :returns: the principal, session epoch and handler result
            """
            epoch = 0
            async with AsyncExitStack() as reservations:
                async with transaction_scope():
                    try:
                        if native_kind:
                            if session is None:
                                raise Unauthenticated
                            principal = Principal(
                                person_id=session.person_id, email=session.email
                            )
                        else:
                            principal = bearer or principal_from_request(request)
                    except _DevFallback as fallback:
                        identity = await person_by_email(fallback.email)
                        if identity is None:
                            raise Unauthenticated from None
                        principal = Principal(
                            person_id=identity.person_id, email=identity.email
                        )
                        # The cookie set below must carry the person's current
                        # epoch. Zero would be refused on the next request once
                        # the dev person has signed out, which bumps the epoch.
                        epoch = await person_session_epoch(principal.person_id) or 0
                    else:
                        # A validly-signed cookie can outlive both the person it
                        # names (deleted since sealing) and its own authority
                        # (revoked since sealing). One lookup answers both: None
                        # means the row is gone, and a moved-on epoch means every
                        # token sealed before the bump is finished.
                        if not bearer_only:
                            current = await person_session_epoch(principal.person_id)
                            if (
                                current is None
                                or session is None
                                or current != session.epoch
                            ):
                                raise Unauthenticated from None
                            epoch = current
                    # Armed before the handler rather than inside it, so a handler
                    # that reads an identity table sees the same principal every
                    # other query does. Handlers that call resolve_space re-arm
                    # with the identical value, which is a no-op.
                    await arm(principal)
                    if not bearer_only:
                        request.state.device = (
                            await devices.resolve_device(principal, request, session)
                            if session
                            else await devices.create_device(principal, request, epoch)
                        )
                    if not own_transactions:
                        await reservations.enter_async_context(
                            _work_scope(
                                request, principal, handler, native_kind=native_kind
                            )
                        )
                        result = await handler(request, principal)
                if own_transactions:
                    await reservations.enter_async_context(
                        _work_scope(
                            request, principal, handler, native_kind=native_kind
                        )
                    )
                    result = await handler(request, principal)
            return principal, epoch, result

        try:
            principal, epoch, result = (
                await retry_deadlock(run) if retry_on_deadlock else await run()
            )
        except (workload.WorkloadLimited, workload.WorkloadUnavailable) as error:
            from reef.web.workload import refusal

            return refusal(error)
        except TransactionBusy as error:
            return JSONResponse(
                {"error": "busy", "detail": str(error)}, status_code=409
            )
        except Unauthenticated:
            # A revoked browser must stop at Sign in, not silently exchange
            # its still-live provider session for fresh Reef access.
            return JSONResponse(
                {"error": "unauthenticated"},
                status_code=401,
                headers={"X-Reef-Session-Ended": "1"}
                if has_session_cookie(request) and not native_kind
                else {},
            )
        except BadRequest as error:
            # The message names the one thing the caller can act on -- the
            # size ceiling, the types accepted, the field that was missing.
            # Dropping it leaves a bare code that reads as a bug in the app
            # rather than as a rule, and the UI has nothing to show.
            return JSONResponse(
                {"error": "bad_request", "detail": str(error)}, status_code=400
            )
        except ReadOnlyMembership as error:
            return JSONResponse(
                {"error": "read_only", "detail": str(error)}, status_code=403
            )
        except AccessDenied:
            return JSONResponse({"error": "not_found"}, status_code=404)
        except folders.FolderError as error:
            return JSONResponse(
                {"error": "bad_request", "detail": str(error)}, status_code=400
            )
        except (RelationRefused, InvalidRelations) as error:
            detail = MESSAGES[error.code]
            if isinstance(error, RelationRefused):
                detail = f"{error.target}: {detail}"
            return JSONResponse(
                {"error": error.code, "detail": detail}, status_code=400
            )
        except TagsRefused as error:
            return JSONResponse(
                {"error": error.code, "detail": MESSAGES[error.code]}, status_code=400
            )
        except ArtifactRefused:
            # Only a deletion raises it here, for an artifact that is not there.
            return JSONResponse({"error": "not_found"}, status_code=404)
        except StorageLimitExceeded as error:
            return JSONResponse(
                {"error": "storage_limit", "detail": str(error)}, status_code=409
            )
        except MethodError as error:
            if error.code in ("artifact_not_found", "not_found", "unknown_space"):
                return JSONResponse({"error": "not_found"}, status_code=404)
            status = {
                "storage_limit": 409,
                "read_only": 403,
                "version_conflict": 409,
                "private_content": 409,
            }
            return JSONResponse(
                {
                    "error": error.code,
                    "detail": _FOR_PEOPLE.get(error.code, error.message),
                },
                status_code=status.get(error.code, 400),
            )
        except VersionConflict:
            return JSONResponse({"error": "version_conflict"}, status_code=409)
        except ProtectedPath:
            return JSONResponse({"error": "protected"}, status_code=403)
        except EngramNotFound:
            return JSONResponse({"error": "not_found"}, status_code=404)
        except PrivateContentLeak as error:
            # 409, not 403: the caller is entitled to write here, and the
            # content is theirs. What is refused is this route to it, and the
            # detail names the one that is open.
            return JSONResponse(
                {"error": "private_content", "detail": str(error)}, status_code=409
            )
        except EngramTooLarge as error:
            # 400 with the reason: it names something the caller can fix by
            # splitting the engram, and a bare "bad_request" reads as a bug in
            # the app rather than as a rule.
            return JSONResponse(
                {"error": "engram_too_large", "detail": str(error)}, status_code=400
            )
        except InvalidPath as error:
            # The detail names what is wrong with the path; the editor shows
            # it verbatim, so a generic 400 here would lose the only useful
            # part of the answer.
            return JSONResponse(
                {"error": "bad_request", "detail": str(error)}, status_code=400
            )
        except InviteBudgetExceeded as error:
            # 429 rather than 400: the request is well-formed and would
            # succeed later. The detail names the unlock date, and the UI
            # shows it verbatim -- a generic failure here reads as a bug.
            return JSONResponse(
                {"error": "invite_budget", "detail": str(error)}, status_code=429
            )
        except SpaceError as error:
            return JSONResponse(
                {"error": "space_error", "detail": str(error)}, status_code=400
            )
        response = result if isinstance(result, Response) else JSONResponse(result)
        if native_kind:
            response.headers["Cache-Control"] = "no-store"
            return response
        if bearer_only:
            return response
        if response.headers.get(_ACCOUNT_DELETED_HEADER) == "1":
            del response.headers[_ACCOUNT_DELETED_HEADER]
            clear_session_cookie(response)
        elif getattr(request.state, "end_session", False):
            clear_session_cookie(response)
        else:
            # issued_at is carried from the incoming cookie, never reset: a
            # renewal that restarts it makes the absolute ceiling unreachable
            # for exactly the session that most needs it, one being used
            # every day. See reef.web.session.
            set_session_cookie(
                response,
                principal,
                secure=cookie_secure(),
                sid=session.sid if session else None,
                issued_at=session.issued_at if session else None,
                epoch=epoch,
                device_id=request.state.device["id"],
                ttl_seconds=devices.cookie_lifetime(request.state.device),
            )
        return response

    return endpoint


async def _devices(request: Request, principal: Principal) -> dict:
    """List this person's active browser sessions."""
    return await devices.list_devices(principal, request.state.device)


async def _remember_device(request: Request, principal: Principal) -> dict:
    """Change persistence for this browser only, after explicit consent."""
    payload = await _json_body(request)
    if type(payload.get("remembered")) is not bool:
        raise BadRequest("Choose whether to remember this device.")
    row = request.state.device
    remembered = payload["remembered"]
    await BrowserSession.update({BrowserSession.remembered: remembered}).where(
        (BrowserSession.id == row["id"])
        & (BrowserSession.person_id == principal.person_id)
    )
    row["remembered"] = remembered
    # Turning it off after day 30 ends this sign-in immediately.
    if devices.cookie_lifetime(row) == 0:
        await devices.revoke_device(principal, row["id"])
        request.state.end_session = True
        return _device_signed_out(request)
    return await devices.list_devices(principal, row)


async def _revoke_device(request: Request, principal: Principal) -> dict:
    """Revoke one owned browser. Missing and foreign IDs reveal nothing."""
    try:
        key = UUID(request.path_params["device_id"])
    except ValueError:
        raise BadRequest("That device could not be found.") from None
    await devices.revoke_device(principal, key)
    current = key == request.state.device["id"]
    request.state.end_session = current
    return _device_signed_out(request) if current else {"ok": True, "signed_out": False}


async def _revoke_all_devices(request: Request, principal: Principal) -> dict:
    """End all browser sign-ins, including legacy cookies not yet seen."""
    await revoke_sessions(principal.person_id)
    request.state.end_session = True
    return _device_signed_out(request)


def _device_signed_out(request: Request) -> dict:
    """Clear the provider's current session too when leaving this browser."""
    result: dict = {"ok": True, "signed_out": True}
    sid = session_sid(request)
    if sid:
        query = urlencode(
            {
                "session_id": sid,
                "return_to": f"{get_settings().web.base_url}/app/signed-out",
            }
        )
        result["logout_url"] = f"{WORKOS_LOGOUT_URL}?{query}"
    return result


async def _storage(request: Request, principal: Principal) -> dict:
    """Show only this person's own storage totals, never another owner's."""
    from reef.storage import account_usage

    return await account_usage(principal)


async def _me(request: Request, principal: Principal) -> dict:
    """Return the logged-in person's identity.

    ``avatar`` is a URL rather than the bytes: the picture is read on every
    screen and changes almost never, so serving it from its own cacheable
    endpoint keeps it out of this payload. The ``v`` parameter is the byte
    length, which is enough to break a stale cache when the picture changes
    without leaking anything the owner does not already know.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: person id, email, display name, and avatar URL or None
    """
    person = await Person.objects().where(Person.id == principal.person_id).first()
    avatar = None
    if person is not None and person.avatar_bytes:
        avatar = f"/api/me/avatar?v={len(person.avatar_bytes)}"
    return {
        "person_id": str(principal.person_id),
        "email": principal.email,
        "display_name": person.display_name if person else "",
        "avatar": avatar,
        "view_origin": get_settings().web.view_origin or None,
    }


#: Ceiling on a stored avatar. Large enough for a retina-sized square from a
#: phone camera once the browser has downscaled it, small enough that keeping
#: it in the row rather than the object store stays obviously cheap.
AVATAR_MAX_BYTES = 512_000

#: Formats accepted for an avatar. Deliberately no SVG: it is a script
#: carrier, and this endpoint serves bytes back to a browser.
AVATAR_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})


async def _appearances(request: Request, principal: Principal) -> dict:
    """Return how this person has chosen to see each of their spaces.

    Its own endpoint rather than a field on ``/api/index``: the index is the
    MCP surface too, and how a space is tinted in one person's browser is not
    something an assistant should be handed.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: ``{"spaces": {slug: {color, glyph}}}``
    """
    return {"spaces": await get_appearances(principal)}


async def _connect_status(request: Request, principal: Principal) -> dict:
    """Say whether this person's assistant has used reef, for the Connect page.

    Read from the person's own call log rows, which only they can see. The
    page ticks its steps from this: ``connected`` once an assistant has made
    any call, ``started`` once it has made one after the newest file drop,
    or any call when there is no drop. Both times are set by the database
    clock (see :func:`reef.jumpstart.create`). ``tracked`` is false when the call log is off; nothing can be
    known then, and the page says nothing about waiting.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: ``tracked``, ``connected`` and ``started``
    """
    if not get_settings().calls.log:
        return {"tracked": False, "connected": False, "started": False}
    rows = await CallLog.raw(
        "SELECT (SELECT max(called_at) FROM call_log "
        "WHERE person_id = {} AND writer = 'assistant') AS last_call, "
        "(SELECT max(created_at) FROM jumpstart_batches "
        "WHERE person_id = {} AND removed_at IS NULL) AS last_drop",
        principal.person_id,
        principal.person_id,
    )
    last_call, last_drop = rows[0]["last_call"], rows[0]["last_drop"]
    connected = last_call is not None
    return {
        **await onboarding.feedback_status(principal),
        "tracked": True,
        "connected": connected,
        "started": connected and (last_drop is None or last_call > last_drop),
    }


async def _connect_feedback(request: Request, principal: Principal) -> dict:
    """Accept only a yes or no about the first recall."""
    body = await _json_body(request)
    if set(body) != {"useful"} or not isinstance(body["useful"], bool):
        raise BadRequest("Choose yes or no.")
    return {"recorded": await onboarding.respond(principal, body["useful"])}


async def _memory_settings(request: Request, principal: Principal) -> dict:
    """Return the authenticated person's memory choices and availability."""
    return await memory_settings.describe(principal)


async def _set_memory_settings(request: Request, principal: Principal) -> dict:
    """Update only supplied choices for the authenticated person.

    :raises BadRequest: if a key or value is not a supported choice
    """
    payload = await _json_body(request)
    try:
        return await memory_settings.update(principal, payload)
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc


async def _set_appearance(request: Request, principal: Principal) -> dict:
    """Record how this person wants to see one space.

    :param request: the incoming request, carrying the ``space`` path param
        and a JSON body with nullable ``color`` and ``glyph``
    :param principal: the authenticated person
    :raises BadRequest: if either name is not one of the offered choices
    :returns: the stored choice
    """
    space = await resolve_space(principal, request.path_params["space"])
    payload = await _json_body(request)
    try:
        return await set_appearance(
            principal,
            space.id,
            color=_optional_str(payload, "color"),
            glyph=_optional_str(payload, "glyph"),
        )
    except AppearanceError as exc:
        raise BadRequest(str(exc)) from exc


def _feed_path() -> Path:
    """Where the published feed lives.

    Under ``site/`` rather than ``docs/`` because the Dockerfile copies
    ``site`` and not ``docs`` -- a feed the running server cannot open
    would leave the panel permanently empty in production while passing
    every test locally.

    ``site_dir`` is a ``str`` on ``Settings``, so it is wrapped here the
    same way :mod:`reef.web.static` wraps it.

    :returns: the path to ``release-notes.json``
    """
    return Path(get_settings().web.site_dir) / "release-notes.json"


async def _release_notes(request: Request, principal: Principal) -> dict:
    """Return what shipped, and whether this person has read it.

    ``unread`` is computed here rather than in the browser so the rule
    exists once: the dot and the list it decorates are then answering the
    same question.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the entries, newest first, and the unread flag
    """
    entries = load_feed(_feed_path())
    person = await Person.objects().where(Person.id == principal.person_id).first()
    last_seen = person.last_seen_release if person else None
    return {**feed_as_json(entries), "unread": is_unread(entries, last_seen)}


async def _mark_release_notes_seen(request: Request, principal: Principal) -> dict:
    """Stamp this person as having read up to the newest entry.

    Stamps the newest *version* rather than a timestamp: the question asked
    on read is "is there something newer than what you saw", and a version
    answers it without depending on clocks agreeing.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the cleared flag
    """
    entries = load_feed(_feed_path())
    if entries:
        await Person.update({Person.last_seen_release: entries[0].version}).where(
            Person.id == principal.person_id
        )
    return {"unread": False}


async def _get_avatar(request: Request, principal: Principal) -> Response:
    """Serve the caller's own avatar bytes.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the image, or a 404 JSON response when none is set
    """
    person = await Person.objects().where(Person.id == principal.person_id).first()
    if person is None or not person.avatar_bytes:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return Response(
        bytes(person.avatar_bytes),
        media_type=person.avatar_mime or "application/octet-stream",
        # Immutable is safe because the URL carries the size as a cache key:
        # a different picture is a different URL.
        headers={"cache-control": "private, max-age=31536000, immutable"},
    )


async def _put_avatar(request: Request, principal: Principal) -> dict:
    """Replace the caller's avatar with a base64-encoded image.

    Base64 in JSON rather than multipart: every other write on this surface
    is JSON, the size ceiling is small enough that the ~33% encoding
    overhead does not matter, and it keeps the CSRF header requirement
    uniform across the API.

    :param request: the incoming request, carrying ``mime`` and ``data``
    :param principal: the authenticated person
    :raises BadRequest: for an unsupported type, undecodable data, or an
        image over :data:`AVATAR_MAX_BYTES`
    :returns: the new avatar URL
    """
    payload = await _json_body(request)
    mime = _require_str(payload, "mime")
    if mime not in AVATAR_MIMES:
        raise BadRequest(f"{mime!r} is not one of {', '.join(sorted(AVATAR_MIMES))}")
    try:
        raw = base64.b64decode(_require_str(payload, "data"), validate=True)
    except (binascii.Error, ValueError):
        raise BadRequest("'data' is not valid base64") from None
    if not raw:
        raise BadRequest("'data' decoded to no bytes")
    if len(raw) > AVATAR_MAX_BYTES:
        raise BadRequest(
            f"a picture may be at most {AVATAR_MAX_BYTES // 1000}kB; "
            f"this one is {len(raw) // 1000}kB"
        )
    await Person.update({Person.avatar_mime: mime, Person.avatar_bytes: raw}).where(
        Person.id == principal.person_id
    )
    return {"avatar": f"/api/me/avatar?v={len(raw)}"}


async def _delete_avatar(request: Request, principal: Principal) -> dict:
    """Drop the caller's avatar, falling the UI back to their initials.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the cleared avatar field
    """
    # An empty type, not null, records that the person chose to have no
    # picture, so sign-in does not bring the provider's picture back.
    await Person.update({Person.avatar_mime: "", Person.avatar_bytes: None}).where(
        Person.id == principal.person_id
    )
    return {"avatar": None}


async def _index(request: Request, principal: Principal) -> dict:
    """Return the index of everything the principal may see.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the index payload, as a plain dict, with how many ``people`` are
        in each space
    """
    payload = asdict(await build_index(principal))
    aliases = await alias_map(principal)
    people = Counter(
        aliases[row["space_id"]]
        for row in await Membership.select(Membership.space_id).where(
            Membership.space_id.is_in(list(aliases))
        )
    )
    for space in payload["spaces"]:
        space["people"] = people[space["alias"]]
    return payload


async def _engram_payload(space: str, engram: Engram) -> dict:
    """Shape an engram row into the JSON API's engram representation.

    Shared by the GET and PUT handlers so both carry the same fields,
    including the newest revision's author -- a one-engram batch through
    :func:`latest_editors`, resolved fresh on every request rather than
    denormalized onto the engram row.

    :param space: the space alias the engram was fetched through
    :param engram: the saved or fetched engram row
    :returns: the engram, shaped for the API response
    """
    editors = await latest_editors([engram.id])
    marked = await markings([engram], {engram.space_id: space})
    return {
        **({"dreaming": marked[engram.id]} if engram.id in marked else {}),
        "space": space,
        "path": engram.path,
        "title": engram.title,
        "tags": list(engram.tags),
        "body": engram.body,
        "version": engram.version,
        "updated": engram.updated_at.isoformat(),
        "last_editor": editors.get(engram.id),
    }


async def _get_engram(request: Request, principal: Principal) -> Response | dict:
    """Fetch a single engram by space and path.

    Read the exact stored name, including names created before path repair
    existed. Repairing first could hide an old mixed-case name or select a
    different engram. PUT checks the exact name first and repairs only a
    missing name; GET keeps returning 404 for that missing spelling.

    :param request: the incoming request, carrying ``space`` and ``path``
        path params
    :param principal: the authenticated person
    :returns: the engram as a dict, or a 404 JSON response if absent
    """
    space = request.path_params["space"]
    path = request.path_params["path"]
    engram = await get_engram(principal, space, path)
    if engram is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    await usage.record(principal, engram.id, AccessKind.WEB)
    made = (await artifacts_from(principal, [engram.id])).get(engram.id)
    payload = await _engram_payload(space, engram)
    return {**payload, **({"artifacts": made} if made else {})}


async def _get_artifact(request: Request, principal: Principal) -> Response | dict:
    """Fetch one artifact with its complete source, as data.

    :param request: the incoming request, carrying ``space`` and ``artifact``
        path params
    :param principal: the authenticated person
    :returns: what :func:`reef.methods.artifacts.read_artifact` returns, or a
        404 JSON response if absent
    """
    found = await read_artifact(
        principal,
        request.path_params["space"],
        request.path_params["artifact"],
        None,
        None,
        via=AccessKind.WEB,
    )
    if found:
        from reef.artifact_data import metadata

        found["data"] = await metadata(
            principal, artifact=request.path_params["artifact"]
        )
    return found or JSONResponse({"error": "not_found"}, status_code=404)


async def _artifact_versions(request: Request, principal: Principal) -> Response | dict:
    """List one artifact's versions, without their sources.

    :param request: the incoming request, carrying ``space`` and ``artifact``
        path params
    :param principal: the authenticated person
    :returns: ``versions``, newest first, or a 404 JSON response if absent
    """
    params = request.path_params
    found = await get_artifact(principal, params["space"], params["artifact"])
    if found is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return {"versions": await versions_of(found)}


async def _restore_artifact(request: Request, principal: Principal) -> dict:
    """Go back to an earlier version, which adds a new one.

    :param request: the incoming request, carrying ``space`` and ``artifact``
        path params and a JSON body with ``version``
    :param principal: the authenticated person
    :raises BadRequest: when ``version`` is missing or not a whole number
    :returns: what :func:`reef.methods.artifacts.undo_artifact` returns
    """
    version = _optional_int(await _json_body(request), "version")
    if version is None:
        raise BadRequest("version is required")
    return await undo_artifact(
        Caller(principal=principal, writer="person", session_id=None),
        request.path_params["space"],
        request.path_params["artifact"],
        version,
    )


async def _delete_artifact(request: Request, principal: Principal) -> dict:
    """Delete an artifact with all its versions.

    :param request: the incoming request, carrying ``space`` and ``artifact``
        path params
    :param principal: the authenticated person
    :returns: ``versions``, how many went with it
    """
    params = request.path_params
    deleted = await delete_artifact(principal, params["space"], params["artifact"])
    return {"versions": deleted}


async def _put_engram(request: Request, principal: Principal) -> dict:
    """Create or overwrite an engram from a JSON body.

    ``expected_version`` is optional: omitted or ``null`` means create or
    overwrite without an optimistic-lock check; an int enforces one, raising
    ``VersionConflict`` (mapped to 409 by :func:`api`) on a stale value.

    :param request: the incoming request, carrying ``space`` and ``path``
        path params and a JSON body with ``body`` and ``message`` required,
        and optional ``title``, ``tags``, ``expected_version``
    :param principal: the authenticated person
    :raises BadRequest: for malformed JSON, a non-object body, a missing
        ``body``/``message``, or any field of the wrong type
    :returns: the saved engram, shaped as in Task 4's GET
    """
    space = request.path_params["space"]
    path = request.path_params["path"]
    payload = await _json_body(request)
    body = _require_str(payload, "body")
    message = _require_str(payload, "message")
    title = _optional_str(payload, "title")
    tags = _optional_tags(payload)
    expected_version = _optional_int(payload, "expected_version")
    validate_body(path, body)
    body, relations = take_block(body)
    engram = await save_engram(
        principal,
        space,
        path,
        body,
        message=message,
        title=title,
        tags=tags,
        expected_version=expected_version,
        channel="person",
        relations=relations,
    )
    if "folder_id" in payload:
        # In this request's transaction: a bad destination rolls the save back.
        await folders.move_items(
            principal, [f"{space}/{engram.path}"], _move_target(payload)
        )
    return await _engram_payload(space, engram)


async def _delete_engram(request: Request, principal: Principal) -> dict:
    """Delete an engram and its history.

    :param request: the incoming request, carrying ``space`` and ``path``
        path params
    :param principal: the authenticated person
    :returns: the deleted path and the number of revisions removed
    """
    return await delete_engram(
        principal, request.path_params["space"], request.path_params["path"]
    )


async def _create_space(request: Request, principal: Principal) -> dict:
    """Create a shared space owned by the caller.

    :param request: the incoming request, carrying a JSON body with ``slug``
        required
    :param principal: the authenticated person
    :raises BadRequest: for malformed JSON, a non-object body, a missing
        ``slug``, or a non-string ``slug``
    :returns: the new space's alias and slug
    """
    payload = await _json_body(request)
    slug = _require_str(payload, "slug")
    space = await create_space(principal, slug)
    return {"alias": space.slug, "slug": space.slug}


async def _space_members(request: Request, principal: Principal) -> dict:
    """List a shared space's members and ownership.

    Email addresses go out only to the owner. The members panel that
    consumes this is owner-only in the frontend, and a non-owner member has
    no legitimate need to see other members' addresses, so a non-owner's
    roster keeps the same shape with each ``email`` blanked to ``""``
    rather than the field dropped.

    Each member carries a ``person_id`` and an ``avatar`` URL (or ``None``
    when they have chosen no picture), on the same reasoning as :func:`_me`:
    the bytes are served from their own cacheable endpoint rather than
    inlined here, and the ``v`` parameter is the byte length, which busts a
    stale cache when the picture changes without disclosing anything the
    viewer could not already fetch.

    :param request: the incoming request, carrying a ``space`` path param
    :param principal: the authenticated person
    :returns: member id/name/email/avatar records (email blank for
        non-owners), the owner's email, and whether the caller is the owner
    """
    slug = request.path_params["space"]
    space = await resolve_space(principal, slug)
    owner = await space_owner(space.id)
    is_owner = space.owner_person_id == principal.person_id
    # No blanking pass here any more: reef_roster returns an address only to
    # the space's owner, so the rule is applied by Postgres against the armed
    # principal rather than by this handler remembering to strip a field it
    # had already fetched.
    roster = await member_roster(space.id)
    return {
        "members": [
            {
                "person_id": str(member["person_id"]),
                "display_name": member["display_name"],
                "email": member["email"],
                "avatar": (
                    f"/api/spaces/{quote(slug)}/members/"
                    f"{member['person_id']}/avatar?v={member['avatar_len']}"
                    if member["avatar_len"] is not None
                    else None
                ),
            }
            for member in roster
        ],
        "owner_email": owner["email"] if owner else "",
        "is_owner": is_owner,
    }


async def _get_member_avatar(request: Request, principal: Principal) -> Response:
    """Serve a co-member's avatar bytes.

    The counterpart to :func:`_get_avatar`, which is scoped to the caller by
    construction and so can never show anybody else's face. Here the id is in
    the path and therefore tamperable, so the rule is not this handler's to
    enforce: ``reef_member_avatar`` returns rows only when the caller and the
    person asked about are both members of this space. A miss is a 404 whether
    the space is invisible, the person is not in it, or they simply have no
    picture -- the three are indistinguishable from outside, which is the
    point.

    :param request: the incoming request, carrying ``space`` and ``person``
        path params
    :param principal: the authenticated person
    :returns: the image, or a 404 JSON response
    """
    slug = request.path_params["space"]
    try:
        person_id = UUID(request.path_params["person"])
    except ValueError:
        return JSONResponse({"error": "not_found"}, status_code=404)
    space = await resolve_space(principal, slug)
    rows = await Person.raw(
        "SELECT * FROM reef_member_avatar({}, {})", space.id, person_id
    )
    if not rows:
        return JSONResponse({"error": "not_found"}, status_code=404)
    # Re-checked against the allowlist rather than trusted from the row.
    # ``_put_avatar`` is the only writer and already refuses anything else
    # (SVG above all, a script carrier), but this is the one endpoint that
    # serves one person's bytes to *another* person's browser, so a stored
    # value that ever escaped that check must not become an active type here.
    mime = rows[0]["avatar_mime"]
    return Response(
        bytes(rows[0]["avatar_bytes"]),
        media_type=mime if mime in AVATAR_MIMES else "application/octet-stream",
        headers={
            # Private, not public: a shared cache must never hand one
            # person's face to a viewer who is not in the space. Immutable is
            # safe because the URL carries the size, so a different picture
            # is a different URL.
            "cache-control": "private, max-age=31536000, immutable",
            "x-content-type-options": "nosniff",
        },
    )


async def _invite(request: Request, principal: Principal) -> dict:
    """Invite an email address into a shared space the caller owns.

    :param request: the incoming request, carrying a ``space`` path param
        and a JSON body with ``email`` required and ``display_name`` optional
    :param principal: the authenticated person
    :raises BadRequest: for malformed JSON, a non-object body, a missing
        ``email``, or any field of the wrong type
    :returns: the invite outcome, including the disclosure text the UI must
        show
    """
    slug = request.path_params["space"]
    payload = await _json_body(request)
    email = _require_str(payload, "email")
    display_name = _optional_str(payload, "display_name")
    return await invite(principal, slug, email, display_name)


async def _invited_space(request: Request, principal: Principal) -> Response | dict:
    """Say what the caller calls the space an invitation link names.

    The link carries the space's id, because the name is each member's own.
    This turns the id back into the caller's name for it -- and only for a
    member. Everybody else gets the same 404 whether the space exists or
    not, so the link tells a stranger nothing: not that there is a space,
    not who is in it, not who was invited.

    :param request: the incoming request, carrying a ``space_id`` path param
    :param principal: the authenticated person
    :returns: ``{"space": name}`` for a member, otherwise a 404 JSON response
    """
    not_found = JSONResponse({"error": "not_found"}, status_code=404)
    try:
        space_id = UUID(request.path_params["space_id"])
    except ValueError:
        return not_found
    membership = (
        await Membership.objects()
        .where(
            Membership.person_id == principal.person_id,
            Membership.space_id == space_id,
        )
        .first()
    )
    if membership is None:
        return not_found
    return {"space": membership.alias}


async def _invite_to_reef(request: Request, principal: Principal) -> dict:
    """Invite someone to reef itself, without granting any space.

    Deliberately not under ``/api/spaces/…`` — this invite belongs to no
    space, which is the whole point of it.

    :param request: the incoming request, carrying a JSON body with ``email``
        required and ``display_name`` optional
    :param principal: the authenticated person
    :raises BadRequest: for malformed JSON, a missing ``email``, or a field
        of the wrong type
    :raises InviteBudgetExceeded: if the caller's budget is spent
    :returns: the invite outcome, including the relay text the UI must show
    """
    payload = await _json_body(request)
    email = _require_str(payload, "email")
    display_name = _optional_str(payload, "display_name")
    return await invite_to_reef(principal, email, display_name)


async def _invites_left(request: Request, principal: Principal) -> dict:
    """Report how many reef invites the caller has left.

    Lets the UI show the remaining budget before someone types an address,
    rather than only discovering the ceiling by hitting it.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the remaining count and the ceiling it counts down from
    """
    return {
        "invites_left": await invites_left(principal),
        "budget": INVITE_BUDGET,
        "window_days": INVITE_WINDOW_DAYS,
    }


async def _remove_member(request: Request, principal: Principal) -> dict:
    """Remove a member from a shared space the caller owns.

    :param request: the incoming request, carrying ``space`` and ``email``
        path params
    :param principal: the authenticated person
    :returns: the removal outcome
    """
    slug = request.path_params["space"]
    email = request.path_params["email"]
    return await remove_member(principal, slug, email)


async def _rename_space(request: Request, principal: Principal) -> dict:
    """Change what the caller calls a space, for the caller only.

    :param request: the incoming request, carrying a ``space`` path param and
        a JSON body with ``name`` required
    :param principal: the authenticated person
    :raises BadRequest: for a malformed body or a missing ``name``
    :returns: the old and new names
    """
    payload = await _json_body(request)
    return await rename_space(
        principal, request.path_params["space"], _require_str(payload, "name")
    )


async def _space_settings(request: Request, principal: Principal) -> dict:
    """Read or change the owner's outside AI permission.

    :param request: a space settings request
    :param principal: the authenticated person
    :returns: the current permission and owner flag
    :raises BadRequest: if permission is not a JSON boolean
    """
    allow = None
    if request.method == "PUT":
        payload = await _json_body(request)
        if (
            not isinstance(payload, dict)
            or type(payload.get("allow_outside_model")) is not bool
        ):
            raise BadRequest("Choose whether to allow outside AI.")
        allow = payload["allow_outside_model"]
    return await outside_model_settings(principal, request.path_params["space"], allow)


async def _leave_space(request: Request, principal: Principal) -> dict:
    """Leave a shared space, handing it on if the caller owned it.

    :param request: the incoming request, carrying a ``space`` path param
    :param principal: the authenticated person
    :returns: the departure outcome, naming any successor
    """
    return await leave_space(principal, request.path_params["space"])


async def _delete_space(request: Request, principal: Principal) -> Response:
    """Destroy a shared space the caller owns and is alone in.

    Guarded the way account deletion is: a typed confirmation in the body, so
    a stray DELETE cannot take a space down. The name has to match the space
    being destroyed rather than a constant, because the mistake worth
    catching here is deleting the wrong one.

    :param request: the incoming request, carrying a ``space`` path param
    :param principal: the authenticated person
    :raises BadRequest: if the typed confirmation does not name this space
    :returns: the deletion outcome, with the bytes erased after the response
    """
    slug = request.path_params["space"]
    payload = await _json_body(request)
    if payload.get("confirmation") != slug:
        raise BadRequest("deleting a space requires its name as confirmation")
    outcome = await delete_space(principal, slug)
    keys = outcome.pop("file_keys", [])
    # The transaction commits as this handler returns, so the bytes are erased
    # from the background task rather than here -- the same shape the account
    # deletion route uses, and for the same reason.
    return JSONResponse(outcome, background=BackgroundTask(erase_objects, keys))


async def _open_file(request: Request, principal: Principal) -> Response:
    """Send the browser to a file that the person opens or downloads.

    :param request: the incoming request, as :func:`_get_file` takes it
    :param principal: the authenticated person
    :returns: what :func:`_get_file` returns
    """
    return await _get_file(request, principal, opened=True)


async def _get_file(
    request: Request, principal: Principal, *, opened: bool = False
) -> Response:
    """Redirect to a signed URL for a stored file, after checking visibility.

    By itself this serves the pictures inside an engram. Showing one is part
    of reading that engram, not a use of the file.

    :param request: the incoming request, carrying ``space`` and ``key``
        path params
    :param principal: the authenticated person
    :param opened: record that the person used the file
    :returns: a 302 redirect to the signed URL, or 404 if not visible
    """
    space = request.path_params["space"]
    key = request.path_params["key"]
    attachment = await get_attachment(principal, space, key)
    if attachment is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    if opened:
        await usage.record(principal, attachment.id, AccessKind.WEB, kind="file")
    settings = get_settings()
    url = await S3ObjectStore().signed_url(
        key,
        settings.files.signed_url_ttl_seconds,
        mime=attachment.mime,
        filename=attachment.filename or key.rsplit("/", 1)[-1],
    )
    return RedirectResponse(url, status_code=302)


async def _file_metadata(request: Request, principal: Principal) -> Response:
    """Describe one currently accessible file without recording an open.

    Resolve the exact space/key, using the same metadata as the list. Missing
    files and missing access have the same response, including cache policy.
    """
    params = request.query_params
    headers = {"Cache-Control": "no-store"}
    try:
        attachment = await get_attachment(
            principal, params.get("space", ""), params.get("key", "")
        )
    except AccessDenied:
        attachment = None
    if attachment is None:
        return JSONResponse({"error": "not_found"}, status_code=404, headers=headers)
    described = await library.describe_files(
        [attachment.id],
        {attachment.space_id: params["space"]},
        await folders.folder_paths([attachment.space_id]),
    )
    if attachment.id not in described:
        return JSONResponse({"error": "not_found"}, status_code=404, headers=headers)
    return JSONResponse(described[attachment.id], headers=headers)


async def _file_text(request: Request, principal: Principal) -> dict | Response:
    """Give one page of the text read from a file, for the preview panel.

    Query parameters, because a file's key holds slashes: ``space``, ``key``
    and ``page`` (from 1, default 1).

    :param request: the incoming request
    :param principal: the authenticated person
    :returns: ``page``, ``pages`` and ``text``; 404 when the file is not
        visible, 400 when ``page`` is not a whole number
    """
    params = request.query_params
    try:
        number = int(params.get("page", "1"))
    except ValueError:
        return JSONResponse({"error": "bad_page"}, status_code=400)
    found = await library.read_page(
        principal, params.get("space", ""), params.get("key", ""), number
    )
    if found is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return found


async def _file_thumbnail(request: Request, principal: Principal) -> Response:
    """Serve a file's thumbnail, after checking visibility.

    The thumbnail is a WebP Reef made itself, so it is shown in place, also
    for a PDF.

    :param request: the incoming request, with ``space`` and ``key`` as
        query parameters
    :param principal: the authenticated person
    :returns: the picture, or 404 when the file is not visible or has no
        thumbnail
    """
    params = request.query_params
    key = await library.thumbnail_key(
        principal, params.get("space", ""), params.get("key", "")
    )
    if key is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return Response(
        await S3ObjectStore().get(key),
        media_type=thumbnails.MIME,
        headers={
            "cache-control": "private, max-age=31536000, immutable",
            "vary": "Cookie",
        },
    )


def _download(content: bytes, filename: str, media_type: str) -> Response:
    """Return bytes as a private browser download."""
    return Response(
        content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


async def _export(request: Request, principal: Principal) -> Response:
    """Download current content as Markdown ZIP or JSON.

    ``scope=all`` exports every accessible space; any other value is resolved
    as one space alias through the same access checks as engram reads.

    POST, not GET, and the options travel in the body. Two reasons, both
    about what a GET is: it is reachable by navigation, so a hostile engram
    could point a logged-in reader's browser at this route and trigger a
    drive-by download of their whole reef -- the attacker cannot read the
    bytes cross-origin, but the file lands on the victim's disk, and the
    ``Lax`` session cookie is sent on exactly that kind of top-level
    navigation. And a GET puts space names, which are the user's own words,
    into request lines that proxies and access logs keep. As a POST the
    route needs the ``X-Reef-Csrf`` header, which no cross-origin navigation
    or form can set.

    :param request: the incoming request; ``scope`` and ``format`` come from
        the JSON body
    :param principal: the authenticated person
    :raises BadRequest: for a malformed body or an unknown format
    :returns: the archive as a private download
    """
    payload = await _json_body(request)
    export_format = _optional_str(payload, "format") or "markdown"
    scope = _optional_str(payload, "scope") or "all"
    alias = None if scope == "all" else scope
    name = "all-spaces" if alias is None else alias
    if export_format == "markdown":
        return _download(
            await build_markdown_archive(principal, alias),
            f"reef-{name}-markdown.zip",
            "application/zip",
        )
    if export_format == "json":
        return _download(
            await build_json_export(principal, alias),
            f"reef-{name}.json",
            "application/json",
        )
    raise BadRequest("'format' must be 'markdown' or 'json'")


async def _dump(request: Request, principal: Principal) -> Response:
    """Download every portable datum visible to the principal as one ZIP.

    POST for the reason :func:`_export` sets out, and more sharply: this is
    the single request that returns a person's entire reef, engram bodies and
    file bytes included.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: the complete archive as a private download
    """
    return _download(
        await build_full_dump(principal),
        "reef-my-data.zip",
        "application/zip",
    )


async def _delete_account(request: Request, principal: Principal) -> Response:
    """Permanently erase an account after two explicit request guards."""
    payload = await _json_body(request)
    if (
        payload.get("acknowledge_shared") is not True
        or payload.get("confirmation") != "DELETE"
    ):
        raise BadRequest("account deletion requires acknowledgement and DELETE")

    deletion = await delete_account_rows(principal)
    body = {
        "deleted": True,
        "deleted_spaces": deletion.deleted_spaces,
        "transferred_spaces": deletion.transferred_spaces,
    }
    sid = session_sid(request)
    if sid:
        query = urlencode(
            {
                "session_id": sid,
                "return_to": (
                    f"{get_settings().web.base_url}/app/signed-out?deleted=1"
                ),
            }
        )
        body["logout_url"] = f"{WORKOS_LOGOUT_URL}?{query}"
    response = JSONResponse(
        body,
        background=BackgroundTask(erase_objects, deletion.file_keys),
    )
    response.headers[_ACCOUNT_DELETED_HEADER] = "1"
    return response


async def _list_items(request: Request, principal: Principal) -> dict:
    """List engrams, files and artifacts together, or search them.

    :param request: the incoming request, with optional ``space``, ``q``,
        ``kind``, ``folder``, ``scope``, ``only``, ``sort``, ``limit`` and ``offset``
    :param principal: the authenticated person
    :raises BadRequest: when one of them cannot be read
    :returns: what :func:`reef.items.list_items` returns
    """
    params = request.query_params
    try:
        limit = int(params.get("limit", "50"))
        offset = int(params.get("offset", "0"))
    except ValueError:
        raise BadRequest("'limit' and 'offset' must be numbers") from None
    if limit < 1 or offset < 0:
        raise BadRequest("'limit' or 'offset' is out of range")
    kind = params.get("kind") or None
    if kind is not None and kind not in items.KINDS:
        raise BadRequest(f"'kind' must be one of {', '.join(items.KINDS)}")
    sort = params.get("sort") or "newest"
    if sort not in items.SORTS:
        raise BadRequest(f"'sort' must be one of {', '.join(items.SORTS)}")
    only = params.get("only") or None
    if only is not None and only not in items.ONLY:
        raise BadRequest(f"'only' must be one of {', '.join(items.ONLY)}")
    folder = params.get("folder") or None
    if folder not in (None, folders.UNSORTED):
        try:
            UUID(folder)
        except ValueError:
            raise BadRequest("'folder' must be a folder id or 'unsorted'") from None
    scope = params.get("scope", "subtree")
    if scope not in ("subtree", "direct"):
        raise BadRequest("'scope' must be 'subtree' or 'direct'")
    # People who open the website may never load the assistant's index.
    from reef import workload

    active = workload.current()
    status_poll = (
        active is not None and active.id is not None and active.kind == "status"
    )
    if not status_poll and not offset and await thumbnails.lacking(principal, limit=1):
        await filetext.request_backfill(principal)
    return await items.list_items(
        principal,
        space=params.get("space") or None,
        query=params.get("q", ""),
        kind=kind,
        folder=folder,
        direct=scope == "direct",
        only=only,
        sort=sort,
        limit=limit,
        offset=offset,
    )


def _folder_id_param(request: Request) -> UUID:
    """Parse ``folder_id`` from the request path, treating non-UUIDs as 404.

    :param request: the incoming request
    :raises AccessDenied: when ``folder_id`` is not a valid UUID
    :returns: parsed folder UUID
    """
    try:
        return UUID(request.path_params["folder_id"])
    except ValueError:
        raise AccessDenied("folder not found") from None


def _parse_body_uuid(value: str | None, field: str) -> UUID | None:
    """Parse a nullable UUID field from a JSON body.

    :param value: optional string from the body
    :param field: field name for error text
    :raises BadRequest: when ``value`` is non-null and not a valid UUID
    :returns: parsed UUID, or None when ``value`` is None or empty
    """
    if value is None or value == "":
        return None
    try:
        return UUID(value)
    except ValueError:
        raise BadRequest(f"{field!r} must be a folder id or null") from None


async def _list_folders(request: Request, principal: Principal) -> dict:
    """List the person's folders per space, counting files and artifacts.

    :param request: the incoming request, with optional ``space`` query param
    :param principal: the authenticated person
    :returns: ``{"spaces": [...], "max_file_bytes": ...}``; the app refuses
        a larger file before it sends it
    """
    space = request.query_params.get("space") or None
    listed = await folders.list_folders(principal, space=space)
    from reef.storage import account_usage

    aliases = await alias_map(principal)
    owned = await Space.select(Space.id).where(
        Space.owner_person_id == principal.person_id
    )
    usage = await account_usage(principal)
    return {
        **listed,
        "max_file_bytes": get_settings().files.max_bytes,
        "storage": {
            **usage,
            "owned_spaces": [
                aliases[row["id"]] for row in owned if row["id"] in aliases
            ],
        },
    }


async def _create_folder(request: Request, principal: Principal) -> dict:
    """Create a folder inside a space, optionally nested under ``parent_id``.

    :param request: JSON request with ``space`` and ``name`` required and
        optional nullable ``parent_id``
    :param principal: the authenticated person
    :raises BadRequest: when required fields are missing or mistyped
    :returns: the created folder dict
    """
    payload = await _json_body(request)
    space = _require_str(payload, "space")
    name = _require_str(payload, "name")
    parent_id = _parse_body_uuid(_optional_str(payload, "parent_id"), "parent_id")
    return await folders.create_folder(principal, space, name, parent_id=parent_id)


async def _update_folder(request: Request, principal: Principal) -> dict:
    """Rename a folder and/or move it under another parent in its space.

    :param request: JSON request carrying ``name`` and/or ``parent_id``
    :param principal: the authenticated person
    :raises BadRequest: when neither field is provided or types are invalid
    :returns: the updated folder dict
    """
    folder_id = _folder_id_param(request)
    payload = await _json_body(request)
    name: str | None = None
    if "name" in payload:
        name = _require_str(payload, "name")
    move_parent = "parent_id" in payload
    parent_id: UUID | None = None
    if move_parent:
        raw_parent = _optional_str(payload, "parent_id")
        if raw_parent == "":
            raise BadRequest("'parent_id' must be a folder id or null")
        parent_id = _parse_body_uuid(raw_parent, "parent_id")
    if name is None and not move_parent:
        raise BadRequest("Provide a new name or parent folder.")
    return await folders.update_folder(
        principal,
        folder_id,
        name=name,
        parent_id=parent_id,
        move_parent=move_parent,
    )


async def _delete_folder(request: Request, principal: Principal) -> dict:
    """Delete a folder and move what it and its subfolders hold to Unsorted.

    :param request: request carrying ``folder_id`` path param
    :param principal: the authenticated person
    :returns: deletion summary with ``moved_to_unsorted``
    """
    return await folders.delete_folder(principal, _folder_id_param(request))


def _move_target(payload: dict) -> UUID | None:
    """Read which folder to move to from a JSON body.

    :param payload: the body, with ``folder_id``: a folder UUID string,
        ``"unsorted"`` or null
    :raises BadRequest: when it is missing or mistyped
    :returns: the folder, or None for Unsorted
    """
    if "folder_id" not in payload:
        raise BadRequest("'folder_id' is required")
    raw_folder = _optional_str(payload, "folder_id")
    if raw_folder is None or raw_folder == folders.UNSORTED:
        return None
    if raw_folder == "":
        raise BadRequest("'folder_id' must be a folder id or null")
    return _parse_body_uuid(raw_folder, "folder_id")


async def _bounded(request: Request, maximum: int) -> AsyncIterator[bytes]:
    """Pass a request's body on, and stop once it is too large.

    :param request: the incoming request, with or without a stated length
    :param maximum: the most bytes to accept
    :returns: the body, piece by piece
    :raises MultiPartException: as soon as more has arrived, so the parser
        closes any temporary files before the error becomes a 400 response
    """
    seen = 0
    async for chunk in request.stream():
        seen += len(chunk)
        if seen > maximum:
            limit = get_settings().files.max_bytes
            raise MultiPartException(f"Reef keeps files of at most {limit:,} bytes.")
        yield chunk


async def _add_file(request: Request, principal: Principal) -> dict:
    """Keep one file a person chose, in one of their spaces.

    :param request: a form with ``file`` and optional ``description``,
        ``folder`` (a path), ``engram`` (a path) and ``tags``
    :param principal: the authenticated person
    :returns: what :func:`reef.methods.capture.keep_file` returns
    :raises BadRequest: when no file was sent, or more than Reef keeps
    """
    space = request.path_params["space"]
    # Before the bytes: who may not write here need not send them.
    async with transaction_scope():
        await resolve_writable_space(principal, space)
    maximum = get_settings().files.max_bytes
    declared = request.headers.get("content-length", "")
    if declared.isdecimal():
        maximum = min(maximum, int(declared))
    await workload.upload(principal, maximum)
    body = _bounded(request, get_settings().files.max_bytes + _FORM_ROOM)
    try:
        form = await MultiPartParser(
            request.headers, body, max_files=1, max_fields=100
        ).parse()
    except MultiPartException as error:
        raise BadRequest(error.message) from None
    except (ValueError, KeyError):
        raise BadRequest("Send a form with one file.") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise BadRequest("Send a form with one file.")
        name = file.filename or ""

        def text(field: str) -> str:
            """Read one text field.

            :param field: its name
            :returns: its text without outer spaces, or nothing
            """
            value = form.get(field)
            return value.strip() if isinstance(value, str) else ""

        request.state.upload_reason = text("reason")
        return await keep_file(
            principal,
            space,
            await file.read(),
            filename=name,
            mime=file.content_type or "application/octet-stream",
            description=text("description") or name,
            engram=text("engram") or None,
            folder=text("folder") or None,
            folder_id=_move_target({"folder_id": text("folder_id")})
            if text("folder_id")
            else None,
            tags=[tag for tag in form.getlist("tags") if isinstance(tag, str)],
        )
    finally:
        await form.close()


async def _upload_file(request: Request, principal: Principal) -> dict:
    """Keep the CLI's private call history when bytes arrive outside MCP.

    :param request: a binary form from an authenticated CLI
    :param principal: the provider-verified identity
    :returns: the stored file, with the same shape as store_file
    """
    started = time.perf_counter()
    outcome, returned = "ok", 0
    cancelled = False
    try:
        result = await _add_file(request, principal)
        returned = 1
    except asyncio.CancelledError:
        cancelled = True
        raise
    except Exception as error:
        outcome = outcome_of(error)
        raise
    finally:
        if not cancelled:
            await calllog.record(
                principal,
                session_id=None,
                writer="assistant",
                method="store_file",
                reason=getattr(request.state, "upload_reason", ""),
                duration_ms=round((time.perf_counter() - started) * 1000),
                returned=returned,
                outcome=outcome,
            )
    await onboarding.successful_call(principal, False)
    return result


async def _move_items(request: Request, principal: Principal) -> dict:
    """Move a mixed selection in one transaction."""
    payload = await _json_body(request)
    refs = payload.get("refs")
    if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        raise BadRequest("'refs' must be a list of item references")
    return await folders.move_items(principal, refs, _move_target(payload))


async def _move_files(request: Request, principal: Principal) -> dict:
    """Move one or many files to a folder or to Unsorted in one transaction.

    :param request: JSON request with ``keys`` (list of strings) and
        ``folder_id`` (folder UUID string, ``"unsorted"``, or null)
    :param principal: the authenticated person
    :raises BadRequest: when ``keys`` or ``folder_id`` is missing or mistyped
    :returns: ``{"moved": count, "folder": folder_or_none}``
    """
    payload = await _json_body(request)
    keys = payload.get("keys")
    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise BadRequest("'keys' must be a list of file keys")
    return await folders.move_files(principal, keys, _move_target(payload))


async def _move_artifacts(request: Request, principal: Principal) -> dict:
    """Move one or many artifacts to a folder or to Unsorted in one transaction.

    :param request: JSON request with ``artifacts`` (a list of ids) and
        ``folder_id`` (folder UUID string, ``"unsorted"``, or null)
    :param principal: the authenticated person
    :raises BadRequest: when either is missing or mistyped
    :returns: ``{"moved": count, "folder": folder_or_none}``
    """
    payload = await _json_body(request)
    raw = payload.get("artifacts")
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise BadRequest("'artifacts' must be a list of artifact ids")
    try:
        artifact_ids = [UUID(item) for item in raw]
    except ValueError:
        raise BadRequest("'artifacts' must be a list of artifact ids") from None
    return await folders.move_artifacts(principal, artifact_ids, _move_target(payload))


async def _list_tags(request: Request, principal: Principal) -> dict:
    """List the tags in use, to offer them to somebody who types one.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: ``tags``: per space that has any, its tags with the most used first
    """
    aliases = await alias_map(principal)
    used = await tags_in_use()
    return {"tags": {aliases[space]: used[space] for space in used if space in aliases}}


async def _home(request: Request, principal: Principal) -> dict:
    """Gather what Home shows.

    :param request: the incoming request, with ``since``: when yesterday began
        for the reader, whose time zone the server does not know
    :param principal: the authenticated person
    :raises BadRequest: when ``since`` is not a time with a zone
    :returns: what :func:`reef.home.home` returns
    """
    try:
        since = datetime.fromisoformat(request.query_params.get("since", ""))
        if since.tzinfo is None:
            raise ValueError("no time zone")
        # The database keeps local time.
        since = since.astimezone().replace(tzinfo=None)
    except (ValueError, OverflowError):
        raise BadRequest("'since' must be an ISO 8601 time with a zone") from None
    return await home(principal, since)


async def _graph(request: Request, principal: Principal) -> dict:
    """List what the graph shows besides the engrams in the index.

    :param request: the incoming request, unused
    :param principal: the authenticated person
    :returns: what :func:`reef.graph.graph_things` returns
    """
    return await graph_things(principal)


async def _change_tags(request: Request, principal: Principal) -> dict:
    """Add tags to engrams, files and artifacts, and take tags off, all or nothing.

    :param request: JSON request with ``refs`` (as the assistant's tools give
        them), and ``add`` and ``remove`` (lists of tags, each optional)
    :param principal: the authenticated person
    :raises BadRequest: when one of them is mistyped
    :returns: what :func:`reef.methods.tagging.change_tags` returns
    """
    payload = await _json_body(request)
    return await change_tags(
        Caller(principal=principal, writer="person", session_id=None),
        _optional_tags(payload, "refs") or [],
        _optional_tags(payload, "add") or [],
        _optional_tags(payload, "remove") or [],
        TAG_BATCH_WEB,
    )


async def _dream_journal(request: Request, principal: Principal) -> dict:
    """Return this person's visible dream journal, without engram text.

    :param request: the incoming request
    :param principal: the authenticated reader
    :returns: visible dreams and per-space actions, and whether a dream can run
    """
    try:
        offset = max(0, int(request.query_params.get("offset", "0")))
    except ValueError:
        raise BadRequest("Choose a journal page.") from None
    page = await dreams.journal(principal, offset=offset)
    return {
        "dreams": page,
        "next_offset": offset + len(page) if len(page) == 50 else None,
        "dreaming": await dreams.availability(principal),
    }


async def _undo_dream(request: Request, principal: Principal) -> dict:
    """Undo the selected dream changes after a click in the journal.

    :param request: CSRF-checked request with dream and optional action ids
    :param principal: the authenticated person
    :returns: individual undo outcomes
    """
    payload = await _json_body(request)
    try:
        dream_id = UUID(_require_str(payload, "dream"))
        action = _optional_str(payload, "action")
        action_id = UUID(action) if action else None
    except ValueError:
        raise BadRequest("Choose a dream from the journal.") from None
    try:
        return await dreams.undo_actions(principal, dream_id, action_id)
    except dreams.DreamRefused:
        raise AccessDenied from None


def register_api_routes(mcp) -> None:
    """Register the ``/api/*`` data endpoints on ``mcp``.

    Idempotent: repeated calls (as tests make, each wanting a fresh route
    registration against the shared server) do not append duplicate routes.

    :param mcp: the FastMCP server to register the routes on
    """
    if id(mcp) in _registered:
        return
    _registered.add(id(mcp))

    from reef.web.routes_jumpstart import register_jumpstart_routes

    register_jumpstart_routes(mcp)
    from reef.web.routes_note_invitations import register_note_invitation_routes

    register_note_invitation_routes(mcp)

    mcp.custom_route("/api/me", methods=["GET"])(api(_me))
    mcp.custom_route("/api/me/storage", methods=["GET"])(api(_storage))
    mcp.custom_route("/api/me/devices", methods=["GET"])(api(_devices))
    mcp.custom_route("/api/me/devices/current", methods=["PATCH"])(
        api(_remember_device)
    )
    mcp.custom_route("/api/me/devices", methods=["DELETE"])(
        api(_revoke_all_devices, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/me/devices/{device_id}", methods=["DELETE"])(
        api(_revoke_device, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/connect", methods=["GET"])(api(_connect_status))
    mcp.custom_route("/api/connect/feedback", methods=["POST"])(api(_connect_feedback))
    mcp.custom_route("/api/me/memory", methods=["GET"])(api(_memory_settings))
    mcp.custom_route("/api/dreams", methods=["GET"])(api(_dream_journal))
    mcp.custom_route("/api/dreams/undo", methods=["POST"])(api(_undo_dream))
    mcp.custom_route("/api/me/memory", methods=["PATCH"])(api(_set_memory_settings))
    mcp.custom_route("/api/me/avatar", methods=["GET"])(api(_get_avatar))
    mcp.custom_route("/api/me/avatar", methods=["PUT"])(api(_put_avatar))
    mcp.custom_route("/api/me/avatar", methods=["DELETE"])(api(_delete_avatar))
    mcp.custom_route("/api/appearance", methods=["GET"])(api(_appearances))
    mcp.custom_route("/api/spaces/{space}/appearance", methods=["PUT"])(
        api(_set_appearance)
    )
    mcp.custom_route("/api/release-notes", methods=["GET"])(api(_release_notes))
    mcp.custom_route("/api/release-notes/seen", methods=["POST"])(
        api(_mark_release_notes_seen)
    )
    mcp.custom_route("/api/index", methods=["GET"])(api(_index))
    mcp.custom_route("/api/engrams/{space}/{path:path}", methods=["GET"])(
        api(_get_engram)
    )
    mcp.custom_route("/api/engrams/{space}/{path:path}", methods=["PUT"])(
        api(_put_engram, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/engrams/{space}/{path:path}", methods=["DELETE"])(
        api(_delete_engram)
    )
    mcp.custom_route("/api/artifacts/{space}/{artifact}", methods=["GET"])(
        api(_get_artifact)
    )
    mcp.custom_route("/api/artifacts/move", methods=["POST"])(api(_move_artifacts))
    mcp.custom_route("/api/items/move", methods=["POST"])(
        api(_move_items, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/artifacts/{space}/{artifact}", methods=["DELETE"])(
        api(_delete_artifact)
    )
    mcp.custom_route("/api/artifacts/{space}/{artifact}/versions", methods=["GET"])(
        api(_artifact_versions)
    )
    mcp.custom_route("/api/artifacts/{space}/{artifact}/restore", methods=["POST"])(
        api(_restore_artifact)
    )
    mcp.custom_route("/api/folders", methods=["GET"])(api(_list_folders))
    mcp.custom_route("/api/folders", methods=["POST"])(
        api(_create_folder, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/folders/{folder_id}", methods=["PATCH"])(
        api(_update_folder, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/folders/{folder_id}", methods=["DELETE"])(
        api(_delete_folder, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/home", methods=["GET"])(api(_home))
    mcp.custom_route("/api/graph", methods=["GET"])(api(_graph))
    mcp.custom_route("/api/tags", methods=["GET"])(api(_list_tags))
    mcp.custom_route("/api/tags", methods=["POST"])(
        api(_change_tags, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/items", methods=["GET"])(api(_list_items))
    mcp.custom_route("/api/files/metadata", methods=["GET"])(api(_file_metadata))
    mcp.custom_route("/api/files/text", methods=["GET"])(api(_file_text))
    mcp.custom_route("/api/files/thumbnail", methods=["GET"])(api(_file_thumbnail))
    mcp.custom_route("/api/files/move", methods=["POST"])(
        api(_move_files, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/files/{space}/{key:path}", methods=["GET"])(api(_open_file))
    # Existing rendered Markdown points here; keep it as a compatibility alias.
    mcp.custom_route("/api/images/{space}/{key:path}", methods=["GET"])(api(_get_file))
    # POST rather than GET: both return the caller's content in bulk, and a
    # GET is reachable by cross-origin navigation. See :func:`_export`.
    mcp.custom_route("/api/export", methods=["POST"])(api(_export))
    mcp.custom_route("/api/export/dump", methods=["POST"])(api(_dump))
    mcp.custom_route("/api/account/delete", methods=["POST"])(
        api(_delete_account, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/spaces", methods=["POST"])(api(_create_space))
    mcp.custom_route("/api/spaces/{space}/members", methods=["GET"])(
        api(_space_members)
    )
    mcp.custom_route("/api/spaces/{space}/members/{person}/avatar", methods=["GET"])(
        api(_get_member_avatar)
    )
    mcp.custom_route("/api/spaces/{space}/invites", methods=["POST"])(
        api(_invite, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/invited/{space_id}", methods=["GET"])(api(_invited_space))
    mcp.custom_route("/api/invites", methods=["GET"])(api(_invites_left))
    mcp.custom_route("/api/invites", methods=["POST"])(api(_invite_to_reef))
    mcp.custom_route("/api/spaces/{space}/members/{email}", methods=["DELETE"])(
        api(_remove_member, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/spaces/{space}/name", methods=["POST"])(api(_rename_space))
    mcp.custom_route("/api/spaces/{space}/settings", methods=["GET", "PUT"])(
        api(_space_settings)
    )
    mcp.custom_route("/api/spaces/{space}/files", methods=["POST"])(
        api(_add_file, own_transactions=True)
    )
    mcp.custom_route("/api/uploads/{space}", methods=["POST"])(
        api(_upload_file, own_transactions=True, bearer_only=True)
    )
    mcp.custom_route("/api/spaces/{space}/leave", methods=["POST"])(
        api(_leave_space, retry_on_deadlock=True)
    )
    mcp.custom_route("/api/spaces/{space}", methods=["DELETE"])(api(_delete_space))
