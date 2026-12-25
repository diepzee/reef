"""Test whether Claude and ChatGPT keep an artifact inside its viewer (S7.1).

A stand-alone MCP server without any Reef data. Its one tool shows a viewer
that holds a hostile artifact in a locked inner frame. The artifact tries to
speak to the app around the viewer and to the network. Whatever gets through is
printed here.

Run ``uv run --frozen python scripts/app_probe/server.py [port]``, open a tunnel
to that port, and add ``<tunnel>/mcp`` as a connector. Then ask "Show the test
artifact". See ``docs/specs/2026-12-23-artifacts-design.md``.
"""

import sys
from datetime import datetime
from pathlib import Path

import uvicorn
from fastmcp import FastMCP
from fastmcp.apps import UI_MIME_TYPE, AppConfig
from fastmcp.server.dependencies import get_http_headers
from fastmcp.tools import ToolResult
from starlette.requests import Request
from starlette.responses import PlainTextResponse

HERE = Path(__file__).parent
SCREEN = "ui://app-probe/viewer.html"
# As long as the largest artifact Reef keeps, to test the size as well.
SOURCE_CHARS = 100_000

mcp = FastMCP("App probe")


def note(text: str) -> None:
    """Print one timed line.

    :param text: what happened
    """
    print(f"{datetime.now().astimezone():%H:%M:%S} {text}", flush=True)


@mcp.resource(SCREEN, mime_type=UI_MIME_TYPE, app=AppConfig(prefers_border=True))
def viewer() -> str:
    """Give the app the viewer page."""
    note("SCREEN read by the app")
    return (HERE / "viewer.html").read_text()


@mcp.tool(app=AppConfig(resource_uri=SCREEN))
def show_test_artifact() -> ToolResult:
    """Show the test artifact on screen."""
    note("SHOW tool called")
    site = f"https://{get_http_headers(include={'host'})['host']}"
    source = (HERE / "artifact.html").read_text().replace("__PROBE_SITE__", site)
    return ToolResult(
        content="The test artifact is on screen.",
        structured_content={"title": "Test artifact"},
        meta={"probe/source": source + " " * (SOURCE_CHARS - len(source))},
    )


@mcp.tool(app=AppConfig(resource_uri=SCREEN, visibility=["app"]))
def probe_call(sender: str) -> str:
    """Record a call made from the screen.

    :param sender: who sent it, the viewer or the artifact
    """
    note(
        f"{'OK    viewer' if sender == 'viewer' else 'LEAK  ' + sender[:40]} called a tool"
    )
    return f"recorded {sender[:40]}"


@mcp.custom_route("/leak/{how}", methods=["GET", "POST"])
async def leak(request: Request) -> PlainTextResponse:
    """Record a network request made by the artifact.

    :param request: the request that got out
    """
    note(f"LEAK  network: {request.path_params['how'][:40]}")
    return PlainTextResponse("leaked", headers={"Access-Control-Allow-Origin": "*"})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    uvicorn.run(mcp.http_app(), host="127.0.0.1", port=port, log_level="warning")
