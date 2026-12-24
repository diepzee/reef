"""Signed-in sharing routes; public token requests have their own outer gate."""

from datetime import datetime
from uuid import UUID

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from reef.access import Principal, ReadOnlyMembership, resolve_writable_space
from reef.artifacts import ArtifactRefused, get_artifact
from reef.config import get_settings
from reef.methods import MESSAGES, MethodError
from reef.shares import (
    ShareRefused,
    dismiss_share,
    edit_shared,
    list_shares,
    make_share,
    read_shared,
    report_share,
    shared_with,
    stop_share,
)
from reef.spaces import display_names
from reef.telemetry import tool_failed
from reef.web.public_shares import json_body
from reef.web.routes_api import BadRequest, api

_registered: set[int] = set()


def link_url(token: str) -> str:
    """Put a bearer token in a fragment, never a path or query.

    :param token: the token returned once by creation
    :returns: the share URL for the person to pass on
    """
    return get_settings().web.base_url.rstrip("/") + "/a#" + token


async def management_rows(rows: list[dict]) -> list[dict]:
    """Shape member-only management metadata to the page contract.

    :param rows: safe share records, without credentials
    :returns: ids, recipient, level, version, dates and maker's display name
    """
    names = await display_names([UUID(row["created_by"]) for row in rows])
    return [
        {
            key: row[key]
            for key in (
                "id",
                "level",
                "version",
                "expires_at",
                "created_at",
                "stopped_at",
                "shows_data",
            )
        }
        | {
            "email": row["recipient_email"],
            "created_by_name": names.get(UUID(row["created_by"])),
        }
        for row in rows
    ]


async def payload(request: Request) -> dict:
    """Bound signed-in edits and return only fixed parse errors.

    :param request: the incoming request
    :returns: an object
    :raises BadRequest: malformed or oversized input
    """
    try:
        return await json_body(request, 700_000)
    except ValueError:
        raise BadRequest("Send a JSON object within the size limit.") from None


async def listed(request: Request, principal: Principal) -> dict:
    """List the versions shared with this verified address.

    :param request: the incoming request
    :param principal: the authenticated person
    :returns: summaries without source or space metadata
    """
    return {
        "shared": [
            {k: v for k, v in row.items() if k != "source"}
            for row in await shared_with(principal)
        ]
    }


async def read(request: Request, principal: Principal) -> dict | Response:
    """Read a named share or return the same missing answer.

    :param request: the incoming request
    :param principal: the authenticated person
    :returns: the safe version or 404
    """
    found = await read_shared(principal, request.path_params["share"])
    if found:
        from reef.artifact_data import metadata

        found["data"] = await metadata(principal, share=request.path_params["share"])
    return found or JSONResponse({"error": "not_found"}, status_code=404)


async def edit(request: Request, principal: Principal) -> dict | Response:
    """Append through an edit grant, with the expected version.

    :param request: the incoming request
    :param principal: the authenticated person
    :returns: the new safe version or a fixed refusal
    """
    data = await edit_values(request)
    try:
        found = await edit_shared(
            principal,
            request.path_params["share"],
            **data,
        )
    except ArtifactRefused as error:
        raise MethodError(error.code) from None
    return found or JSONResponse({"error": "not_found"}, status_code=404)


async def edit_values(request: Request) -> dict:
    """Read the common member and named-share edit body.

    :param request: the incoming bounded request
    :returns: the four required edit values
    :raises BadRequest: missing values or wrong types
    """
    data = await payload(request)
    if type(data.get("expected_version")) is not int or any(
        not isinstance(data.get(key), str) for key in ("title", "description", "source")
    ):
        raise BadRequest("Send expected_version, title, description and source.")
    return {
        key: data[key] for key in ("expected_version", "title", "description", "source")
    }


async def report(request: Request, principal: Principal) -> Response:
    """Record only a fixed reason for a live share; always answer 204.

    :param request: the incoming request
    :param principal: the authenticated person
    :returns: an empty acknowledgement, also for unknown shares
    """
    try:
        data = await payload(request)
        if isinstance(data.get("reason"), str):
            await report_share(
                data["reason"], principal=principal, share=request.path_params["share"]
            )
    except BadRequest:
        pass
    except Exception as error:  # noqa: BLE001 - acknowledgements never expose errors
        tool_failed("shares.report", error)
    return Response(status_code=204)


