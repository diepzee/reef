"""The artifact host stays outside every main-host route and middleware."""

import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Mount
from test_auth_provider import proxy_env  # noqa: F401

from reef.config import get_settings
from reef.server import _build_auth, mcp
from reef.web.view_host import frame_headers


@pytest.fixture
def viewer(monkeypatch, tmp_path: Path) -> Path:
    """Use a tiny viewer build until the frontend build is available."""
    root = tmp_path / "dist-view"
    root.mkdir()
    (root / "index.html").write_text(
        '<meta name="reef-app-origin" content="__REEF_APP_ORIGIN__">'
    )
    (root / "lib").mkdir()
    (root / "lib" / "viewer.js").write_text("export const ready = true;")
    (tmp_path / "private.txt").write_text("private")
    (root / "lib" / "escape.js").symlink_to(tmp_path / "private.txt")
    monkeypatch.setattr(get_settings().web, "view_origin", "https://view.reef.test")
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.test/app")
    # The viewer build sits beside the main build, including in the image.
    monkeypatch.setattr(get_settings().web, "static_dir", str(tmp_path / "dist"))
    return root


def _routes(routes: list[BaseRoute], prefix: str = "") -> Iterator[tuple[str, str]]:
    """Walk every real route and method, including mounted applications."""
    for route in routes:
        path = prefix + route.path_format
        for name, converter in route.param_convertors.items():
            value = (
                "00000000-0000-0000-0000-000000000001"
                if converter.__class__.__name__ == "UUIDConvertor"
                else "1"
            )
            path = path.replace("{" + name + "}", value)
        for method in getattr(route, "methods", None) or {"GET", "POST"}:
            yield path, method
        if isinstance(route, Mount):
            yield from _routes(route.routes, prefix + route.path)


@pytest.mark.parametrize("with_auth", [False, True])
@pytest.mark.usefixtures("proxy_env")
async def test_every_real_route_is_hidden_on_view_host(viewer, monkeypatch, with_auth):
    """S1.4: future routes join this check without a second path list."""
    monkeypatch.setattr(mcp, "auth", _build_auth() if with_auth else None)
    app = mcp.http_app()
    routes = list(_routes(app.routes))
    assert len(routes) > 40
    if with_auth:
        assert any(path == "/consent" for path, _ in routes)
        assert any(path.startswith("/.well-known/") for path, _ in routes)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://view.reef.test"
    ) as client:
        with patch.object(
            Request,
            "cookies",
            new_callable=lambda: property(
                lambda self: pytest.fail("view host read cookies")
            ),
        ):
            for path, method in routes:
                response = await client.request(
                    method,
                    path,
                    headers={
                        "cookie": "reef_session=ignored; __Host-reef_session=ignored"
                    },
                )
                assert response.status_code == 404, (method, path, response.text)
                assert "set-cookie" not in response.headers
            for path in ("/frame", "/lib/viewer.js"):
                response = await client.get(
                    path, headers={"cookie": "reef_session=ignored"}
                )
                assert response.status_code == 200
                assert "set-cookie" not in response.headers


class AnswerFirst:
    """Stand in for auth or CORS middleware that can answer before routing."""

    def __init__(self, app):
        """Accept the wrapped app, as Starlette middleware does."""
        self.app = app

    async def __call__(self, scope, receive, send):
        """Answer without reaching a route."""
        await Response("main middleware", status_code=418)(scope, receive, send)


async def test_view_gate_precedes_answering_middleware(viewer):
    """Even a middleware response cannot expose the main app on this host."""
    app = mcp.http_app(middleware=[Middleware(AnswerFirst)])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        assert (await client.get("http://view.reef.test/api/me")).status_code == 404
        assert (await client.options("http://view.reef.test/api/me")).status_code == 404
        assert (await client.get("http://view.reef.test/frame")).status_code == 200
        assert (await client.get("http://unknown.test/api/me")).status_code == 418


