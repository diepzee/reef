"""Shared public request/byte bounds, not owner-role or mock-only counters."""

import asyncio
import json

import asyncpg
import pytest
import pytest_asyncio
from conftest import probe_dsn

from reef import workload
from reef.access import Principal
from reef.config import get_settings


@pytest_asyncio.fixture
async def public_people(household, seed, monkeypatch):
    monkeypatch.setattr(get_settings().workload, "enabled", True)
    people = [household["wouter"], household["partner"]]
    for p in people:
        await seed.execute("UPDATE persons SET joined_open_door=true WHERE id=$1", p.id)
    return [Principal(p.id, p.email) for p in people]


async def acquire_as(person, **limits):
    c = await asyncpg.connect(probe_dsn())
    try:
        async with c.transaction():
            await c.execute(
                "SELECT set_config('app.person_id',$1,true)", str(person.person_id)
            )
            return json.loads(
                await c.fetchval(
                    "SELECT reef_workload_acquire($1::jsonb,'work')",
                    json.dumps(workload.policy() | limits),
                )
            )
    finally:
        await c.close()


async def test_two_instances_share_atomic_principal_and_global_leases(
    public_people, seed
):
    p, q = public_people
    a, b = await asyncio.gather(
        acquire_as(p, person_active=1), acquire_as(p, person_active=1)
    )
    assert sorted("id" in r for r in (a, b)) == [False, True]
    assert max(r.get("retry_after", 0) for r in (a, b)) > 0
    assert "retry_after" in await acquire_as(q, total_active=1)
    assert await seed.fetchval("SELECT count(*) FROM workload_events") == 1
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 1


async def test_request_refusal_and_recovery_and_nested_charge(
    public_people, seed, monkeypatch
):
    p, _ = public_people
    monkeypatch.setattr(get_settings().workload, "person_minute", 1)
    async with workload.operation(p), workload.operation(p):
        pass
    assert await seed.fetchval("SELECT count(*) FROM workload_events") == 1
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    with pytest.raises(workload.WorkloadLimited) as error:
        async with workload.operation(p):
            pytest.fail("must refuse before work")
    assert 1 <= error.value.retry_after <= 60
    await seed.execute(
        "UPDATE workload_events SET created_at=created_at-interval '61 seconds'"
    )
    async with workload.operation(p):
        pass


async def test_upload_bytes_survive_deletion_and_not_double_counted(
    public_people, seed, monkeypatch
):
    p, q = public_people
    monkeypatch.setattr(get_settings().workload, "total_bytes", 10)
    async with workload.operation(p):
        await workload.upload(p, 8)
        await workload.upload(p, 8)
        await workload.upload(p, 6)
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 6
    await seed.execute("DELETE FROM spaces WHERE owner_person_id=$1", p.person_id)
    await seed.execute("DELETE FROM persons WHERE id=$1", p.person_id)
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 6
    async with workload.operation(q):
        with pytest.raises(workload.WorkloadLimited):
            await workload.upload(q, 5)
        await workload.upload(q, 4)
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 10


async def test_error_cancel_timeout_release_and_stale_cleanup(
    public_people, seed, monkeypatch
):
    p, _ = public_people
    with pytest.raises(ValueError):
        async with workload.operation(p):
            raise ValueError("synthetic")
    entered = asyncio.Event()

    async def blocked():
        async with workload.operation(p):
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(blocked())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    monkeypatch.setattr(get_settings().workload, "seconds", 1)
    with pytest.raises(workload.WorkloadUnavailable):
        async with workload.operation(p):
            await asyncio.sleep(2)
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    await acquire_as(p)
    await seed.execute(
        "UPDATE workload_leases SET expires_at=now()-interval '1 second'"
    )
    await seed.execute("UPDATE workload_events SET created_at=now()-interval '15 days'")
    async with workload.operation(p):
        assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 1
        assert await seed.fetchval("SELECT count(*) FROM workload_events") == 1


