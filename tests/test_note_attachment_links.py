"""A note's stored-file destination uses the existing membership boundary.

For the opt-in browser check, build frontend/dist, install Playwright Chromium,
and run with REEF_BROWSER_TESTS=1 against an isolated REEF_TEST_DATABASE_URL::

    uv run --frozen --with playwright python -m pytest \
        tests/test_note_attachment_links.py -q
"""

import asyncio
import os
import socket
from pathlib import Path

import pytest
import uvicorn
from conftest import Store, _login, caller_for, save_as

from reef.attachments import add_attachment
from reef.config import get_settings


async def test_note_file_download_checks_membership(api, world, graph, monkeypatch):
    """Only a member can obtain a signed URL, even with the exact key."""
    alice, bob, _ = world
    outsider = await graph.person("outsider@example.test", "Outsider")
    await graph.personal_space(outsider)
    attachment = await add_attachment(
        caller_for(alice).principal,
        "team",
        b"Synthetic contract: local test only.\n",
        "text/plain",
        filename="contract.txt",
        description="Synthetic contract",
        store=Store(),
    )
    body = f"# Contract\n\n[contract]({attachment.object_key})"
    await save_as(caller_for(alice), "team", "contract.md", body)
    signed = []

    class LocalStore:
        async def signed_url(self, key, ttl, *, mime, filename):
            signed.append((key, mime, filename))
            return "/synthetic-download"

    monkeypatch.setattr("reef.web.routes_api.S3ObjectStore", LocalStore)
    _login(api, bob)
    assert (await api.get("/api/engrams/team/contract.md")).json()["body"] == body
    destination = f"/api/files/team/{attachment.object_key}"
    response = await api.get(destination)
    assert response.status_code == 302
    assert response.headers["location"] == "/synthetic-download"
    assert signed == [(attachment.object_key, "text/plain", "contract.txt")]

    _login(api, outsider)
    response = await api.get(destination)
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}
    assert "location" not in response.headers
    assert len(signed) == 1


@pytest.mark.skipif(
    os.environ.get("REEF_BROWSER_TESTS") != "1",
    reason="opt-in local browser check; see module instructions",
)
async def test_member_downloads_note_file_in_browser(api, world, monkeypatch, tmp_path):
    """Click the real rendered note and verify the actual downloaded bytes."""
    from playwright.async_api import async_playwright, expect
    from starlette.responses import FileResponse

    alice, bob, _ = world
    content = b"Synthetic contract: local test only.\n"
    stored = tmp_path / "stored.txt"

    class LocalStore:
        async def put(self, key, data, mime):
            stored.write_bytes(data)

        async def signed_url(self, key, *_args, **_kwargs):
            assert key == attachment.object_key
            return "/fixture-download"

    attachment = await add_attachment(
        caller_for(alice).principal,
        "team",
        content,
        "text/plain",
        filename="contract.txt",
        description="Synthetic contract",
        store=LocalStore(),
    )
    await save_as(
        caller_for(alice),
        "team",
        "contract.md",
        f"# Synthetic contract\n\n[contract]({attachment.object_key})",
    )
    monkeypatch.setattr("reef.web.routes_api.S3ObjectStore", LocalStore)
    monkeypatch.setattr(get_settings().dev, "insecure", True)
    _login(api, bob)

    async def local_app(scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/fixture-download":
            await FileResponse(stored, filename="contract.txt")(scope, receive, send)
        else:
            await api._transport.app(scope, receive, send)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(local_app, lifespan="off", log_level="error")
        )
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if serving.done():
                        await serving
                    await asyncio.sleep(0.01)
            origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
            async with async_playwright() as driver:
                browser = await driver.chromium.launch()
                try:
                    context = await browser.new_context()
                    await context.add_cookies(
                        [
                            {
                                "name": "reef_session",
                                "value": api.cookies.get("reef_session"),
                                "url": origin,
                            }
                        ]
                    )
                    external = []

                    async def local_only(route):
                        if not route.request.url.startswith(origin + "/"):
                            external.append(route.request.url)
                            await route.abort()
                        else:
                            await route.continue_()

                    await context.route("**/*", local_only)
                    page = await context.new_page()
                    await page.goto(f"{origin}/app/s/team/engram/contract.md")
                    link = page.locator(".reading-body").get_by_role(
                        "link", name="contract", exact=True
                    )
                    destination = f"/api/files/team/{attachment.object_key}"
                    await expect(link).to_have_attribute("href", destination)
                    async with (
                        page.expect_response(origin + destination) as requested,
                        page.expect_download() as downloaded,
                    ):
                        await link.click()
                    assert (await requested.value).status == 302
                    download = await downloaded.value
                    assert download.suggested_filename == "contract.txt"
                    assert Path(await download.path()).read_bytes() == content
                    assert external == []
                finally:
                    await browser.close()
        finally:
            server.should_exit = True
            await serving
