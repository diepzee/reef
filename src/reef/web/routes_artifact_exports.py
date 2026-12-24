"""Member edits and authorized server-side artifact attachments."""

from datetime import UTC

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from reef.access import Principal
from reef.artifact_exports import ExportRefused, render_export
from reef.artifacts import ArtifactRefused, get_artifact, get_version, save_artifact
from reef.db import transaction_scope
from reef.methods import MethodError
from reef.shares import read_shared
from reef.web.routes_api import BadRequest
from reef.web.routes_shares import edit_values, safe_api


def version_payload(item, version) -> dict:
    """Return only editable version fields with an explicit UTC date.

    :param item: the artifact whose immutable kind is used
    :param version: its authorized version
    :returns: the shared edit shape without share metadata
    """
    return {
        "title": version.title,
        "description": version.description,
        "kind": item.kind,
        "source": version.source,
        "version": version.number,
        "created_at": version.created_at.replace(tzinfo=UTC).isoformat(),
    }


async def edit_member(request: Request, principal: Principal) -> dict | Response:
    """Save with the same body and stale-version rule as a shared edit.

    :param request: the authenticated edit request
    :param principal: the member
    :returns: the saved version, or a fixed refusal
    """
    values = await edit_values(request)
    space, reference = request.path_params["space"], request.path_params["artifact"]
    item = await get_artifact(principal, space, reference)
    if item is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    try:
        saved = await save_artifact(
            principal,
            space,
            artifact=str(item.id),
            kind=item.kind,
            message="Edited in the app",
            channel="web",
            **values,
        )
    except ArtifactRefused as error:
        raise MethodError(error.code) from None
    return version_payload(saved, await get_version(saved.id, saved.version))


async def export_artifact(request: Request, principal: Principal) -> Response:
    """Authorize one version before rendering a private attachment.

    :param request: a member or named-share export request
    :param principal: the signed-in person
    :returns: an attachment, or a fixed error with no source text
    """
    async with transaction_scope():
        if "share" in request.path_params:
            if "version" in request.query_params:
                raise BadRequest("A shared export uses only its shared version.")
            payload = await read_shared(principal, request.path_params["share"])
        else:
            item = await get_artifact(
                principal, request.path_params["space"], request.path_params["artifact"]
            )
            if item is None:
                return JSONResponse({"error": "not_found"}, status_code=404)
            raw = request.query_params.get("version", str(item.version))
            if not raw.isascii() or not raw.isdecimal() or len(raw) > 9 or int(raw) < 1:
                raise BadRequest("version must be a positive whole number.")
            version = await get_version(item.id, int(raw))
            payload = version_payload(item, version) if version else None
    if payload is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    try:
        result = await render_export(
            payload["kind"],
            payload["source"],
            payload["title"],
            request.query_params.get("format", ""),
        )
    except ExportRefused as error:
        status = {
            "export_busy": 429,
            "export_timeout": 503,
            "export_unavailable": 503,
        }.get(error.code, 400)
        return JSONResponse(
            {"error": error.code},
            status_code=status,
            headers={"Retry-After": "1"} if status == 429 else {},
        )
    return Response(
        result.data,
        media_type=result.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="artifact-v{payload["version"]}.{result.extension}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


def register_artifact_export_routes(mcp) -> None:
    """Add edits and exports alongside the existing artifact routes.

    :param mcp: the FastMCP server
    """
    for path, verb, handler in (
        ("/api/artifacts/{space}/{artifact}", "PUT", edit_member),
        ("/api/artifacts/{space}/{artifact}/export", "GET", export_artifact),
        ("/api/shared/{share}/export", "GET", export_artifact),
    ):
        mcp.custom_route(path, methods=[verb])(
            safe_api(handler, own_transactions=handler is export_artifact)
        )