async def test_authoritative_flag_unarmed_and_no_raw_table_access(
    household, probe, seed, monkeypatch
):
    monkeypatch.setattr(get_settings().workload, "enabled", True)
    person = household["wouter"]
    assert await acquire_as(Principal(person.id, person.email)) == {"limited": False}
    with pytest.raises(asyncpg.RaiseError):
        await probe.fetchval(
            "SELECT reef_workload_acquire($1::jsonb,'work')",
            json.dumps(workload.policy()),
        )
    for table in ("workload_events", "workload_leases"):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await probe.fetch(f"SELECT * FROM {table}")
    assert await seed.fetchval("SELECT count(*) FROM workload_events") == 0


async def test_disabled_has_no_accounting_dependency(public_people, monkeypatch):
    monkeypatch.setattr(get_settings().workload, "enabled", False)

    async def broken(*args):
        pytest.fail("disabled must not call accounting")

    monkeypatch.setattr(workload, "_query", broken)
    async with workload.operation(public_people[0]):
        await workload.upload(public_people[0], 10)


async def test_live_session_lock_prevents_expiry_overlapping_running_work(
    public_people, seed, monkeypatch
):
    p, _ = public_people
    monkeypatch.setattr(get_settings().workload, "person_active", 1)
    async with workload.operation(p):
        await seed.execute(
            "UPDATE workload_leases SET expires_at=now()-interval '1 second'"
        )
        refused = await acquire_as(p, person_active=1)
        assert "retry_after" in refused
        assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 1
    assert "id" in await acquire_as(p, person_active=1)


async def test_export_has_independent_daily_and_shared_concurrency_limits(
    public_people, seed, monkeypatch
):
    p, q = public_people
    monkeypatch.setattr(get_settings().workload, "person_minute", 1)
    async with workload.operation(p):
        pass
    with pytest.raises(workload.WorkloadLimited):
        async with workload.operation(p):
            pass
    async with workload.operation(p, kind="export"):

        async def parallel():
            # A separate task with an empty context is a distinct app request.
            async with workload.operation(p, kind="export"):
                pytest.fail("overlapping export must refuse")

        import contextvars

        with pytest.raises(workload.WorkloadLimited):
            await asyncio.create_task(parallel(), context=contextvars.Context())
    async with workload.operation(p, kind="export"):
        pass
    with pytest.raises(workload.WorkloadLimited) as error:
        async with workload.operation(p, kind="export"):
            pass
    assert 1 <= error.value.retry_after <= 86400
    async with workload.operation(q, kind="export"):
        pass
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='export'")
        == 3
    )


async def test_browser_flow_with_real_routes_and_preparse_denial(
    api, world, seed, monkeypatch
):
    from conftest import MemoryStore, _login

    from reef.methods import capture
    from reef.web import routes_api

    monkeypatch.setattr(get_settings().workload, "enabled", True)
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    await seed.execute(
        "UPDATE persons SET joined_open_door=true WHERE id=$1", world[0].id
    )
    _login(api, world[0])
    for path in (
        "/api/me",
        "/api/home?since=2026-12-01T00:00:00Z",
        "/api/index",
        "/api/folders",
        "/api/connect",
        "/api/me/storage",
    ):
        response = await api.get(path)
        assert response.status_code == 200, (path, response.text)
    response = await api.post(
        "/api/spaces/personal/files",
        files={
            "file": ("synthetic.txt", b"Violet lantern: shelf seven.", "text/plain")
        },
        headers={"X-Reef-Csrf": "1"},
    )
    assert response.status_code == 200, response.text
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == len(
        b"Violet lantern: shelf seven."
    )
    assert await seed.fetchval("SELECT count(*) FROM workload_events") == 7
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    for _ in range(3):
        assert (
            await api.get("/api/home?since=2026-12-01T00:00:00Z")
        ).status_code == 200
        assert (await api.get("/api/connect")).status_code == 200
    # Exhaustion must occur before body consumption; no spoofed forwarded IP helps.
    monkeypatch.setattr(get_settings().workload, "person_minute", 1)
    consumed = False

    async def body():
        nonlocal consumed
        consumed = True
        yield b"not parsed"

    answer = await api.post(
        "/api/spaces/personal/files",
        content=body(),
        headers={"X-Reef-Csrf": "1", "X-Forwarded-For": "1.2.3.4"},
    )
    assert answer.status_code == 429
    assert int(answer.headers["Retry-After"]) > 0
    assert not consumed
    # Both export endpoints share their independent allowance.
    assert (
        await api.post(
            "/api/export", json={"format": "json"}, headers={"X-Reef-Csrf": "1"}
        )
    ).status_code == 200

    async def dump(*args):
        return b"isolated archive"

    monkeypatch.setattr(routes_api, "build_full_dump", dump)
    assert (
        await api.post("/api/export/dump", headers={"X-Reef-Csrf": "1"})
    ).status_code == 200

    async def forbidden(*args):
        pytest.fail("denied export must not build an archive")

    monkeypatch.setattr(routes_api, "build_full_dump", forbidden)
    assert (
        await api.post("/api/export/dump", headers={"X-Reef-Csrf": "1"})
    ).status_code == 429
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='export'")
        == 2
    )


