"""Serve generated, explicitly published HTML without exposing editorial drafts."""

import json
import posixpath
import re
from pathlib import Path

from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)

from reef.config import get_settings

# One reviewed synthetic download, gated by its published article. No directory listing.
_SAMPLE_ROUTE = "/guides/samples/lantern-practice.pdf"
_SAMPLE_FILE = "publications/samples/lantern-practice.pdf"
_SAMPLE_ARTICLE = "/guides/pdf-later-answer"

_ROUTE = re.compile(r"/(guides|comparisons)(?:/[a-z0-9]+(?:-[a-z0-9]+)*)?")


def publication_routes() -> dict[str, str]:
    """Read only well-formed route/file pairs from the generated inventory."""
    try:
        raw = json.loads(
            (Path(get_settings().web.site_dir) / "publications/routes.json").read_text()
        )
        if not isinstance(raw, dict):
            return {}
        return {
            route: filename
            for route, filename in raw.items()
            if _ROUTE.fullmatch(route)
            and filename
            == f"publications{route}{'/index' if route.count('/') == 1 else ''}.html"
        }
    except (OSError, ValueError):
        return {}


def publication_asset(path: str) -> Response | None:
    """Canonicalize built HTML copies; unlisted publication files stay private."""
    path = posixpath.normpath(path)
    if not path.startswith("publications/"):
        return None
    routes = publication_routes()
    if path == _SAMPLE_FILE and _SAMPLE_ARTICLE in routes:
        return RedirectResponse(_SAMPLE_ROUTE, status_code=301)
    for route, filename in routes.items():
        if path == filename:
            return RedirectResponse(route, status_code=301)
    return PlainTextResponse("Not Found", status_code=404)


async def publication(request: Request) -> Response:
    """Serve a known public page, never a SPA fallback or arbitrary filesystem path."""
    path = request.url.path
    routes = publication_routes()
    if path.endswith("/") and path.rstrip("/") in routes:
        return RedirectResponse(path.rstrip("/"), status_code=301)
    sample = path == _SAMPLE_ROUTE and _SAMPLE_ARTICLE in routes
    filename = _SAMPLE_FILE if sample else routes.get(path)
    base = Path(get_settings().web.site_dir).resolve()
    candidate = (base / filename).resolve() if filename else None
    if candidate and candidate.is_relative_to(base) and candidate.is_file():
        if sample:
            return FileResponse(
                candidate,
                media_type="application/pdf",
                filename="reef-lantern-practice.pdf",
                headers={"cache-control": "no-cache", "x-robots-tag": "noindex"},
            )
        return FileResponse(
            candidate, media_type="text/html", headers={"cache-control": "no-cache"}
        )
    return PlainTextResponse("Not Found", status_code=404)


def register_publication_routes(mcp) -> None:
    """Register fixed public namespaces; the inventory decides which pages exist."""
    for section in ("guides", "comparisons"):
        mcp.custom_route(f"/{section}", methods=["GET"])(publication)
        mcp.custom_route(f"/{section}/{{path:path}}", methods=["GET"])(publication)
