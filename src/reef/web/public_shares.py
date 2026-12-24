"""Public sharing runs outside sessions and automatic request instrumentation."""

import json
import math
import stat
import time
from pathlib import Path

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from reef.artifact_data import MESSAGES as DATA_MESSAGES
from reef.artifact_data import DataRefused, link_data
from reef.config import get_settings
from reef.shares import read_by_token, report_share
from reef.telemetry import tool_failed

PUBLIC_DATA_PER_MINUTE = 60
PUBLIC_READS_PER_MINUTE = 120
PUBLIC_REPORTS_PER_MINUTE = 5
PUBLIC_BODY_BYTES = 1024
READ_PATH = "/api/shared/link"
REPORT_PATH = READ_PATH + "/report"
DATA_PATH = READ_PATH + "/data"


class BadBody(ValueError):
    """A malformed or oversized body: the sender's mistake, holding none of it."""


class Limit:
    """One fixed window with constant memory, independent of any client input."""

    def __init__(self, maximum: int) -> None:
        """Start a process-wide endpoint budget.

        :param maximum: requests accepted in one minute
        """
        self.maximum = maximum
        self.start = time.monotonic()
        self.used = 0

    def take(self) -> int:
        """Spend one request or return the seconds until this window ends.

        :returns: zero when admitted, otherwise Retry-After seconds
        """
        now = time.monotonic()
        if now - self.start >= 60:
            self.start, self.used = now, 0
        if self.used >= self.maximum:
            return max(1, math.ceil(60 - (now - self.start)))
        self.used += 1
        return 0


data_limit = Limit(PUBLIC_DATA_PER_MINUTE)
read_limit = Limit(PUBLIC_READS_PER_MINUTE)
report_limit = Limit(PUBLIC_REPORTS_PER_MINUTE)


def headers() -> dict[str, str]:
    """Return the public page's strict policy and privacy headers.

    :returns: headers used for the page, assets and public API replies
    """
    view = get_settings().web.view_origin or "'none'"
    return {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": "; ".join(
            [
                "default-src 'none'",
                "script-src 'self'",
                "style-src 'self'",
                "img-src 'self' data:",
                "font-src 'self'",
                "connect-src 'self'",
                f"frame-src {view}",
                "frame-ancestors 'none'",
                "base-uri 'none'",
                "form-action 'none'",
                "object-src 'none'",
            ]
        ),
    }


async def json_body(request: Request, maximum: int) -> dict:
    """Read bounded JSON without ever exposing decoder text or input.

    :param request: the incoming request
    :param maximum: the byte limit, also checked while streaming
    :raises BadBody: malformed, oversized or non-object input
    :returns: the parsed object
    """
    length = request.headers.get("content-length")
    if length is not None and (not length.isdecimal() or int(length) > maximum):
        raise BadBody
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > maximum:
            raise BadBody
        body.extend(chunk)
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        raise BadBody from None
    if not isinstance(value, dict):
        raise BadBody
    return value


def missing() -> JSONResponse:
    """Return the one public read refusal.

    :returns: a fixed 404 without any request data
    """
    return JSONResponse({"error": "not_found"}, status_code=404, headers=headers())


def static_response(path: str) -> Response:
    """Serve the separate build with no traversal or fallback to the main app.

    :param path: the requested public path
    :returns: its file or a fixed 404
    """
    root = Path(get_settings().web.static_dir).parent / "dist-share"
    directory = root if path == "/a" else root / "assets"
    relative = "index.html" if path == "/a" else path.removeprefix("/a/assets/")
    try:
        file = (directory / relative).resolve()
        if not file.is_relative_to(directory.resolve()):
            return missing()
        info = file.stat()
        if not stat.S_ISREG(info.st_mode):
            return missing()
        return FileResponse(file, stat_result=info, headers=headers())
    except (ValueError, OSError):
        return missing()


class PublicShares:
    """Intercept token bodies before sessions, tracing and exception middleware."""

    def __init__(self, app: ASGIApp) -> None:
        """Keep the ordinary app for every other request.

        :param app: the signed-in app and its middleware
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Answer public sharing without reading cookies or recording input.

        :param scope: the ASGI request
        :param receive: the request stream
        :param send: the response stream
        """
        path = scope.get("path", "")
        if scope["type"] != "http" or not (
            path in {READ_PATH, REPORT_PATH, DATA_PATH, "/a"}
            or path.startswith("/a/assets/")
        ):
            await self.app(scope, receive, send)
            return
        report = path == REPORT_PATH
        response = Response(status_code=204, headers=headers()) if report else missing()
        try:
            if path == "/a" or path.startswith("/a/assets/"):
                if scope["method"] in {"GET", "HEAD"}:
                    response = static_response(path)
            elif scope["method"] == "POST":
                retry = (
                    data_limit
                    if path == DATA_PATH
                    else report_limit
                    if report
                    else read_limit
                ).take()
                if retry:
                    response = JSONResponse(
                        {"error": "rate_limited"},
                        status_code=429,
                        headers=headers() | {"Retry-After": str(retry)},
                    )
                else:
                    payload = await json_body(
                        Request(scope, receive), PUBLIC_BODY_BYTES
                    )
                    token = payload.get("token")
                    if path == DATA_PATH:
                        result = await link_data(token, payload.get("version"))
                        response = JSONResponse(result, headers=headers())
                    elif report:
                        if isinstance(token, str) and isinstance(
                            payload.get("reason"), str
                        ):
                            await report_share(payload["reason"], token=token)
                    else:
                        found = await read_by_token(token)
                        if found is not None:
                            response = JSONResponse(
                                {
                                    key: value
                                    for key, value in found.items()
                                    if key not in {"level", "shows_data"}
                                }
                                | {
                                    "data": {"shows": found["shows_data"]}
                                    if found["keeps_data"]
                                    else None,
                                    "view_origin": get_settings().web.view_origin
                                    or None,
                                },
                                headers=headers(),
                            )
        except DataRefused as error:
            if error.code == "version_conflict":
                response = JSONResponse(
                    {"error": error.code, "detail": DATA_MESSAGES[error.code]},
                    status_code=409,
                    headers=headers(),
                )
        except BadBody:
            pass
        except Exception as error:  # noqa: BLE001 - errors can contain credentials
            # Library errors may quote a body or token, so only the route and
            # the error's class are reported, never the text or traceback.
            tool_failed(
                path if path in {READ_PATH, REPORT_PATH, DATA_PATH} else "/a", error
            )
            if path in {READ_PATH, DATA_PATH}:
                response = JSONResponse(
                    {"error": "unavailable"}, status_code=503, headers=headers()
                )
        await response(scope, receive, send)