@pytest.mark.parametrize("stateless", [False, True])
async def test_real_mcp_http_sequence_has_no_nested_double_charge(
    public_people, household, seed, monkeypatch, stateless
):
    import socket

    import uvicorn
    from fastmcp import Client
    from test_large_file_upload import EmbeddedServer
    from test_routes_test_account import _StubAuth

    from reef.access import arm
    from reef.db import transaction_scope
    from reef.engrams import save_engram
    from reef.server import mcp

    p, _ = public_people
    await seed.execute(
        "UPDATE persons SET subject='budget-owner' WHERE id=$1", p.person_id
    )
    from conftest import MemoryStore

    from reef.methods import capture

    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    monkeypatch.setattr(mcp, "auth", _StubAuth("budget-owner"))
    monkeypatch.setenv("PORT", "8000")
    async with transaction_scope():
        await arm(p)
        await save_engram(
            p,
            "personal",
            "lantern.md",
            "Return the violet lantern to shelf 7 by Friday 16:30.",
            message="synthetic",
        )
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = EmbeddedServer(
        uvicorn.Config(mcp.http_app(stateless_http=stateless), log_level="error")
    )
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    await task
                await asyncio.sleep(0.01)
        async with Client(f"http://127.0.0.1:{port}/mcp", auth="good-token") as client:
            assert await client.list_tools()
            before = await seed.fetchval("SELECT count(*) FROM workload_events")
            result = await client.call_tool(
                "recall", {"question": "violet lantern", "reason": "synthetic check"}
            )
            assert not result.is_error
            assert "lantern.md" in str(result)
            result = await client.call_tool(
                "open", {"refs": ["personal/lantern.md"], "reason": "synthetic check"}
            )
            assert not result.is_error
            assert "shelf 7" in str(result)
            after = await seed.fetchval("SELECT count(*) FROM workload_events")
            assert after - before == 2
            result = await client.call_tool(
                "store_file",
                {
                    "space": "personal",
                    "filename": "mcp.txt",
                    "mime": "text/plain",
                    "description": "synthetic",
                    "data_base64": "YWJj",
                    "reason": "synthetic check",
                },
            )
            assert not result.is_error
            assert (
                await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events")
                == 3
            )
            assert (
                await seed.fetchval("SELECT count(*) FROM workload_events") == after + 1
            )
            monkeypatch.setattr(get_settings().workload, "person_bytes", 3)

            def forbidden(*args, **kwargs):
                pytest.fail("quota refusal must precede base64 decode")

            from types import SimpleNamespace

            monkeypatch.setattr(capture, "base64", SimpleNamespace(b64decode=forbidden))
            result = await client.call_tool(
                "store_file",
                {
                    "space": "personal",
                    "filename": "denied.txt",
                    "mime": "text/plain",
                    "description": "synthetic",
                    "data_base64": "YWJj",
                    "reason": "synthetic check",
                },
                raise_on_error=False,
            )
            assert result.is_error
            assert "rate_limited" in str(result)
        async with asyncio.timeout(1):
            while await seed.fetchval("SELECT count(*) FROM workload_leases"):
                await asyncio.sleep(0.01)
        assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    finally:
        server.should_exit = True
        await task
        listener.close()


@pytest.mark.parametrize(
    "query,expected",
    [
        ("space=personal&kind=file&sort=newest&limit=50&offset=0", True),
        ("space=personal&kind=file&sort=newest&limit=50&offset=0&q=violet", False),
        ("space=personal&kind=file&sort=newest&limit=50&offset=0&kind=file", False),
        ("space=personal&kind=file&sort=newest&limit=500&offset=0", False),
        ("space=personal&kind=file&sort=newest&limit=50&offset=1", False),
    ],
)
def test_status_classification_has_no_query_or_method_escape(query, expected):
    from starlette.requests import Request

    from reef.web.workload import status_request

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/items",
        "query_string": query.encode(),
        "headers": [],
    }
    assert status_request(Request(scope), "_list_items") is expected
    assert not status_request(Request(scope | {"method": "POST"}), "_list_items")


