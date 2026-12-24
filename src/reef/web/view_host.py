"""Serve the artifact viewer before any main-host route or middleware."""

import stat
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import FileResponse, HTMLResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from reef.config import get_settings


def app_origin() -> str:
    """Return the configured app origin, without any path.

    :returns: the main site's scheme and authority
    """
    url = urlsplit(get_settings().web.base_url)
    host = url.hostname or ""
    host = f"[{host}]" if ":" in host else host.encode("idna").decode("ascii")
    if url.port is not None and (url.scheme, url.port) not in {
        ("http", 80),
        ("https", 443),
    }:
        host += f":{url.port}"
    return f"{url.scheme}://{host}"


def frame_headers(*, keeps_data: bool = False) -> dict[str, str]:
    """Build the viewer policy from configured origins, never proxy headers.

    :param keeps_data: exclude all external libraries for stored-data artifacts
    :returns: security and cache headers for the outer frame
    """
    libraries = (
        "" if keeps_data else "https://cdnjs.cloudflare.com https://cdn.jsdelivr.net"
    )
    view_origin = get_settings().web.view_origin
    return {
        "Content-Security-Policy": "; ".join(
            [
                "default-src 'none'",
                f"script-src 'unsafe-inline' 'unsafe-eval' blob: {view_origin}/lib/ {libraries}",
                f"style-src 'unsafe-inline' {libraries}",
                f"font-src data: {libraries}",
                "img-src data: blob:",
                "media-src data: blob:",
                "connect-src 'none'",
                "frame-src 'none'",
                "form-action 'none'",
                "base-uri 'none'",
                f"frame-ancestors {app_origin()}",
            ]
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), clipboard-read=(), payment=()",
        "Cache-Control": "no-cache",
        # Its own process where the browser can: a loop there spares the app.
        "Origin-Agent-Cluster": "?1",
    }


def _requested_host(scope: Scope) -> str | None:
    """Read the host name a request asks for.

    :param scope: the HTTP request
    :returns: the name, or None when the header is missing or malformed
    """
    try:
        return urlsplit("//" + Headers(scope=scope).get("host", "")).hostname
    except ValueError:
        return None


def _response(scope: Scope) -> Response:
    """Serve only the frame and files inside its library directory.

    :param scope: the view-host HTTP request
    :returns: a viewer response or a plain 404
    """
    if scope["method"] not in {"GET", "HEAD"}:
        return Response(status_code=404)
    root = Path(get_settings().web.static_dir).parent / "dist-view"
    path = scope["path"]
    if path in {"/frame", "/frame/data"}:
        try:
            template = (root / "index.html").read_text(encoding="utf-8")
        except OSError:
            return Response(status_code=404)
        return HTMLResponse(
            template.replace("__REEF_APP_ORIGIN__", escape(app_origin(), quote=True)),
            headers=frame_headers(keeps_data=path == "/frame/data"),
        )
    if path.startswith("/lib/"):
        library = (root / "lib").resolve()
        try:
            file = (library / path.removeprefix("/lib/")).resolve()
            if not file.is_relative_to(library):
                return Response(status_code=404)
            info = file.stat()
            if not stat.S_ISREG(info.st_mode):
                return Response(status_code=404)
        except (OSError, ValueError):
            return Response(status_code=404)
        headers = {
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "no-cache",
            "X-Content-Type-Options": "nosniff",
        }
        response = FileResponse(file, stat_result=info, headers=headers)
        if StaticFiles().is_not_modified(response.headers, Headers(scope=scope)):
            return Response(status_code=304, headers=dict(response.headers))
        return response
    return Response(status_code=404)


class ViewHost:
    """Keep the view host away from cookies, auth and the app's router."""

    def __init__(self, app: ASGIApp) -> None:
        """Keep the main app to call only for other hosts.

        :param app: the main app and its middleware
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Dispatch on Host alone; Railway handles TLS before this point.

        :param scope: the ASGI request or lifespan scope
        :param receive: the incoming event stream
        :param send: the outgoing event stream
        """
        origin = get_settings().web.view_origin
        if origin and scope["type"] == "http":
            host = _requested_host(scope)
            view_host = urlsplit(origin).hostname
            if host and view_host and host.rstrip(".") == view_host.rstrip("."):
                response = _response(scope)
                if scope["method"] == "HEAD" and not isinstance(response, FileResponse):
                    response.body = b""
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
