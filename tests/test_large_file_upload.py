"""Binary CLI uploads use verified OAuth credentials and ordinary file permissions."""

import asyncio
import hashlib
import json
import logging
import os
import shutil
import socket
import sys
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import uvicorn
from conftest import MemoryStore, _login
from fastmcp import FastMCP
from test_routes_test_account import _StubAuth

from reef.methods import capture
from reef.web.routes_api import register_api_routes

SERVER = FastMCP("binary-upload-test", auth=_StubAuth("large-file-owner"))


class EmbeddedServer(uvicorn.Server):
    """The test owns one listener, not pytest's process signal handlers.

    SSE's shutdown watcher discovers Uvicorn through SIGTERM's handler.
    Letting this embedded server install it makes later ASGI tests inherit
    its global stopped state after this listener closes.
    """

    @contextmanager
    def capture_signals(self):
        """Leave process signals to the test runner; stop via should_exit."""
        yield


@pytest.fixture
def stored(monkeypatch):
    """Keep synthetic uploads in memory, never in the configured bucket."""
    MemoryStore.objects.clear()
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    return MemoryStore.objects


@pytest_asyncio.fixture
async def upload_api(graph):
    """Use the real provider middleware with an isolated fictional person."""
    owner = await graph.person(
        "upload@example.test", "Upload", subject="large-file-owner"
    )
    await graph.personal_space(owner)
    register_api_routes(SERVER)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=SERVER.http_app()),
        base_url="https://reef.example",
    ) as client:
        yield client, owner


async def test_binary_upload_keeps_100_mb_and_metadata_without_browser_session(
    upload_api, stored, seed, monkeypatch, caplog, captured
):
    """The actual HTTP route accepts the full ceiling using a verified token."""
    api, _owner = upload_api
    from reef.config import get_settings

    monkeypatch.setattr(get_settings().calls, "log", True)
    caplog.set_level(logging.DEBUG)
    data = b"binary-original\x00".ljust(100_000_000, b"x")
    response = await api.post(
        "/api/uploads/personal",
        files={"file": ("original.bin", data, "application/octet-stream")},
        data={
            "description": "A whole original",
            "reason": "keep the original intact",
            "folder": "Work/Originals",
            "tags": ["original", "work"],
        },
        headers={"Authorization": "Bearer good-token"},
    )
    assert response.status_code == 200, response.text
    kept = response.json()
    assert kept["size"] == len(data)
    assert kept["folder"] == "Work/Originals"
    assert set(kept["tags"]) == {"original", "work"}
    assert stored[kept["key"]] == data
    assert "set-cookie" not in response.headers
    assert await seed.fetchval("SELECT count(*) FROM browser_sessions") == 0
    logged = await seed.fetchrow("SELECT method, writer, reason, outcome FROM call_log")
    assert dict(logged) == {
        "method": "store_file",
        "writer": "assistant",
        "reason": "",
        "outcome": "ok",
    }

    assert "keep the original intact" not in response.text
    assert "keep the original intact" not in caplog.text
    for span in captured.spans:
        assert "keep the original intact" not in str(span.attributes)
        assert "keep the original intact" not in str(span.events)
    assert await seed.fetchval("SELECT duration_ms >= 0 FROM call_log")
    assert await seed.fetchval("SELECT returned FROM call_log") == 1


@pytest.mark.parametrize("token", [None, "wrong-token"])
async def test_binary_upload_refuses_unverified_token_even_with_browser_cookie(
    upload_api, stored, seed, token
):
    """A session cookie cannot authorize the CSRF-free bearer-only endpoint."""
    api, owner = upload_api
    _login(api, owner)
    sent = False

    async def body():
        nonlocal sent
        sent = True
        yield b"should not be consumed"

    response = await api.post(
        "/api/uploads/personal",
        content=body(),
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )
    assert response.status_code == 401
    assert not sent
    assert not stored
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0


async def test_binary_upload_refuses_unknown_space_and_oversize(
    upload_api, stored, monkeypatch
):
    """Neither a guessed destination nor oversized bytes may be stored."""
    from reef.config import get_settings

    api, _ = upload_api
    headers = {"Authorization": "Bearer good-token"}
    file = {"file": ("test.bin", b"abc", "application/octet-stream")}
    response = await api.post("/api/uploads/missing", files=file, headers=headers)
    assert response.status_code == 404
    monkeypatch.setattr(get_settings().files, "max_bytes", 2)
    response = await api.post("/api/uploads/personal", files=file, headers=headers)
    assert response.status_code == 400
    assert response.json()["error"] == "file_too_large"
    assert not stored


async def test_binary_upload_cannot_write_a_viewers_shared_space(
    upload_api, graph, stored
):
    """The bearer route preserves the same writable-space rule as the app."""
    api, viewer = upload_api
    owner = await graph.person("owner@example.test", "Owner")
    space = await graph.shared_space("team", owner)
    await graph.add_membership(viewer, space, "viewer", alias="team")
    response = await api.post(
        "/api/uploads/team",
        files={"file": ("test.bin", b"abc", "application/octet-stream")},
        headers={"Authorization": "Bearer good-token"},
    )
    assert response.status_code == 403
    assert not stored


@pytest.mark.parametrize("bounded", [False, True])
@pytest.mark.parametrize("language", ["python", "node"])
async def test_real_cli_uploads_a_hundred_mb_over_http(
    upload_api, stored, tmp_path, language, bounded, seed, monkeypatch
):
    """Both executable clients keep all bytes over real HTTP and verified auth."""
    from reef.config import get_settings

    monkeypatch.setattr(get_settings().workload, "enabled", bounded)
    await seed.execute(
        "UPDATE persons SET joined_open_door=true WHERE id=$1", upload_api[1].id
    )
    root = Path(__file__).resolve().parents[1]
    if language == "node":
        node = shutil.which("node")
        entry = root / "clients/ts/dist/index.js"
        if not node or not entry.exists():
            pytest.skip("Build the Node CLI before its HTTP integration check")
        command = [node, str(entry)]
    else:
        command = [sys.executable, "-m", "reef_cli.cli"]
    file = tmp_path / "original.bin"
    with file.open("wb") as source:
        source.write(b"whole original\x00")
        source.truncate(100_000_000)
    with file.open("rb") as source:
        expected = hashlib.file_digest(source, "sha256").hexdigest()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = EmbeddedServer(uvicorn.Config(SERVER.http_app(), log_level="error"))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    process = None
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                    pytest.fail("HTTP server stopped before starting")
                await asyncio.sleep(0.01)
        process = await asyncio.create_subprocess_exec(
            *command,
            "--url",
            f"http://127.0.0.1:{port}/mcp",
            "--compact",
            "store-file",
            "personal",
            str(file),
            "--description",
            "A whole original",
            "--folder",
            "Work/Originals",
            "--tag",
            "original",
            env={
                **os.environ,
                "REEF_ACCESS_TOKEN": "good-token",
                "REEF_CONFIG_DIR": str(tmp_path / "config"),
                "PYTHONPATH": str(root / "clients/python/src"),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
        assert process.returncode == 0, stderr.decode()
        result = json.loads(stdout)["data"]
        assert result["size"] == 100_000_000
        assert await seed.fetchval("SELECT count(*) FROM workload_events") == (
            1 if bounded else 0
        )
        if bounded:
            assert (
                await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events")
                == 100_000_000
            )
        assert result["folder"] == "Work/Originals"
        assert result["tags"] == ["original"]
        assert hashlib.sha256(stored[result["key"]]).hexdigest() == expected
        assert len(stored) == 1
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await asyncio.wait_for(serving, timeout=10)
        listener.close()