async def test_status_polling_multiple_tabs_and_pool_cleanup(
    api, world, seed, monkeypatch
):
    from conftest import _login

    from reef import filetext, thumbnails

    monkeypatch.setattr(get_settings().workload, "enabled", True)
    await seed.execute(
        "UPDATE persons SET joined_open_door=true WHERE id=$1", world[0].id
    )
    _login(api, world[0])
    queued = []

    async def lacking(*args, **kwargs):
        return True

    async def backfill(*args, **kwargs):
        queued.append(True)

    monkeypatch.setattr(thumbnails, "lacking", lacking)
    monkeypatch.setattr(filetext, "request_backfill", backfill)
    # Two tabs: 15 Connect polls + 20 upload-progress polls each per minute.
    poll = "/api/items?space=personal&kind=file&sort=newest&limit=50&offset=0"
    for _ in range(2):
        for path in ["/api/connect"] * 15 + [poll] * 20:
            assert (await api.get(path)).status_code == 200
    assert not queued
    assert (await api.get("/api/items?space=personal")).status_code == 200
    assert queued == [True]  # The ordinary recovery/backfill path remains.
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='work'")
        == 1
    )
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='status'")
        == 70
    )
    # Concurrent bootstrap requests exceed the ordinary two-slot limit safely.
    answers = await asyncio.gather(*(api.get("/api/me") for _ in range(6)))
    assert all(r.status_code == 200 for r in answers)
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    monkeypatch.setattr(get_settings().workload, "total_status_minute", 76)
    denied = await api.get("/api/connect")
    assert denied.status_code == 429 and int(denied.headers["Retry-After"]) > 0
    await seed.execute(
        "UPDATE workload_events SET created_at=created_at-interval '61 seconds' WHERE kind='status'"
    )
    assert (await api.get("/api/connect")).status_code == 200
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='status'")
        == 1
    )


@pytest.mark.skipif(
    __import__("os").environ.get("REEF_WORKLOAD_BROWSER") != "1",
    reason="Opt-in built frontend and installed Chromium; run REEF_WORKLOAD_BROWSER=1 locally",
)
async def test_real_browser_workload_journey(world, seed, monkeypatch, tmp_path):
    import os
    import socket
    from pathlib import Path

    import uvicorn
    from conftest import MemoryStore
    from test_large_file_upload import EmbeddedServer

    from reef.methods import capture
    from reef.server import mcp
    from reef.web.session import seal

    monkeypatch.setattr(get_settings().workload, "enabled", True)
    monkeypatch.setattr(get_settings().dev, "insecure", True)
    monkeypatch.setattr(get_settings().web, "session_secret", "isolated-browser-secret")
    monkeypatch.setattr(
        get_settings().web, "static_dir", str(Path("frontend/dist").resolve())
    )
    monkeypatch.setattr(get_settings().reading, "enabled", True)
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    owner = world[0]
    await seed.execute("UPDATE persons SET joined_open_door=true WHERE id=$1", owner.id)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    monkeypatch.setattr(get_settings().web, "base_url", origin)
    server = EmbeddedServer(uvicorn.Config(mcp.http_app(), log_level="error"))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                await asyncio.sleep(0.01)
        cookie = seal(owner.id, owner.email, secret="isolated-browser-secret")
        process = await asyncio.create_subprocess_exec(
            "bun",
            "run",
            "e2e/workload-live.capture.ts",
            cwd="frontend",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=os.environ.copy(),
        )
        stdout, stderr = await asyncio.wait_for(
            process.communicate(
                json.dumps(
                    {
                        "origin": origin,
                        "cookie": cookie,
                        "screenshot": str(tmp_path / "workload-browser.png"),
                    }
                ).encode()
            ),
            80,
        )
        assert process.returncode == 0, stderr.decode()
        assert json.loads(stdout)["real_backend"] is True
        assert await seed.fetchval("SELECT count(*) FROM attachments") == 1
        assert await seed.fetchval(
            "SELECT sum(upload_bytes) FROM workload_events"
        ) == len(b"Violet lantern returns to shelf seven.")
    finally:
        server.should_exit = True
        await serving
        listener.close()


