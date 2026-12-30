"""Synthetic editorial evidence against real Reef APIs; never a provider trial.

Use only reef_plg_entry_test. Browser capture is opt-in via
REEF_CONTENT_CAPTURE_DIR and needs the built frontend plus Playwright.
"""

import asyncio
import json
import os
import socket
from pathlib import Path

import pytest
from conftest import MemoryStore, _login, caller_for
from filefixtures import encrypted_pdf

from reef import filetext, thumbnails
from reef.config import get_settings
from reef.methods import Caller, capture, find
from reef.web import routes_api
from reef.worker import drain

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "docs/content-wave/fixtures"
SCENARIO = json.loads((FIXTURES / "scenario.json").read_text())
CSRF = {"X-Reef-Csrf": "1"}


@pytest.fixture
def local_files(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings.reading, "enabled", True)
    monkeypatch.setattr(settings.embedding, "url", "")
    for module in (capture, find, filetext, thumbnails, routes_api):
        monkeypatch.setattr(module, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    return settings


def evidence(name, value):
    """Export only explicit synthetic observations, never cookies or account IDs."""
    if destination := os.environ.get("REEF_CONTENT_CAPTURE_DIR"):
        folder = Path(destination)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.json").write_text(json.dumps(value, indent=2) + "\n")


@pytest.mark.parametrize("kind", ["readable", "scanned", "capped", "locked", "off"])
async def test_manual_processing_and_source(
    api, world, seed, local_files, monkeypatch, kind
):
    _login(api, world[0])
    if kind == "capped":
        monkeypatch.setattr(local_files.reading, "pages_per_file", 1)
    if kind == "off":
        monkeypatch.setattr(local_files.reading, "enabled", False)
    data = (
        encrypted_pdf()
        if kind == "locked"
        else (
            FIXTURES / f"lantern-{'scanned' if kind == 'scanned' else 'readable'}.pdf"
        ).read_bytes()
    )
    response = await api.post(
        "/api/spaces/personal/files",
        files={"file": (f"lantern-{kind}.pdf", data, "application/pdf")},
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    key = response.json()["key"]
    assert MemoryStore.objects[key] == data
    await drain("content-evidence")
    row = dict(
        await seed.fetchrow("SELECT text_status, pages, text_error FROM attachments")
    )
    pages = [
        dict(p)
        for p in await seed.fetch(
            "SELECT number,text,reader,model FROM file_pages ORDER BY number"
        )
    ]
    expected = {
        "readable": "read",
        "scanned": "read",
        "capped": "partly_read",
        "locked": "unreadable",
        "off": None,
    }[kind]
    assert row["text_status"] == expected, row
    if kind in {"readable", "scanned", "capped"}:
        assert len(pages) == (1 if kind == "capped" else 2)
        assert SCENARIO["expected_pdf"] in pages[0]["text"]
        assert pages[0]["reader"] == ("tesseract" if kind == "scanned" else "pdf-text")
        hits = await find.recall(
            caller_for(world[0]), "Synthetic manual check", question="violet lantern"
        )
        hit = next(h for h in hits if h.get("kind") == "file" and h.get("page") == 1)
        assert "16:30" in hit["passage"]
        opened = await find.open(
            caller_for(world[0]), "Check saved source", [hit["ref"]]
        )
        assert "16:30" in opened[0]["text"]
    if kind == "locked":
        assert row["text_error"] == "Encrypted"
    original = await api.get(f"/api/files/personal/{key}", follow_redirects=False)
    assert original.status_code in {302, 303, 307}
    evidence(
        f"pdf-{kind}",
        {
            "status": row,
            "pages": pages,
            "original_bytes_match": True,
            "original_redirect_status": original.status_code,
            "object_storage": "in-memory substitute; no real S3",
            "provider": "not exercised",
        },
    )


@pytest.mark.parametrize("writer", ["web", "tool"])
async def test_decision_update_is_visible_to_a_new_tool_session(
    api, world, seed, local_files, writer
):
    _login(api, world[0])
    observations = []
    for version, value in enumerate((SCENARIO["initial"], SCENARIO["updated"])):
        item = {
            "path": "lantern-decision.md",
            "body": value,
            "title": SCENARIO["decision_title"],
            "expected_version": version,
        }
        if writer == "web":
            response = await api.put(
                "/api/engrams/personal/lantern-decision.md",
                json={**item, "message": "Synthetic editorial decision"},
                headers=CSRF,
            )
            assert response.status_code == 200, response.text
        else:
            saved = await capture.write(
                Caller(caller_for(world[0]).principal, "assistant", "synthetic-writer"),
                "Save synthetic decision",
                "personal",
                [item],
                "Synthetic editorial decision",
            )
            assert saved == [{"engram": "lantern-decision.md", "version": version + 1}]
        # Two direct method callers prove fresh stored reads, not Claude/ChatGPT sessions.
        for session in ("synthetic-a", "synthetic-b"):
            caller = Caller(caller_for(world[0]).principal, "assistant", session)
            hits = await find.recall(
                caller, "Read current synthetic decision", question="Lantern crate"
            )
            hit = next(h for h in hits if "lantern-decision.md" in h["ref"])
            opened = await find.open(caller, "Inspect current source", [hit["ref"]])
            assert value in opened[0]["body"]
            observations.append(
                {
                    "writer": writer,
                    "reader": session,
                    "version": version + 1,
                    "text": opened[0]["body"],
                }
            )
    _login(api, world[1])
    assert (
        await api.get("/api/engrams/personal/lantern-decision.md")
    ).status_code == 404
    evidence(
        f"decision-update-{writer}",
        {
            "observations": observations,
            "different_identity": "404",
            "provider_cache_or_propagation": "not measured",
        },
    )


@pytest.mark.skipif(
    not os.environ.get("REEF_CONTENT_CAPTURE_DIR"),
    reason="Opt-in local browser evidence; see docs/content-wave/validation.md",
)
@pytest.mark.parametrize(
    "width,assistant",
    [
        (1280, "Claude"),
        (390, "Claude"),
        (1280, "ChatGPT"),
        (390, "ChatGPT"),
        (1280, "Upload link"),
        (390, "Upload link"),
    ],
)
async def test_capture_real_reef_ui(
    api, world, local_files, monkeypatch, width, assistant
):
    import uvicorn
    from starlette.responses import Response

    from reef.server import mcp
    from reef.web.session import seal
    from reef.web.static import register_static_routes

    register_static_routes(mcp)
    # Only signed object delivery is substituted; uploads and processing use real routes.
    route = "/__content_fixture_object/{key:path}"
    if not getattr(mcp, "_content_fixture_route", False):

        @mcp.custom_route(route, methods=["GET"])
        async def original(request):
            raw = MemoryStore.objects.get(request.path_params["key"])
            return (
                Response(raw, media_type="application/pdf")
                if raw
                else Response(status_code=404)
            )

        mcp._content_fixture_route = True
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    monkeypatch.setattr(local_files.web, "base_url", origin)
    monkeypatch.setattr(local_files.web, "static_dir", str(ROOT / "frontend/dist"))

    async def signed_url(self, key, expires_in, **kwargs):
        return origin + "/__content_fixture_object/" + key

    monkeypatch.setattr(MemoryStore, "signed_url", signed_url)
    server = uvicorn.Server(
        uvicorn.Config(mcp.http_app(), log_level="warning", lifespan="off")
    )
    task = asyncio.create_task(server.serve(sockets=[sock]))

    async def work():
        while True:
            await drain("content-browser")
            await asyncio.sleep(0.2)

    worker = asyncio.create_task(work())
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        upload_link = ""
        if assistant == "Upload link":
            link = await capture.store_file(
                caller_for(world[0]),
                "Synthetic manual upload",
                "personal",
                description="Invented scanned Lantern manual",
            )
            assert link["status"] == "needs_upload"
            upload_link = link["upload_url"]
        env = dict(
            os.environ,
            REEF_CONTENT_ORIGIN=origin,
            REEF_CONTENT_WIDTH=str(width),
            REEF_CONTENT_ASSISTANT=assistant,
            REEF_CONTENT_UPLOAD_LINK=upload_link,
            REEF_CONTENT_COOKIE=seal(world[0].id, world[0].email, secret="test-secret"),
        )
        process = await asyncio.create_subprocess_exec(
            "node",
            "--experimental-strip-types",
            "e2e/content-wave.capture.ts",
            cwd=ROOT / "frontend",
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), timeout=120)
        assert process.returncode == 0, output.decode()
    finally:
        if process is not None and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                process.kill()
                await process.wait()
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        server.should_exit = True
        await task
        sock.close()
