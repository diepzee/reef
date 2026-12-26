"""Literal resource names survive the browser, router and real API.

Browser check (against local fixtures only)::

    cd frontend && bun run build && cd ..
    REEF_BROWSER_TESTS=1 uv run --with playwright python scripts/run_tests.py \
        tests/test_web_resource_urls.py -q

Install Chromium with ``uv run --with playwright playwright install chromium``.
Use REEF_TEST_DATABASE_URL to select an isolated test cluster.
"""

import asyncio
import os
import socket
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

import pytest
import uvicorn
from conftest import Store, _login, caller_for, save_as
from starlette.responses import PlainTextResponse

from reef.attachments import add_attachment
from reef.config import get_settings


@asynccontextmanager
async def local_app(app):
    """Serve the real ASGI app on a temporary loopback port."""

    async def fixture_app(scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/fixture-download":
            await PlainTextResponse("Local file bytes.")(scope, receive, send)
        else:
            await app(scope, receive, send)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(fixture_app, lifespan="off", log_level="error")
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            await task


PATHS = [
    "folder/vraag?#.md",
    "map/ideeën voor morgen: één.md",
    r"a\..\..\b.md",
    "folder/%2e%2e/literal%2Fname.md",
    "folder/%2F..%2F..%2Findex.md",
    "folder/100%.md",
    "folder/ordinary.md",
    "folder/.../note.md",
    "folder//note.md",
    "/leading.md",
]


async def stored_note(seed, alice, path, number=0):
    """Seed a legacy literal name without relaxing new-name validation."""
    note = await save_as(
        caller_for(alice), "team", f"fixture-{number}.md", f"Literal fixture {number}."
    )
    await seed.execute("UPDATE engrams SET path = $1 WHERE id = $2", path, note.id)
    return note


@pytest.mark.parametrize("path", PATHS)
async def test_api_roundtrips_stored_literal_names(api, world, seed, path):
    """Real storage and routing preserve GET, PUT and DELETE identity."""
    alice, _, _ = world
    await stored_note(seed, alice, path)
    _login(api, alice)
    url = f"/api/engrams/team/{quote(path)}"
    response = await api.get(url)
    assert response.status_code == 200
    assert response.json()["path"] == path
    response = await api.put(
        url,
        json={"body": "Updated literal fixture.", "message": "edit"},
        headers={"X-Reef-Csrf": "1"},
    )
    assert response.status_code == 200
    assert response.json()["path"] == path
    response = await api.delete(url, headers={"X-Reef-Csrf": "1"})
    assert response.status_code == 200
    assert (await api.get(url)).status_code == 404


@pytest.mark.skipif(
    os.environ.get("REEF_BROWSER_TESTS") != "1",
    reason="opt-in local Chromium check; see module instructions",
)
@pytest.mark.parametrize("space", ["team", "ploeg één?#:\\"])
async def test_browser_reads_stored_literal_note(api, world, seed, monkeypatch, space):
    """Observe Chromium's request URLs through read, edit, conflict and delete."""
    from playwright.async_api import async_playwright, expect

    alice, _, team = world
    for number, path in enumerate(PATHS):
        await stored_note(seed, alice, path, number)
    await stored_note(seed, alice, "folder/../blocked.md", len(PATHS))
    await save_as(
        caller_for(alice), "team", "wiki.md", "[[folder/ordinary.md|Ordinary link]]"
    )
    attachment = await add_attachment(
        caller_for(alice).principal,
        "team",
        b"Local file bytes.",
        "text/plain",
        filename="local file.txt",
        description="Local fixture",
        store=Store(),
    )
    key = "folder/ideeën?#:%2F.txt"
    await seed.execute(
        "UPDATE attachments SET object_key = $1 WHERE id = $2", key, attachment.id
    )
    await seed.execute(
        "UPDATE memberships SET alias = $1 WHERE person_id = $2 AND space_id = $3",
        space,
        alice.id,
        team.id,
    )

    # The server signs no real object-store request, and the browser cannot leave loopback.
    class LocalStore:
        async def signed_url(self, object_key, *_args, **_kwargs):
            assert object_key == key
            return "/fixture-download"

    monkeypatch.setattr("reef.web.routes_api.S3ObjectStore", LocalStore)
    monkeypatch.setattr(get_settings().dev, "insecure", True)
    _login(api, alice)
    async with local_app(api._transport.app) as origin, async_playwright() as driver:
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
            requests = []
            context.on(
                "request",
                lambda request: requests.append((request.method, request.url)),
            )
            encoded_space = quote(space, safe="")

            for number, path in enumerate(PATHS):
                requests.clear()
                api_path = f"/api/engrams/{encoded_space}/{quote(path)}"
                route_path = quote(path, safe="" if "" in path.split("/") else "/")
                await page.goto(f"{origin}/app/s/{encoded_space}/engram/{quote(path)}")
                await expect(page.locator(".reading-body")).to_have_text(
                    f"Literal fixture {number}."
                )
                await page.get_by_role("link", name="Edit", exact=True).click()
                await expect(page.get_by_label("Body", exact=True)).to_have_value(
                    f"Literal fixture {number}."
                )
                await page.get_by_label("Body", exact=True).fill(
                    f"Edited fixture {number}."
                )
                # Force a real version conflict; the editor must re-read this exact name.
                result = await api.put(
                    api_path,
                    json={"body": "Concurrent fixture.", "message": "edit"},
                    headers={"X-Reef-Csrf": "1"},
                )
                assert result.status_code == 200
                await page.get_by_role("button", name="Save", exact=True).click()
                await expect(page.locator("#editor-latest")).to_have_value(
                    "Concurrent fixture."
                )
                await page.get_by_role("button", name="Save", exact=True).click()
                await expect(page.locator(".reading-body")).to_have_text(
                    f"Edited fixture {number}."
                )
                # Generated links from the space list preserve the same resource.
                await page.goto(f"{origin}/app/s/{encoded_space}")
                await page.locator(
                    f'.item-name[href="/app/s/{encoded_space}/engram/{route_path}"]'
                ).click()
                await expect(page.locator(".reading-body")).to_have_text(
                    f"Edited fixture {number}."
                )
                calls = [
                    (method, urlsplit(url))
                    for method, url in requests
                    if "/api/engrams/" in url
                ]
                assert calls
                assert {url.path for _, url in calls} == {api_path}
                assert all(not url.query and not url.fragment for _, url in calls)
                assert {method for method, _ in calls} == {"GET", "PUT"}
                # Only expected app endpoints are requested, including the member roster.
                allowed = {
                    api_path,
                    "/api/me",
                    "/api/index",
                    "/api/folders",
                    "/api/items",
                    f"/api/spaces/{encoded_space}/members",
                    f"/api/spaces/{encoded_space}/settings",
                    "/api/release-notes",
                }
                assert {
                    urlsplit(url).path for _, url in requests if "/api/" in url
                } <= allowed

            # Keep the existing wiki grammar (backslash aliases are plain text).
            await page.goto(f"{origin}/app/s/{encoded_space}/engram/wiki.md")
            if space == "team":
                await page.get_by_role("link", name="Ordinary link", exact=True).click()
                await expect(page.locator(".reading-body")).to_have_text(
                    "Edited fixture 6."
                )
            else:
                await expect(page.locator(".reading-body")).to_have_text(
                    "[[folder/ordinary.md|Ordinary link]]"
                )

            # A nested dot name cannot safely occupy URL path segments. No resource call.
            for view, unsafe_path in (
                ("engram", "folder%2F..%2Fblocked.md"),
                ("e", "folder%2F%2e%2e%2Fblocked.md"),
            ):
                requests.clear()
                await page.goto(f"{origin}/app/s/{encoded_space}/{view}/{unsafe_path}")
                await expect(page.locator(".notice")).to_contain_text("dot segments")
                assert {
                    urlsplit(url).path for _, url in requests if "/api/" in url
                } <= {
                    "/api/me",
                    "/api/index",
                    "/api/folders",
                    "/api/release-notes",
                    f"/api/spaces/{encoded_space}/members",
                }

            requests.clear()
            await page.goto(f"{origin}/app/s/team%2F..%2F..%2Fapi/engram/note.md")
            await expect(page.locator(".notice")).to_contain_text("slash")
            assert {urlsplit(url).path for _, url in requests if "/api/" in url} <= {
                "/api/me",
                "/api/index",
                "/api/folders",
                "/api/release-notes",
            }

            # The list of a space opens a file; its actual request reaches the real
            # attachment lookup, then the local signed-URL stand-in.
            await page.goto(f"{origin}/app/s/{encoded_space}")
            await page.get_by_role(
                "button", name="File: local file.txt", exact=True
            ).click()
            requests.clear()
            async with context.expect_page() as opened:
                await page.get_by_role("link", name="Open file", exact=True).click()
            download = await opened.value
            await expect(download.locator("body")).to_have_text("Local file bytes.")
            file_urls = [urlsplit(url) for _, url in requests if "/api/files/" in url]
            assert {url.path for url in file_urls} == {
                f"/api/files/{encoded_space}/{quote(key)}"
            }
            assert all(not url.query and not url.fragment for url in file_urls)
            await download.close()

            # Deleting also uses the exact name, and leaves no stored fixture behind.
            path = PATHS[0]
            requests.clear()
            await page.goto(f"{origin}/app/s/{encoded_space}/engram/{quote(path)}")
            await page.get_by_role("button", name="Delete this engram…").click()
            await page.get_by_role("button", name="Delete permanently").click()
            await page.wait_for_url(f"{origin}/app/s/{encoded_space}")
            assert [
                (method, urlsplit(url).path)
                for method, url in requests
                if method == "DELETE"
            ] == [("DELETE", f"/api/engrams/{encoded_space}/{quote(path)}")]
            assert (
                await api.get(f"/api/engrams/{encoded_space}/{quote(path)}")
            ).status_code == 404
            assert external == []
        finally:
            await browser.close()