async def test_storage_cancellation_keeps_lease_until_thread_stops(
    public_people, seed, monkeypatch
):
    import threading

    from reef.attachments import _storage_thread

    p, _ = public_people
    monkeypatch.setattr(get_settings().workload, "person_active", 1)
    started, stop = threading.Event(), threading.Event()

    def blocking():
        started.set()
        stop.wait(10)

    async def work():
        async with workload.operation(p):
            await _storage_thread(blocking)

    task = asyncio.create_task(work())
    try:
        async with asyncio.timeout(3):
            while not started.is_set():
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.sleep(0.05)
        assert not task.done()
        await seed.execute(
            "UPDATE workload_leases SET expires_at=now()-interval '1 second'"
        )
        assert "retry_after" in await acquire_as(p, person_active=1)
        stop.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    finally:
        stop.set()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_connection_failure_is_closed_before_work(public_people, monkeypatch):
    async def broken(self):
        raise OSError("synthetic connection failure")

    monkeypatch.setattr(type(workload.DB), "get_new_connection", broken)
    with pytest.raises(workload.WorkloadUnavailable):
        async with workload.operation(public_people[0]):
            pytest.fail("work must not start when admission is unavailable")


async def test_default_off_keeps_thumbnail_recovery(api, world, monkeypatch):
    from conftest import _login

    from reef import filetext, thumbnails

    _login(api, world[0])
    monkeypatch.setattr(get_settings().workload, "enabled", False)
    calls = []

    async def lacking(*args, **kwargs):
        return True

    async def enqueue(*args, **kwargs):
        calls.append(True)

    monkeypatch.setattr(thumbnails, "lacking", lacking)
    monkeypatch.setattr(filetext, "request_backfill", enqueue)
    assert (
        await api.get(
            "/api/items?space=personal&kind=file&sort=newest&limit=50&offset=0"
        )
    ).status_code == 200
    assert calls == [True]


async def test_bytes_boundary_failure_and_replacement(api, world, seed, monkeypatch):
    from conftest import MemoryStore, _login

    from reef.attachments import add_attachment
    from reef.methods import capture
    from reef.web import routes_jumpstart

    monkeypatch.setattr(get_settings().workload, "enabled", True)
    monkeypatch.setattr(get_settings().jumpstart, "enabled", True)
    monkeypatch.setattr(routes_jumpstart, "S3ObjectStore", MemoryStore)
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    owner = world[0]
    p = Principal(owner.id, owner.email)
    await seed.execute("UPDATE persons SET joined_open_door=true WHERE id=$1", owner.id)
    _login(api, owner)
    csrf = {"X-Reef-Csrf": "1"}
    response = await api.post(
        "/api/jumpstart",
        json={"files": [{"name": "synthetic.txt", "mime": "text/plain", "size": 3}]},
        headers=csrf,
    )
    assert response.status_code == 200
    batch = response.json()["id"]
    for _ in range(2):
        response = await api.put(
            f"/api/jumpstart/{batch}/0", content=b"abc", headers=csrf
        )
        assert response.status_code == 200, response.text
        await seed.execute(
            "UPDATE attachments SET status='failed' WHERE jumpstart_batch=$1",
            __import__("uuid").UUID(batch),
        )
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 6

    class Broken(MemoryStore):
        async def put(self, key, data, mime):
            await super().put(key, data, mime)
            raise OSError("ambiguous synthetic accepted write")

    with pytest.raises(OSError):
        await add_attachment(
            p,
            "personal",
            b"1234",
            "text/plain",
            filename="failed.txt",
            description="synthetic",
            store=Broken(),
        )
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 10
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    monkeypatch.setattr(get_settings().workload, "total_bytes", 10)
    async with workload.operation(p):
        with pytest.raises(workload.WorkloadLimited):
            await workload.upload(p, 1)
    await seed.execute(
        "UPDATE workload_events SET upload_at=now()-interval '14 days 1 second',created_at=now()-interval '14 days 1 second'"
    )
    async with workload.operation(p):
        await workload.upload(p, 10)
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 10