@pytest.mark.parametrize(
    "host", ["view.reef.test", "VIEW.REEF.TEST", "view.reef.test:443"]
)
async def test_frame_policy_and_origin_ignore_proxy_scheme(viewer, host):
    """S1.2 headers: a plain HTTP upstream still uses configured origins."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()), base_url="http://upstream"
    ) as client:
        response = await client.get("/frame", headers={"host": host})
    assert response.status_code == 200
    assert response.text == '<meta name="reef-app-origin" content="https://reef.test">'
    directives = dict(
        item.strip().split(" ", 1)
        for item in response.headers["content-security-policy"].split(";")
        if item.strip()
    )
    assert directives == {
        "default-src": "'none'",
        "script-src": "'unsafe-inline' 'unsafe-eval' blob: https://view.reef.test/lib/ https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
        "style-src": "'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
        "font-src": "data: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
        "img-src": "data: blob:",
        "media-src": "data: blob:",
        "connect-src": "'none'",
        "frame-src": "'none'",
        "form-action": "'none'",
        "base-uri": "'none'",
        "frame-ancestors": "https://reef.test",
    }
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert (
        response.headers["permissions-policy"]
        == "camera=(), microphone=(), geolocation=(), clipboard-read=(), payment=()"
    )
    assert response.headers["cache-control"] == "no-cache"
    # Gives the viewer its own process, so an endless loop leaves the app usable.
    assert response.headers["origin-agent-cluster"] == "?1"
    assert "set-cookie" not in response.headers


async def test_library_cors_revalidation_and_head(viewer):
    """Opaque frames can read libraries; stable names are revalidated."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()),
        base_url="http://view.reef.test",
    ) as client:
        response = await client.get("/lib/viewer.js", headers={"origin": "null"})
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "*"
        assert response.headers["cache-control"] == "no-cache"
        assert "etag" in response.headers
        again = await client.get(
            "/lib/viewer.js", headers={"if-none-match": response.headers["etag"]}
        )
        assert again.status_code == 304
        assert again.headers["access-control-allow-origin"] == "*"
        assert (await client.head("/frame")).status_code == 200
        assert (await client.head("/lib/viewer.js")).content == b""


@pytest.mark.parametrize(
    "path",
    [
        "/lib/..%2findex.html",
        "/lib/%2e%2e%2f../private.txt",
        "/lib/escape.js",
        "/lib/",
        "/lib/missing.js",
        "/frame/",
        "/app",
        "/.well-known/oauth-authorization-server",
    ],
)
async def test_only_viewer_files_are_served(viewer, path):
    """Traversal, symlink escape, missing files and other paths stay closed."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()),
        base_url="http://view.reef.test",
    ) as client:
        assert (await client.get(path)).status_code == 404
        assert (await client.post("/frame")).status_code == 404


async def test_a_malformed_host_is_not_the_view_host(viewer):
    """A broken Host header gets the main app's answer, not a server error."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()), base_url="http://upstream"
    ) as client:
        response = await client.get("/frame", headers={"host": "[broken"})
    assert response.status_code == 404


async def test_main_host_never_serves_frame(viewer):
    """The viewer cannot run on the host that owns sessions."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()), base_url="https://reef.test"
    ) as client:
        assert (await client.get("/frame")).status_code == 404


@pytest.mark.parametrize(
    "base", ["https://REEF.test:443/app?x=1#top", "https://reef.test/app"]
)
async def test_app_origin_matches_browser_serialization(viewer, monkeypatch, base):
    """The message check uses the same canonical origin the browser sends."""
    monkeypatch.setattr(get_settings().web, "base_url", base)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()),
        base_url="http://view.reef.test",
    ) as client:
        response = await client.get("/frame")
    assert 'content="https://reef.test"' in response.text
    assert (
        "frame-ancestors https://reef.test"
        in response.headers["content-security-policy"]
    )


async def test_empty_setting_preserves_existing_routes(viewer, monkeypatch):
    """S1.5: no configured view host means no change to ordinary serving."""
    monkeypatch.setattr(get_settings().web, "view_origin", "")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mcp.http_app()),
        base_url="http://view.reef.test",
    ) as client:
        assert (await client.get("/api/me")).status_code == 401
        assert (await client.get("/frame")).status_code == 404


@pytest.mark.parametrize(
    ("name", "keeps_data"),
    [("frame-headers.json", False), ("frame-data-headers.json", True)],
)
def test_browser_tests_use_the_real_policy(viewer, name, keeps_data):
    """The escape tests prove something only under the headers we really send."""
    slots = {
        "{app_origin}": "https://reef.test",
        "{view_origin}": "https://view.reef.test",
    }
    text = (Path("frontend/e2e") / name).read_text()
    for slot, origin in slots.items():
        text = text.replace(slot, origin)
    assert json.loads(text) == frame_headers(keeps_data=keeps_data)


def test_real_viewer_origin_slot():
    """A shipped viewer must keep the agreed meta-tag placeholder."""
    path = Path("frontend/dist-view/index.html")
    if not path.exists():
        pytest.skip("Viewer build is supplied by the frontend worker")
    assert (
        '<meta name="reef-app-origin" content="__REEF_APP_ORIGIN__"' in path.read_text()
    )


async def test_data_frame_excludes_external_libraries(viewer):
    """A response header, not source markup, removes the two external library hosts."""
    app = mcp.http_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        response = await client.get("http://view.reef.test/frame/data")
        assert response.status_code == 200
        policy = response.headers["content-security-policy"]
        assert "cdnjs.cloudflare.com" not in policy
        assert "cdn.jsdelivr.net" not in policy
        assert "https://view.reef.test/lib/" in policy
        assert "connect-src 'none'" in policy
        assert "frame-src 'none'" in policy
        assert (await client.get("http://reef.test/frame/data")).status_code == 404
        assert (
            "cdnjs.cloudflare.com"
            in (await client.get("http://view.reef.test/frame")).headers[
                "content-security-policy"
            ]
        )
