"""Bound MCP POST bodies after provider auth; idle SSE never owns a lease."""

from starlette.requests import Request
from starlette.responses import JSONResponse

from reef import workload
from reef.access import AccessDenied
from reef.config import get_settings


def refusal(error: Exception) -> JSONResponse:
    """Keep retries useful without reflecting database or content details."""
    limited = isinstance(error, workload.WorkloadLimited)
    retry = error.retry_after if limited else 5
    return JSONResponse(
        {
            "error": "rate_limited" if limited else "workload_unavailable",
            "detail": str(error),
            "retry_after": retry,
        },
        status_code=429 if limited else 503,
        headers={"Retry-After": str(retry)},
    )


class MCPWorkload:
    """Install inside FastMCP authentication, outside its body parser."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"].rstrip("/") != scope["app"].state.path.rstrip("/")
            or not get_settings().workload.enabled
        ):
            await self.app(scope, receive, send)
            return
        from reef.web.routes_test_account import principal_from_bearer

        try:
            principal = await principal_from_bearer(Request(scope))
        except AccessDenied:
            # Keep the existing provider's unauthenticated response/metadata.
            await self.app(scope, receive, send)
            return
        started = False

        async def watch(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            async with workload.operation(principal) as op:
                scope["reef_workload"] = op
                await self.app(scope, receive, watch)
        except (workload.WorkloadLimited, workload.WorkloadUnavailable) as error:
            if started:
                # A streaming response already started; do not emit a second status.
                raise
            await refusal(error)(scope, receive, send)
        # Keep the closed marker on this request scope: a late MCP task must
        # refuse work, never acquire a second reservation after disconnect.


def status_request(request: Request, handler: str) -> bool:
    """Classify only bounded GET metadata and the exact upload-progress query."""
    if request.method != "GET":
        return False
    pairs = list(request.query_params.multi_items())
    if len(pairs) != len(request.query_params):
        return False
    if handler in {"_me", "_storage", "_connect_status", "_release_notes"}:
        return not pairs
    if handler == "_list_items":
        values = dict(pairs)
        return (
            set(values) == {"space", "kind", "sort", "limit", "offset"}
            and 0 < len(values["space"]) <= 255
            and values["kind"] == "file"
            and values["sort"] == "newest"
            and values["limit"] == "50"
            and values["offset"] == "0"
        )
    return False