async def test_combined_limits_do_not_starve_small_content_pool(public_people, seed):
    from reef.access import arm
    from reef.db import DB, transaction_scope
    from reef.models import Person

    pool = await asyncpg.create_pool(probe_dsn(), min_size=1, max_size=2)
    old = DB.pool
    DB.pool = pool
    try:
        people = []
        for n in range(4):
            row = await seed.fetchrow(
                "INSERT INTO persons(email,display_name,joined_open_door) VALUES($1,'Synthetic',true) RETURNING id",
                f"budget-{n}@example.invalid",
            )
            people.append(Principal(row["id"], f"budget-{n}@example.invalid"))
        ready = asyncio.Queue()
        release = asyncio.Event()

        async def operation(p, kind):
            async with workload.operation(p, kind=kind):
                ready.put_nowait(True)
                await release.wait()
                async with transaction_scope():
                    await arm(p)
                    await Person.select(Person.id)

        calls = (
            [(p, "status") for p in people for _ in range(8)]
            + [(p, "work") for p in people for _ in range(2)]
            + [(p, "export") for p in people[:2]]
        )
        tasks = [asyncio.create_task(operation(p, k)) for p, k in calls]
        try:
            async with asyncio.timeout(10):
                for _ in calls:
                    await ready.get()
            assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 42
            release.set()
            async with asyncio.timeout(10):
                await asyncio.gather(*tasks)
            assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
        finally:
            release.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        DB.pool = old
        await pool.close()


async def test_exhausted_account_keeps_deletion_and_anonymous_totals(
    api, world, seed, monkeypatch
):
    from conftest import _login

    owner = world[0]
    p = Principal(owner.id, owner.email)
    monkeypatch.setattr(get_settings().workload, "enabled", True)
    monkeypatch.setattr(get_settings().workload, "person_minute", 1)
    await seed.execute("UPDATE persons SET joined_open_door=true WHERE id=$1", owner.id)
    async with workload.operation(p):
        await workload.upload(p, 7)
    _login(api, owner)
    response = await api.post(
        "/api/account/delete",
        headers={"X-Reef-Csrf": "1"},
        json={"acknowledge_shared": True, "confirmation": "DELETE"},
    )
    assert response.status_code == 200
    assert await seed.fetchval("SELECT sum(upload_bytes) FROM workload_events") == 7
    assert await seed.fetchval("SELECT count(person_id) FROM workload_events") == 0
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0


async def test_idle_mcp_get_never_opens_accounting_lease(monkeypatch):
    from reef.web.workload import MCPWorkload

    monkeypatch.setattr(get_settings().workload, "enabled", True)

    def forbidden(*args, **kwargs):
        pytest.fail("idle SSE must not reserve work")

    monkeypatch.setattr(workload, "operation", forbidden)
    seen = []

    async def idle(scope, receive, send):
        seen.append(scope["method"])

    await MCPWorkload(idle)(
        {"type": "http", "method": "GET", "path": "/mcp"}, None, None
    )
    assert seen == ["GET"]


@pytest.mark.parametrize("kind", ["work", "status", "export"])
async def test_two_independent_http_apps_share_concurrency(
    kind, world, seed, monkeypatch
):
    import httpx
    from conftest import _login
    from fastmcp import FastMCP

    from reef.web.routes_api import api as endpoint

    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    monkeypatch.setattr(get_settings().workload, "enabled", True)
    key = {
        "work": "total_active",
        "status": "total_status_active",
        "export": "total_export_active",
    }[kind]
    monkeypatch.setattr(get_settings().workload, key, 1)
    for person in world[:2]:
        await seed.execute(
            "UPDATE persons SET joined_open_door=true WHERE id=$1", person.id
        )
    entered = asyncio.Event()
    release = asyncio.Event()

    async def handler(request, principal):
        entered.set()
        await release.wait()
        return {"ok": True}

    handler.__name__ = {"work": "_ordinary", "status": "_me", "export": "_export"}[kind]
    apps = []
    for name in ("instance-a", "instance-b"):
        m = FastMCP(name)
        m.custom_route("/api/check", methods=["GET", "POST"])(endpoint(handler))
        apps.append(m.http_app())
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=apps[0]), base_url="https://reef.example"
        ) as a,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=apps[1]), base_url="https://reef.example"
        ) as b,
    ):
        _login(a, world[0])
        _login(b, world[1])
        method = "POST" if kind == "export" else "GET"
        first = asyncio.create_task(
            a.request(method, "/api/check", headers={"X-Reef-Csrf": "1"})
        )
        try:
            async with asyncio.timeout(5):
                await entered.wait()
            response = await b.request(
                method, "/api/check", headers={"X-Reef-Csrf": "1"}
            )
            assert response.status_code == 429
            assert int(response.headers["Retry-After"]) > 0
            assert await seed.fetchval("SELECT count(*) FROM workload_events") == 1
        finally:
            release.set()
            assert (await first).status_code == 200
        assert (
            await b.request(method, "/api/check", headers={"X-Reef-Csrf": "1"})
        ).status_code == 200
        assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0


