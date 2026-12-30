"""Opt-in actual local browser evidence, never external provider authentication."""

import asyncio
import os
import socket
from pathlib import Path

import pytest

from reef.config import get_settings

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    not os.environ.get("REEF_TRIP_CAPTURE_DIR"), reason="Opt-in local browser capture"
)
@pytest.mark.parametrize("width", [1280, 390])
async def test_real_trip_ui(api, world, seed, monkeypatch, width):
    import uvicorn

    from reef.server import mcp
    from reef.web.session import seal

    assert get_settings().database.test_url.endswith("/reef_plg_entry_test")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
    monkeypatch.setattr(get_settings().web, "base_url", origin)
    monkeypatch.setattr(get_settings().web, "static_dir", str(ROOT / "frontend/dist"))
    server = uvicorn.Server(
        uvicorn.Config(mcp.http_app(), log_level="warning", lifespan="off")
    )
    task = asyncio.create_task(server.serve(sockets=[sock]))
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        env = dict(
            os.environ,
            REEF_TRIP_ORIGIN=origin,
            REEF_TRIP_WIDTH=str(width),
            REEF_TRIP_COOKIE=seal(world[0].id, world[0].email, secret="test-secret"),
        )
        process = await asyncio.create_subprocess_exec(
            "node",
            "--experimental-strip-types",
            "e2e/trip-example.capture.ts",
            cwd=ROOT / "frontend",
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), timeout=100)
        assert process.returncode == 0, output.decode()
        assert (
            await seed.fetchval(
                "SELECT count(*) FROM engrams WHERE path LIKE 'trip-example-%'"
            )
            == 1
        )
    finally:
        if process and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                process.kill()
                await process.wait()
        server.should_exit = True
        await task
        sock.close()
