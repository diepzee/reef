"""Private storage routes commit refusal budgets and never trace submitted data."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from reef import artifact_data
from reef.access import AccessDenied, Principal
from reef.artifacts import get_artifact
from reef.db import transaction_scope
from reef.telemetry import tool_failed
from reef.web.public_shares import BadBody, json_body
from reef.web.routes_api import api


async def target(request: Request, principal: Principal) -> dict:
    """Resolve a space alias before using the locked storage boundary.

    :param request: the incoming member or named route
    :param principal: the signed-in person
    :returns: exactly one authorized member id or an untrusted named id
    """
    if "share" in request.path_params:
        return {"share": request.path_params["share"]}
    async with transaction_scope():
        try:
            item = await get_artifact(
                principal, request.path_params["space"], request.path_params["artifact"]
            )
        except AccessDenied:
            item = None
    return {"artifact": item.id if item else None}


async def operate(request: Request, principal: Principal) -> dict:
    """Count every authenticated call, including malformed and refused bodies.

    :param request: the bounded body
    :param principal: the signed-in person
    :returns: the operation answer
    """
    try:
        payload = await json_body(request, 650_000)
    except BadBody:
        payload = {}
    where = await target(request, principal)
    result = await artifact_data.operate(
        principal,
        **where,
        **{
            key: payload[key]
            for key in ("version", "op", "key", "value", "prefix", "shared")
            if key in payload
        },
    )
    return {"result": result}


async def control(request: Request, principal: Principal) -> Response:
    """Allow, revoke or erase through live rights without using the data budget.

    :param request: the control request
    :param principal: the signed-in person
    :returns: an empty successful answer
    """
    where = await target(request, principal)
    version = None
    if request.method == "PUT":
        try:
            version = (await json_body(request, 1024)).get("version")
        except BadBody:
            raise artifact_data.DataRefused("version_conflict") from None
        action = "allow"
    else:
        action = "revoke" if request.url.path.endswith("/consent") else "erase"
    shared = request.query_params.get("shared", "false")
    if shared not in {"true", "false"}:
        raise artifact_data.DataRefused("data_key")
    await artifact_data.control(
        principal, **where, version=version, action=action, shared=shared == "true"
    )
    return Response(status_code=204)


def safe_api(handler):
    """Keep operation transactions outside the request's authentication transaction.

    :param handler: the storage route
    :returns: a fixed-error endpoint with no input in telemetry
    """
    endpoint = api(handler, own_transactions=True)

    async def run(request: Request) -> Response:
        """Map safe domain codes and report only unexpected exception classes.

        :param request: the incoming request
        :returns: a private response
        """
        try:
            response = await endpoint(request)
        except artifact_data.DataRefused as error:
            status = {
                "not_found": 404,
                "data_consent": 403,
                "data_read_only": 403,
                "version_conflict": 409,
                "rate_limited": 429,
            }.get(error.code, 400)
            response = JSONResponse(
                {"error": error.code, "detail": artifact_data.MESSAGES[error.code]},
                status_code=status,
                headers={"Retry-After": "60"} if status == 429 else {},
            )
        except Exception as error:  # noqa: BLE001 - never trace keys or values
            tool_failed("artifact_data." + handler.__name__, error)
            response = JSONResponse(
                {
                    "error": "unavailable",
                    "detail": "Saved data is unavailable. Try again later.",
                },
                status_code=500,
            )
        response.headers["Cache-Control"] = "no-store"
        return response

    return run


def register_data_routes(mcp) -> None:
    """Register only signed-in storage; links have a separate session-free boundary.

    :param mcp: the FastMCP server
    """
    for prefix in ("/api/artifacts/{space}/{artifact}", "/api/shared/{share}"):
        mcp.custom_route(prefix + "/data", methods=["POST"])(safe_api(operate))
        mcp.custom_route(prefix + "/data", methods=["DELETE"])(safe_api(control))
        mcp.custom_route(prefix + "/data/consent", methods=["PUT", "DELETE"])(
            safe_api(control)
        )