async def test_midnight_preserves_rolling_minute_while_daily_resets(
    public_people, seed, monkeypatch
):
    from reef import workload_schema as schema

    p, _ = public_people
    original = schema.ACQUIRE

    async def clock(stamp):
        monkeypatch.setattr(
            schema, "ACQUIRE", original.replace(schema.CLOCK, f"'{stamp}'::timestamp")
        )
        for statement in schema.workload_statements():
            await seed.execute(statement)

    try:
        await clock("2026-12-31 00:00:10")
        for kind in ("work", "status"):
            await seed.execute(
                "INSERT INTO workload_events(id,person_id,kind,created_at) VALUES(gen_random_uuid(),$1,$2,'2026-12-30 23:59:50')",
                p.person_id,
                kind,
            )
        for key in (
            "person_minute",
            "total_minute",
            "person_day",
            "total_day",
            "person_status_minute",
            "total_status_minute",
        ):
            monkeypatch.setattr(get_settings().workload, key, 1)
        for kind in ("work", "status"):
            with pytest.raises(workload.WorkloadLimited) as error:
                async with workload.operation(p, kind=kind):
                    pytest.fail("previous-minute work must still count")
            assert error.value.retry_after == 40
        assert await seed.fetchval("SELECT count(*) FROM workload_events") == 2
        for key in (
            "person_minute",
            "total_minute",
            "person_status_minute",
            "total_status_minute",
        ):
            monkeypatch.setattr(get_settings().workload, key, 2)
        async with workload.operation(p):
            pass  # Daily allowance resets, minute does not.
        async with workload.operation(p, kind="status"):
            pass  # No daily status quota.
        for key in ("person_minute", "total_minute"):
            monkeypatch.setattr(get_settings().workload, key, 100)
        with pytest.raises(workload.WorkloadLimited) as error:
            async with workload.operation(p):
                pytest.fail("new-day daily work is already used")
        assert error.value.retry_after == 86390
        await clock("2026-12-31 00:00:51")
        for key in ("person_day", "total_day"):
            monkeypatch.setattr(get_settings().workload, key, 2)
        async with workload.operation(p):
            pass
        assert (
            await seed.fetchval(
                "SELECT count(*) FROM workload_events WHERE created_at<'2026-12-31'"
            )
            == 0
        )
    finally:
        monkeypatch.setattr(schema, "ACQUIRE", original)
        for statement in schema.workload_statements():
            await seed.execute(statement)


