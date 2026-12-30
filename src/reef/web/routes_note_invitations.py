"""Private source-note invitation routes; no automatic mail or analytics."""

from uuid import UUID

from starlette.requests import Request
from starlette.responses import JSONResponse

from reef import note_invitations
from reef.access import Principal
from reef.web.routes_api import BadRequest, _json_body, _optional_str, _require_str, api


async def options(request: Request, principal: Principal) -> dict:
    return await note_invitations.options(principal)


async def invite(request: Request, principal: Principal) -> dict:
    payload = await _json_body(request)
    values = {
        key: _require_str(payload, key)
        for key in ("space", "path", "destination", "email")
    }
    for key in ("section", "to_path"):
        value = _optional_str(payload, key)
        if value is not None:
            if not value.strip():
                raise BadRequest("Choose a nonempty passage and destination path.")
            values[key] = value
    return await note_invitations.prepare_or_confirm(
        principal, values, _optional_str(payload, "confirm")
    )


async def source(request: Request, principal: Principal):
    try:
        space_id, note_id = (
            UUID(request.path_params[key]) for key in ("space_id", "note_id")
        )
    except ValueError:
        return JSONResponse({"error": "not_found"}, status_code=404)
    body = request.method == "POST" or request.url.path.endswith("/source")
    result = await note_invitations.source(principal, space_id, note_id, body=body)
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


def register_note_invitation_routes(mcp) -> None:
    mcp.custom_route("/api/note-invitations/options", methods=["GET"])(api(options))
    mcp.custom_route("/api/note-invitations", methods=["POST"])(api(invite))
    path = "/api/invited/{space_id}/note/{note_id}"
    mcp.custom_route(path, methods=["GET", "POST"])(api(source))
    mcp.custom_route(path + "/source", methods=["GET"])(api(source))
