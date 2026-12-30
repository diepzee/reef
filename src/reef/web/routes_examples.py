"""Fixed editorial public example and an authenticated, explicit private copy."""

from html import escape
from pathlib import Path

from markdown_it import MarkdownIt
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from reef import trip_example as trip
from reef.access import Principal
from reef.config import get_settings
from reef.web.public_shares import BadBody, json_body
from reef.web.routes_api import BadRequest, api

_registered: set[int] = set()
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex",
}


def unavailable() -> JSONResponse:
    """A withdrawn example never falls through to stored user content."""
    return JSONResponse({"error": "example_unavailable"}, 410, headers=HEADERS)


def available() -> bool:
    """Removing the reviewed page also stops previews and new copies."""
    return (
        trip.PUBLISHED
        and (Path(get_settings().web.site_dir) / "example-trip.html").is_file()
    )


async def public_trip(request: Request) -> Response:
    """Read reviewed constants only; query strings cannot select a source."""
    template = Path(get_settings().web.site_dir) / "example-trip.html"
    if not available():
        return HTMLResponse(
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>Example unavailable</title>"
            '<link rel="stylesheet" href="/site/publications.css"></head><body>'
            "<main><h1>This example is no longer available</h1>"
            "<p>New copies cannot be made. Any private copy you already confirmed "
            'remains yours.</p><a href="/app">Open Reef</a></main></body></html>',
            410,
            headers=HEADERS,
        )
    markdown = MarkdownIt("commonmark", {"html": False})
    content = (
        template.read_text()
        .replace("__TRIP_TITLE__", escape(trip.TITLE))
        .replace("__TRIP_PLAN__", markdown.render(trip.PLAN))
        .replace("__TRIP_SOURCE__", markdown.render(trip.SOURCE))
        .replace(
            "__TRIP_ACTION__",
            '<a class="button" href="/app/example-trip?entry=example-trip">'
            "Use this as a starting point</a>"
            if trip.COPYABLE
            else "<p>This example is available to read, but copying is disabled.</p>",
        )
    )
    return HTMLResponse(content, headers=HEADERS)


def note_payload(note) -> dict | None:
    """Only the signed-in owner's source, with no collaborator metadata."""
    if not note:
        return None
    return {"path": note.path, "title": note.title, "body": note.body}


async def preview(request: Request, principal: Principal) -> Response:
    """A read-only preview: sign-in and signup alone create no content."""
    if not available():
        return unavailable()
    return JSONResponse(
        {
            "revision": trip.REVISION,
            "title": trip.TITLE,
            "body": trip.BODY,
            "question": trip.QUESTION,
            "copyable": trip.COPYABLE,
            "copy": note_payload(await trip.existing_copy(principal)),
        },
        headers=HEADERS,
    )


async def copy(request: Request, principal: Principal) -> Response:
    """Recheck permission and edition after preview, inside the write transaction."""
    if not available():
        return unavailable()
    if not trip.COPYABLE:
        return JSONResponse({"error": "copy_disabled"}, 403, headers=HEADERS)
    try:
        data = await json_body(request, 256)
    except BadBody:
        raise BadRequest("Confirm the current example preview.") from None
    if set(data) != {"revision", "confirm"} or data.get("confirm") is not True:
        raise BadRequest("Confirm the current example preview.")
    if data["revision"] != trip.REVISION:
        return JSONResponse({"error": "example_changed"}, 409, headers=HEADERS)
    return JSONResponse(
        {"copy": note_payload(await trip.make_copy(principal))}, headers=HEADERS
    )


def register_example_routes(mcp) -> None:
    """No arbitrary source id, share token, destination or content input."""
    if id(mcp) in _registered:
        return
    _registered.add(id(mcp))
    mcp.custom_route("/examples/trip", methods=["GET"])(public_trip)
    mcp.custom_route("/api/examples/trip", methods=["GET"])(api(preview))
    mcp.custom_route("/api/examples/trip/copy", methods=["POST"])(api(copy))
