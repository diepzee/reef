"""Explicit, authenticated comment routes with fixed-word errors."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from reef.access import Principal
from reef.comments import (
    MESSAGES,
    CommentRefused,
    add_comment,
    change_thread,
    list_comments,
)
from reef.telemetry import tool_failed
from reef.web.public_shares import json_body
from reef.web.routes_api import BadRequest, api


def target(request: Request) -> tuple[str, str | None]:
    """Use the route's member artifact or opaque named-share reference.

    :param request: the incoming request
    :returns: the artifact reference and optional member space
    """
    if "share" in request.path_params:
        return "share:" + request.path_params["share"], None
    return request.path_params["artifact"], request.path_params["space"]


async def listed(request: Request, principal: Principal) -> dict:
    """Return a bounded list of currently eligible threads.

    :param request: the incoming request
    :param principal: the authenticated reader
    :returns: comments, remaining count and continuation
    """
    artifact, space = target(request)
    return await list_comments(
        principal, artifact, space=space, after=request.query_params.get("after")
    )


async def create(request: Request, principal: Principal) -> Response:
    """Append a comment through the same limits and copy guard as MCP.

    :param request: the bounded input request
    :param principal: the authenticated author
    :returns: the new comment with status 201
    """
    try:
        data = await json_body(request, 64_000)
    except ValueError:
        raise BadRequest("Send a JSON object within the comment size limit.") from None
    artifact, space = target(request)
    row = await add_comment(
        principal,
        artifact,
        space=space,
        version=data.get("version"),
        text=data.get("text"),
        quote=data.get("quote"),
        reply_to=data.get("reply_to"),
    )
    return JSONResponse(row, status_code=201)


async def state(request: Request, principal: Principal) -> dict:
    """Resolve or reopen a whole eligible thread.

    :param request: the state-change route
    :param principal: the authenticated actor
    :returns: the root comment with updated state
    """
    artifact, space = target(request)
    return await change_thread(
        principal,
        artifact,
        request.path_params["comment"],
        request.url.path.rsplit("/", 1)[-1],
        space=space,
    )


def safe_api(handler):
    """Apply normal auth/CSRF without tracing submitted text on a failure.

    :param handler: the comment handler
    :returns: an endpoint with private responses and safe error words
    """
    endpoint = api(handler)

    async def run(request: Request) -> Response:
        """Map domain refusals and keep unexpected error text out of telemetry.

        :param request: the incoming request
        :returns: the response
        """
        try:
            response = await endpoint(request)
        except CommentRefused as error:
            status = {
                "not_found": 404,
                "comment_open_limit": 409,
                "comment_total_limit": 409,
                "comment_hourly_limit": 429,
                "private_content": 409,
            }.get(error.code, 400)
            response = JSONResponse(
                {"error": error.code, "detail": MESSAGES[error.code]},
                status_code=status,
                headers={"Retry-After": "3600"} if status == 429 else {},
            )
        except Exception as error:  # noqa: BLE001 - never trace comment text
            tool_failed(f"comments.{handler.__name__}", error)
            response = JSONResponse(
                {
                    "error": "unavailable",
                    "detail": "Comments are unavailable. Try again later.",
                },
                status_code=500,
            )
        response.headers["Cache-Control"] = "no-store"
        return response

    return run


def register_comment_routes(mcp) -> None:
    """Add the member and named-commenter contracts, without a public link route.

    :param mcp: the FastMCP server
    """
    for prefix in ("/api/artifacts/{space}/{artifact}", "/api/shared/{share}"):
        for suffix, verb, handler in (
            ("/comments", "GET", listed),
            ("/comments", "POST", create),
            ("/comments/{comment}/resolve", "POST", state),
            ("/comments/{comment}/reopen", "POST", state),
        ):
            mcp.custom_route(prefix + suffix, methods=[verb])(safe_api(handler))