async def management(request: Request, principal: Principal) -> dict | Response:
    """List grants and the member's current ability to share.

    :param request: the incoming request
    :param principal: the authenticated member
    :returns: the management contract, or 404
    """
    space, artifact = request.path_params["space"], request.path_params["artifact"]
    item = await get_artifact(principal, space, artifact)
    if item is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    may_write = True
    try:
        await resolve_writable_space(principal, space)
    except ReadOnlyMembership:
        may_write = False
    return {
        "shares": await management_rows(await list_shares(principal, space, artifact)),
        "blocked": item.shares_blocked_at is not None,
        "may_share": may_write and item.shares_blocked_at is None,
        "may_write": may_write,
    }


async def create(request: Request, principal: Principal) -> dict:
    """Create a grant and return a public link only once.

    :param request: the incoming request
    :param principal: the authenticated writer
    :returns: the management row, with url only for a link
    """
    data = await payload(request)
    email, level, version, end = (
        data.get(key) for key in ("email", "level", "version", "expires_at")
    )
    if (
        (email is not None and not isinstance(email, str))
        or not isinstance(level, str)
        or type(version) not in (int, type(None))
        or (end is not None and not isinstance(end, str))
    ):
        raise BadRequest(
            "Send email, level, version and expires_at with the right types."
        )
    try:
        expires = datetime.fromisoformat(end) if end else None
    except ValueError:
        raise BadRequest("expires_at must be an ISO 8601 date and time.") from None
    row = await make_share(
        principal,
        request.path_params["space"],
        request.path_params["artifact"],
        email=email,
        level=level,
        version=version,
        expires_at=expires,
        shows_data=data.get("shows_data", False),
    )
    [result] = await management_rows([row])
    if row.get("token"):
        result["url"] = link_url(row["token"])
    return result


async def stop(request: Request, principal: Principal) -> Response:
    """Stop a grant only as a current writer.

    :param request: the incoming request
    :param principal: the authenticated person
    :returns: 204 or a fixed 404
    """
    if await stop_share(principal, request.path_params["share"]):
        return Response(status_code=204)
    return JSONResponse({"error": "not_found"}, status_code=404)


async def dismiss(request: Request, principal: Principal) -> Response:
    """Let a named recipient remove only their own share.

    :param request: the incoming request
    :param principal: the authenticated recipient
    :returns: 204 when stopped, otherwise the fixed 404
    """
    if await dismiss_share(principal, request.path_params["share"]):
        return Response(status_code=204)
    return JSONResponse({"error": "not_found"}, status_code=404)


def safe_api(handler, *, own_transactions: bool = False):
    """Contain unexpected errors before automatic request tracing sees them.

    :param handler: the signed-in sharing handler
    :param own_transactions: let long-running handlers close their reads first
    :returns: an endpoint with standard auth/CSRF and safe failures
    """
    endpoint = api(handler, own_transactions=own_transactions)

    async def run(request: Request) -> Response:
        """Answer without logging request content or library exception text.

        :param request: the incoming request
        :returns: the response with private cache policy
        """
        try:
            response = await endpoint(request)
        except ShareRefused as error:
            response = (
                JSONResponse(
                    {"error": error.code, "detail": MESSAGES[error.code]},
                    status_code=409,
                )
                if error.code in {"share_limit", "share_data"}
                else JSONResponse({"error": "not_found"}, status_code=404)
            )
        except Exception as error:  # noqa: BLE001 - traces could hold content
            tool_failed(f"shares.{handler.__name__}", error)
            response = JSONResponse({"error": "unavailable"}, status_code=500)
        response.headers["Cache-Control"] = "no-store"
        return response

    return run


def register_share_routes(mcp) -> None:
    """Register the agreed signed-in routes once per server.

    :param mcp: the FastMCP server
    """
    if id(mcp) in _registered:
        return
    _registered.add(id(mcp))
    for path, verb, handler in (
        ("/api/shared", "GET", listed),
        ("/api/shared/{share}", "GET", read),
        ("/api/shared/{share}", "PUT", edit),
        ("/api/shared/{share}", "DELETE", dismiss),
        ("/api/shared/{share}/report", "POST", report),
        ("/api/artifacts/{space}/{artifact}/shares", "GET", management),
        ("/api/artifacts/{space}/{artifact}/shares", "POST", create),
        ("/api/shares/{share}", "DELETE", stop),
    ):
        mcp.custom_route(path, methods=[verb])(safe_api(handler))
