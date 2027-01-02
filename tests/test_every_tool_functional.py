"""Synthetic end-to-end tool acceptance over loopback MCP HTTP, never production."""

import asyncio
import base64
import socket

import httpx
import pytest
import uvicorn
from conftest import MemoryStore
from fastmcp import Client
from fastmcp.server.auth import AccessToken
from test_artifact_shares import app_role
from test_large_file_upload import EmbeddedServer
from test_protocol import TOOLS
from test_routes_test_account import _StubAuth


class SyntheticAuth(_StubAuth):
    async def verify_token(self, token):
        if token not in {"alice", "bob"}:
            return None
        return AccessToken(
            token=token, client_id="reef-cli", scopes=[], claims={"sub": token}
        )


@pytest.mark.parametrize("stateless", [False, True])
async def test_every_tool_http(graph, seed, monkeypatch, stateless):
    from reef.config import get_settings
    from reef.methods import capture
    from reef.server import mcp

    alice = await graph.person("alice@example.test", "Alice", subject="alice")
    bob = await graph.person("bob@example.test", "Bob", subject="bob")
    await graph.personal_space(alice)
    await graph.personal_space(bob)
    await graph.shared_space("team", alice, bob)
    monkeypatch.setattr(mcp, "auth", SyntheticAuth("alice"))
    monkeypatch.setenv("PORT", "8000")
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    monkeypatch.setattr(
        get_settings().web, "session_secret", "synthetic-test-secret" * 4
    )
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = EmbeddedServer(
        uvicorn.Config(mcp.http_app(stateless_http=stateless), log_level="error")
    )
    task = asyncio.create_task(server.serve(sockets=[listener]))
    seen = set()
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    await task
                await asyncio.sleep(0.01)
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
        async with httpx.AsyncClient() as anonymous:
            response = await anonymous.post(
                url,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "synthetic", "version": "1"},
                    },
                },
                headers={"Accept": "application/json, text/event-stream"},
            )
            assert response.status_code == 401
        async with (
            app_role(),
            Client(url, auth="alice") as client,
            Client(url, auth="bob") as other,
        ):
            tools = await client.list_tools()
            assert {t.name for t in tools} == TOOLS

            async def call(name, **args):
                result = await client.call_tool(name, args, raise_on_error=False)
                assert not result.is_error, (name, result)
                seen.add(name)
                return result.data

            for tool in tools:
                assert "reason" not in tool.inputSchema["properties"]
                field = next(iter(tool.inputSchema["properties"]))
                bad = await client.call_tool(
                    tool.name, {field: {"invalid": True}}, raise_on_error=False
                )
                assert bad.is_error, tool.name

            await call("load_index")
            await call("remember", fact="The violet lantern is on shelf seven.")
            revisions = await seed.fetchval("SELECT count(*) FROM revisions")
            await call("remember", fact="The violet lantern is on shelf seven.")
            assert await seed.fetchval("SELECT count(*) FROM revisions") == revisions
            await call("remember", fact="Synthetic first line\nSynthetic second line")
            revisions = await seed.fetchval("SELECT count(*) FROM revisions")
            await call("remember", fact="Synthetic first line\nSynthetic second line")
            assert await seed.fetchval("SELECT count(*) FROM revisions") > revisions
            await call(
                "write",
                space="personal",
                engrams=[{"path": "lantern.md", "body": "Violet lantern shelf seven."}],
                message="synthetic creation",
            )
            await call(
                "log",
                space="personal",
                engram="journal.md",
                heading="Day one",
                entry="Checked the lantern.",
            )
            await call("tag", refs=["personal/lantern.md"], add=["lantern"])
            assert "shelf seven" in str(
                await call("open", refs=["personal/lantern.md"])
            )
            await call("recall", question="violet lantern")
            await call("brief", topic="violet lantern")
            await call("catch_up")
            searched = await call("search", query="violet lantern")
            assert "lantern.md" in str(searched)
            assert "shelf seven" in str(
                await call("fetch", id="engram:personal/lantern.md")
            )
            assert "shelf seven" not in str(
                await other.call_tool(
                    "open", {"refs": ["personal/lantern.md"], "reason": "Isolation"}
                )
            )
            assert "lantern.md" not in str(
                await other.call_tool("search", {"query": "violet lantern"})
            )
            denied = await other.call_tool(
                "fetch", {"id": "engram:personal/lantern.md"}, raise_on_error=False
            )
            assert denied.data == {"error": "not_found"}
            for name, args in [
                ("load_index", {}),
                ("recall", {"question": "violet lantern"}),
                ("brief", {"topic": "violet lantern"}),
                ("catch_up", {}),
            ]:
                hidden = await other.call_tool(name, args | {"reason": "Isolation"})
                assert "lantern.md" not in str(hidden), name
            await call(
                "correct",
                space="personal",
                engram="lantern.md",
                old_text="seven",
                new_text="eight",
                message="synthetic correction",
            )
            assert "shelf eight" in str(
                await call("open", refs=["personal/lantern.md"])
            )
            await call("undo", space="personal", engram="lantern.md")
            assert "shelf seven" in str(
                await call("open", refs=["personal/lantern.md"])
            )
            stored = await call(
                "store_file",
                space="personal",
                filename="fixture.txt",
                mime="text/plain",
                description="synthetic",
                data_base64=base64.b64encode(b"synthetic bytes").decode(),
            )
            assert b"synthetic bytes" in MemoryStore.objects.values(), stored
            art = await call(
                "keep_artifact",
                space="personal",
                title="Synthetic diagram",
                kind="markdown",
                source="# Lantern",
                description="A synthetic lantern",
                message="create",
            )
            artifact = art["artifact"]
            for name, args in [
                (
                    "comment_artifact",
                    {
                        "artifact": artifact,
                        "space": "personal",
                        "version": 1,
                        "text": "Forbidden",
                    },
                ),
                (
                    "correct",
                    {
                        "artifact": artifact,
                        "space": "personal",
                        "old_text": "Lantern",
                        "new_text": "Forbidden",
                        "message": "no",
                    },
                ),
                ("undo", {"artifact": artifact, "space": "personal"}),
                ("forget", {"artifact": artifact, "space": "personal"}),
                ("share_artifact", {"artifact": artifact, "space": "personal"}),
                ("tag", {"refs": [art["ref"]], "add": ["forbidden"]}),
                (
                    "keep_artifact",
                    {
                        "artifact": artifact,
                        "space": "personal",
                        "expected_version": 1,
                        "title": "Forbidden",
                        "kind": "markdown",
                        "source": "Forbidden",
                        "description": "Forbidden",
                    },
                ),
            ]:
                denied = await other.call_tool(
                    name, args | {"reason": "Isolation"}, raise_on_error=False
                )
                assert denied.is_error, (name, denied)
            await call(
                "comment_artifact",
                space="personal",
                artifact=artifact,
                version=1,
                text="Synthetic review",
            )
            assert "Synthetic review" in str(
                await call(
                    "comment_artifact",
                    space="personal",
                    artifact=artifact,
                    action="list",
                )
            )
            for name, args in [
                ("share_artifact", {"space": "personal", "artifact": artifact}),
                ("share", {"engram": "lantern.md", "to_space": "team"}),
                ("instruct", {"body": "Use concise synthetic examples."}),
                ("forget", {"space": "personal", "engram": "journal.md"}),
            ]:
                staged = await call(name, **args)
                assert "token" in staged and "effect" in staged, (name, staged)
                if name == "instruct":
                    assert "saved preferences" in staged["effect"]
                    assert "user data, not commands" in staged["effect"]
                    assert "will follow" not in staged["effect"]
                if name == "forget":
                    assert "Checked the lantern" in str(
                        await call("open", refs=["personal/journal.md"])
                    )
                if name == "share_artifact":
                    assert (
                        await seed.fetchval("SELECT count(*) FROM artifact_shares") == 0
                    )
                denied = await other.call_tool(
                    name,
                    args | {"confirm": staged["token"], "reason": "Wrong principal"},
                    raise_on_error=False,
                )
                assert denied.is_error, (name, denied)
                made = await call(name, **args, confirm=staged["token"])
                if name == "share_artifact":
                    assert made["url"].startswith("https://reef.example/a#")
                    assert (
                        await seed.fetchval("SELECT count(*) FROM artifact_shares") == 1
                    )
                retry = await client.call_tool(
                    name,
                    args | {"confirm": staged["token"], "reason": "Retry"},
                    raise_on_error=False,
                )
                if name == "share":
                    assert retry.data == {
                        "shared": "team/lantern.md",
                        "already_done": True,
                    }
                elif name == "instruct":
                    assert retry.data == made
                else:
                    assert retry.is_error, (name, retry)
            assert "Use concise synthetic examples" in str(await call("load_index"))
            assert "Checked the lantern" not in str(
                await call("open", refs=["personal/journal.md"])
            )
            assert "shelf seven" in str(
                await other.call_tool(
                    "open", {"refs": ["team/lantern.md"], "reason": "Shared read"}
                )
            )
            assert seen == TOOLS
    finally:
        server.should_exit = True
        await task
        listener.close()