@pytest.mark.parametrize("stateless", [False, True])
@pytest.mark.parametrize("exit_kind", ["disconnect", "timeout"])
@pytest.mark.parametrize("blocking", [False, True])
async def test_real_mcp_lifecycle_keeps_db_lease_until_tool_stops(
    public_people, seed, monkeypatch, stateless, exit_kind, blocking
):
    import socket
    import threading

    import httpx
    import uvicorn
    from test_large_file_upload import EmbeddedServer
    from test_routes_test_account import _StubAuth

    from reef.server import ReefMCP

    p, _ = public_people
    await seed.execute(
        "UPDATE persons SET subject='lifecycle-owner' WHERE id=$1", p.person_id
    )
    monkeypatch.setattr(
        get_settings().workload, "seconds", 1 if exit_kind == "timeout" else 10
    )
    monkeypatch.setattr(get_settings().workload, "person_active", 1)
    entered = asyncio.Event()
    stopped = asyncio.Event()
    unblock = threading.Event()
    observed = []
    finished = []
    query = workload._query

    async def checked(principal, sql, *args, **kwargs):
        if "reef_workload_finish" in sql and observed and args[0] == observed[0].id:
            assert stopped.is_set(), "DB lease released before the real tool stopped"
            finished.append(True)
        return await query(principal, sql, *args, **kwargs)

    monkeypatch.setattr(workload, "_query", checked)
    server_mcp = ReefMCP("lifecycle", auth=_StubAuth("lifecycle-owner"))

    @server_mcp.tool
    async def blocked_operation() -> str:
        async with workload.operation(p) as op:
            observed.append(op)
            entered.set()
            try:
                if blocking:
                    await workload.run_thread(unblock.wait, 10)
                else:
                    await asyncio.Event().wait()
            finally:
                stopped.set()
            return "synthetic"

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
    server = EmbeddedServer(
        uvicorn.Config(
            server_mcp.http_app(stateless_http=stateless), log_level="critical"
        )
    )
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(5):
            while not server.started:
                await asyncio.sleep(0.01)
        headers = {
            "Accept": "application/json, text/event-stream",
            "Authorization": "Bearer good-token",
            "MCP-Protocol-Version": "2025-03-26",
        }
        async with httpx.AsyncClient() as client:
            initial = await client.post(
                url,
                headers=headers,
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
            )
            assert initial.status_code == 200
            if not stateless:
                headers["Mcp-Session-Id"] = initial.headers["mcp-session-id"]
            assert (
                await client.post(
                    url,
                    headers=headers,
                    json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                )
            ).status_code == 202
            async with client.stream(
                "POST",
                url,
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "blocked_operation", "arguments": {}},
                },
            ) as response:
                assert response.status_code == 200
                async with asyncio.timeout(3):
                    await entered.wait()
                assert (
                    await seed.fetchval(
                        "SELECT count(*) FROM workload_leases WHERE id=$1",
                        observed[0].id,
                    )
                    == 1
                )
                if exit_kind == "timeout":
                    await asyncio.sleep(1.2)
            if blocking:
                await asyncio.sleep(0.1)
                assert not stopped.is_set()
                assert not finished
                await seed.execute(
                    "UPDATE workload_leases SET expires_at=now()-interval '1 second'"
                )
                assert "retry_after" in await acquire_as(p, person_active=1)
                unblock.set()
            async with asyncio.timeout(5):
                await stopped.wait()
                while await seed.fetchval(
                    "SELECT count(*) FROM workload_leases WHERE id=$1", observed[0].id
                ):
                    await asyncio.sleep(0.01)
            assert finished
    finally:
        unblock.set()
        server.should_exit = True
        await asyncio.wait_for(serving, 10)
        listener.close()


async def test_http_reservation_includes_content_commit(api, world, seed, monkeypatch):
    from contextlib import asynccontextmanager

    from conftest import _login

    from reef.web import routes_api

    owner = world[0]
    monkeypatch.setattr(get_settings().workload, "enabled", True)
    monkeypatch.setattr(get_settings().workload, "person_status_active", 1)
    await seed.execute("UPDATE persons SET joined_open_door=true WHERE id=$1", owner.id)
    _login(api, owner)
    original = routes_api.transaction_scope
    committing = asyncio.Event()
    release = asyncio.Event()

    @asynccontextmanager
    async def held_commit():
        async with original() as transaction:
            yield transaction
            op = workload.current()
            assert op is not None and not op.finished
            assert (
                await seed.fetchval(
                    "SELECT count(*) FROM workload_leases WHERE id=$1", op.id
                )
                == 1
            )
            committing.set()
            await release.wait()

    monkeypatch.setattr(routes_api, "transaction_scope", held_commit)
    first = asyncio.create_task(api.get("/api/me"))
    try:
        async with asyncio.timeout(3):
            await committing.wait()
        # Browser identity bookkeeping also serializes on the person. Check
        # the already-authenticated shared gate independently while commit is held.
        with pytest.raises(workload.WorkloadLimited):
            async with workload.operation(
                Principal(owner.id, owner.email), kind="status"
            ):
                pytest.fail("a commit still owns its active slot")
    finally:
        release.set()
        assert (await first).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
