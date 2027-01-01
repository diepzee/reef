"""Small browser API for bounded, personal Jumpstart file drops."""

import json
from uuid import UUID

from starlette.requests import Request

from reef import jumpstart
from reef.access import Principal
from reef.attachments import S3ObjectStore
from reef.config import get_settings
from reef.db import transaction_scope
from reef.web.routes_api import BadRequest, api


def batch_id(request: Request) -> UUID:
    """Read an opaque batch identifier from a route.

    :param request: the incoming request
    :returns: its batch UUID
    :raises BadRequest: for an invalid identifier
    """
    try:
        return UUID(request.path_params["batch"])
    except ValueError:
        raise BadRequest("Choose a listed drop.") from None


async def bounded_body(request: Request, maximum: int) -> bytes:
    """Read a bounded body, including requests without Content-Length.

    :param request: the incoming stream
    :param maximum: maximum bytes admitted
    :returns: raw bytes
    :raises BadRequest: once the size limit is exceeded
    """
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > maximum:
            raise BadRequest(f"Request too large; maximum {maximum:,} bytes.")
        body.extend(chunk)
    return bytes(body)


async def batches(request: Request, principal: Principal) -> dict:
    """List drops or admit one fixed manifest.

    :param request: GET or POST request
    :param principal: the authenticated person
    :returns: private progress or the new drop
    """
    if request.method == "GET":
        return await jumpstart.listing(principal)
    jumpstart.require_enabled()
    raw = await bounded_body(request, 1_000_000)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise BadRequest("Invalid drop manifest.") from None
    try:
        return await jumpstart.create(
            principal, body.get("files") if isinstance(body, dict) else None
        )
    except jumpstart.JumpstartRefused as error:
        raise BadRequest(str(error)) from None


async def upload(request: Request, principal: Principal) -> dict:
    """Upload one declared file without holding the auth transaction open.

    :param request: the raw file request
    :param principal: the authenticated person
    :returns: acknowledgement; progress is on the list route
    """
    jumpstart.require_enabled()
    try:
        item = int(request.path_params["item"])
    except ValueError:
        raise BadRequest("Choose a listed file.") from None
    try:
        identifier = batch_id(request)
        # Check ownership before accepting a potentially large stream.
        async with transaction_scope():
            await jumpstart.prepare(principal, identifier, item)
        from reef import workload

        maximum = get_settings().files.max_bytes
        declared = request.headers.get("content-length", "")
        if declared.isdecimal():
            maximum = min(maximum, int(declared))
        await workload.upload(principal, maximum)
        data = await bounded_body(request, get_settings().files.max_bytes)
        await jumpstart.upload(principal, identifier, item, data, S3ObjectStore())
    except jumpstart.JumpstartRefused as error:
        raise BadRequest(str(error)) from None
    return {"stored": True}


async def remove(request: Request, principal: Principal) -> dict:
    """Remove a drop only after an explicit browser confirmation.

    :param request: the removal request
    :param principal: the authenticated person
    :returns: acknowledgement
    """
    jumpstart.require_enabled()
    if request.headers.get("X-Reef-Confirm") != str(batch_id(request)):
        raise BadRequest("Confirm removal of this drop first.")
    await jumpstart.remove(principal, batch_id(request), S3ObjectStore())
    return {"removed": True}


def register_jumpstart_routes(mcp) -> None:
    """Register routes behind the same runtime feature check.

    :param mcp: the application's FastMCP server
    """
    mcp.custom_route("/api/jumpstart", methods=["GET", "POST"])(api(batches))
    mcp.custom_route("/api/jumpstart/{batch}/{item}", methods=["PUT"])(
        api(upload, own_transactions=True)
    )
    mcp.custom_route("/api/jumpstart/{batch}", methods=["DELETE"])(
        api(remove, own_transactions=True)
    )
