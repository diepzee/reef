"""Private source-note invitation routes; no automatic mail or GET measurement."""

from uuid import UUID

from starlette.requests import Request
from starlette.responses import JSONResponse

from reef import note_invitations, shared_reuse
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
    feedback = request.url.path.endswith("/feedback")
    body = not feedback and (
        request.method == "POST" or request.url.path.endswith("/source")
    )
    result = await note_invitations.source(principal, space_id, note_id, body=body)
    if feedback:
        payload = await _json_body(request)
        if (
            type(payload.get("useful")) is not bool
            or type(payload.get("version")) is not int
        ):
            raise BadRequest("Choose yes or no for the version you compared.")
        recorded = await shared_reuse.action(
            principal,
            note_id,
            "helpful" if payload["useful"] else "not_helpful",
            payload["version"],
        )
        result = {"recorded": recorded}
    elif request.method == "POST":
        await shared_reuse.action(
            principal,
            note_id,
            "open" if request.url.path.endswith("/open") else "accept",
        )
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


def register_note_invitation_routes(mcp) -> None:
    mcp.custom_route("/api/note-invitations/options", methods=["GET"])(api(options))
    mcp.custom_route("/api/note-invitations", methods=["POST"])(api(invite))
    path = "/api/invited/{space_id}/note/{note_id}"
    mcp.custom_route(path, methods=["GET", "POST"])(api(source))
    mcp.custom_route(path + "/source", methods=["GET"])(api(source))
    mcp.custom_route(path + "/open", methods=["POST"])(api(source))
    mcp.custom_route(path + "/feedback", methods=["POST"])(api(source))
