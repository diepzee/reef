"""Public and signed-in sharing routes through production-equivalent rights."""

# ruff: noqa: F811

import hashlib
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from conftest import _login
from former_names import without_former_names
from starlette.requests import Request
from test_artifact_shares import app_role, make, shared_world  # noqa: F401

from reef.config import get_settings
from reef.web import public_shares

CSRF = {"X-Reef-Csrf": "1"}


@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    """Give each test an independent public budget without changing its size."""
    monkeypatch.setattr(
        public_shares,
        "read_limit",
        public_shares.Limit(public_shares.PUBLIC_READS_PER_MINUTE),
    )
    monkeypatch.setattr(
        public_shares,
        "report_limit",
        public_shares.Limit(public_shares.PUBLIC_REPORTS_PER_MINUTE),
    )


async def test_public_link_ignores_cookies_and_returns_only_contract(
    api, shared_world, monkeypatch
):
    """A visitor gets one version and no session or context."""
    alice, _, _, _, ids = shared_world
    share = await make(alice, ids["artifact"], version=1)
    monkeypatch.setattr(get_settings().web, "view_origin", "https://view.example")
    with patch.object(
        Request, "cookies", property(lambda _: pytest.fail("cookies read"))
    ):
        async with app_role():
            response = await api.post(
                "/api/shared/link", json={"token": share["token"]}
            )
    assert response.status_code == 200
    assert set(response.json()) == {
        "title",
        "description",
        "kind",
        "source",
        "version",
        "created_at",
        "view_origin",
        "keeps_data",
        "data",
    }
    assert response.json()["version"] == 1
    assert response.json()["view_origin"] == "https://view.example"
    assert "set-cookie" not in response.headers
    assert response.headers["cache-control"] == "no-store"


async def test_public_denials_and_bad_bodies_are_identical(
    api, shared_world, caplog, captured
):
    """Wrong tokens, malformed JSON and oversized bodies reveal nothing."""
    alice, _, _, _, ids = shared_world
    made = await make(alice, ids["artifact"])
    responses = []
    async with app_role():
        for body in (b'{"token":', b"[]", b"{}", b'{"token":"absent"}', b"x" * 4096):
            responses.append(await api.post("/api/shared/link", content=body))
        from conftest import caller_for

        from reef.shares import stop_share

        await stop_share(caller_for(alice).principal, made["id"])
        responses.append(
            await api.post("/api/shared/link", json={"token": made["token"]})
        )
    assert {(r.status_code, r.content) for r in responses} == {
        (404, b'{"error":"not_found"}')
    }
    recorded = caplog.text + str([s.attributes for s in captured.spans])
    assert made["token"] not in recorded
    assert hashlib.sha256(made["token"].encode()).hexdigest() not in recorded


@pytest.mark.parametrize("level", ["view", "comment", "edit"])
async def test_named_contract_and_edit_level(api, shared_world, level):
    """Named reads remain narrow and only an edit grant appends a version."""
    alice, bob, guest, _, ids = shared_world
    made = await make(alice, ids["artifact"], email=guest.email, level=level)
    path = f"/api/shared/{made['id']}"
    _login(api, guest)
    async with app_role():
        listed = await api.get("/api/shared")
        assert listed.status_code == 200
        [row] = listed.json()["shared"]
        assert set(row) == {
            "share_id",
            "title",
            "description",
            "kind",
            "version",
            "created_at",
            "level",
            "keeps_data",
        }
        read = await api.get(path)
        assert set(read.json()) == set(row) | {"source", "data"}
        data = {
            "expected_version": 2,
            "title": "New",
            "description": "New",
            "source": "<p>New</p>",
        }
        assert (await api.put(path, json=data)).status_code == 403
        edited = await api.put(path, json=data, headers=CSRF)
        assert edited.status_code == (200 if level == "edit" else 404)
        if level == "edit":
            assert edited.json()["version"] == 3
            assert (await api.put(path, json=data, headers=CSRF)).status_code == 409
    _login(api, bob)
    async with app_role():
        assert (await api.get(path)).content == (
            await api.get(f"/api/shared/{uuid4()}")
        ).content


async def test_member_management_contract_and_fragment_url(
    api, shared_world, monkeypatch
):
    """Creation returns a link once; lists expose no credentials."""
    alice, _, _, _, ids = shared_world
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    _login(api, alice)
    path = f"/api/artifacts/team/{ids['artifact']}/shares"
    async with app_role():
        data = {"email": None, "level": "view", "version": 1, "expires_at": None}
        assert (await api.post(path, json=data)).status_code == 403
        made = await api.post(path, json=data, headers=CSRF)
        assert made.status_code == 200
        row = made.json()
        assert row["url"].startswith("https://reef.example/a#")
        listed = (await api.get(path)).json()
        assert set(listed) == {"shares", "blocked", "may_share", "may_write"}
        assert listed["may_share"] and not listed["blocked"]
        assert set(listed["shares"][0]) == {
            "id",
            "email",
            "level",
            "version",
            "expires_at",
            "created_at",
            "created_by_name",
            "shows_data",
            "stopped_at",
        }
        assert (
            await api.delete(f"/api/shares/{row['id']}", headers=CSRF)
        ).status_code == 204


async def test_public_page_headers_and_no_traversal(api, monkeypatch, tmp_path):
    """The stand-in public build has strict headers and stays inside assets."""
    root = tmp_path / "dist-share"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<main>Shared</main>")
    (root / "assets" / "app.js").write_text("export {}")
    (tmp_path / "secret").write_text("private")
    (root / "assets" / "escape.js").symlink_to(tmp_path / "secret")
    monkeypatch.setattr(get_settings().web, "static_dir", str(tmp_path / "dist"))
    monkeypatch.setattr(get_settings().web, "view_origin", "https://view.example")
    response = await api.get("/a")
    assert response.status_code == 200 and response.text == "<main>Shared</main>"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-robots-tag"] == "noindex"
    assert response.headers["x-content-type-options"] == "nosniff"
    policy = response.headers["content-security-policy"]
    for rule in (
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "frame-src https://view.example",
        "frame-ancestors 'none'",
    ):
        assert rule in policy
    assert "unsafe-inline" not in policy
    assert (await api.get("/a/assets/app.js")).status_code == 200
    assert (await api.get("/a/assets/escape.js")).status_code == 404
    (root / "index.html").unlink()
    assert (await api.get("/a")).status_code == 404


async def test_reports_are_fixed_private_events(
    api, shared_world, captured, monkeypatch
):
    """Known shares report only the artifact id, share kind and fixed reason."""
    alice, _, guest, _, ids = shared_world
    monkeypatch.setattr("reef.telemetry._configured", True)
    made = await make(alice, ids["artifact"])
    named = await make(alice, ids["artifact"], email=guest.email)
    async with app_role():
        for token in (made["token"], "unknown"):
            response = await api.post(
                "/api/shared/link/report", json={"token": token, "reason": "private"}
            )
            assert response.status_code == 204 and not response.content
    _login(api, guest)
    async with app_role():
        assert (
            await api.post(
                f"/api/shared/{named['id']}/report",
                json={"reason": "harmful"},
                headers=CSRF,
            )
        ).status_code == 204
    events = [
        s
        for s in captured.spans
        if s.attributes.get("logfire.msg_template") == "reef.artifact.reported"
    ]
    assert len(events) == 2
    for event in events:
        assert event.attributes["artifact_id"] == str(ids["artifact"])
        assert event.attributes["share_kind"] in {"link", "named"}
        assert event.attributes["report_reason"] in {"private", "harmful"}
        assert made["token"] not in str(event.attributes)


async def test_public_limits_are_bounded_and_do_not_gate_signed_in_routes(
    api, shared_world, monkeypatch
):
    """Limits run before the database and ignore every untrusted address header."""
    alice, _, guest, _, ids = shared_world
    named = await make(alice, ids["artifact"], email=guest.email)
    public_shares.read_limit.used = public_shares.PUBLIC_READS_PER_MINUTE
    public_shares.report_limit.used = public_shares.PUBLIC_REPORTS_PER_MINUTE

    async def no_database(*args, **kwargs):
        """Fail if an exhausted endpoint calls storage."""
        pytest.fail("exhausted public request reached storage")

    monkeypatch.setattr(public_shares, "read_by_token", no_database)
    monkeypatch.setattr(public_shares, "report_share", no_database)
    for path in (public_shares.READ_PATH, public_shares.REPORT_PATH):
        for token in ("a" * 43, "absent"):
            response = await api.post(
                path,
                json={"token": token, "reason": "other"},
                headers={
                    "x-forwarded-for": str(uuid4()),
                    "cf-connecting-ip": str(uuid4()),
                    "x-real-ip": str(uuid4()),
                },
            )
            assert response.status_code == 429
            assert 1 <= int(response.headers["retry-after"]) <= 60
    assert set(vars(public_shares.read_limit)) == {"maximum", "start", "used"}
    _login(api, guest)
    async with app_role():
        assert (await api.get("/api/me")).status_code == 200
        assert (await api.get(f"/api/shared/{named['id']}")).status_code == 200
        assert (await api.get("/api/shared")).status_code == 200
    import httpx

    from reef.server import mcp

    app = mcp.http_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://reef.example"
        ) as client,
    ):
        response = await client.post(
            "/mcp",
            headers={"accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
        )
        assert response.status_code == 200


async def test_public_exception_and_json_text_never_reach_tracing(
    api, monkeypatch, captured, caplog
):
    """Even a library error quoting the complete body is contained before tracing."""
    import httpx
    from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
    from starlette.middleware import Middleware

    from reef.server import mcp

    token = "Z" * 43
    digest = hashlib.sha256(token.encode()).hexdigest()

    async def failure(*args, **kwargs):
        """Simulate a content-bearing unexpected library error."""
        raise RuntimeError(token + digest)

    monkeypatch.setattr(public_shares, "read_by_token", failure)
    monkeypatch.setattr(public_shares, "report_share", failure)
    app = mcp.http_app(middleware=[Middleware(OpenTelemetryMiddleware)])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://reef.example"
    ) as client:
        for body in (f'{{"token":"{token}"', f'{{"token":"{token}","reason":"other"}}'):
            assert (
                await client.post(public_shares.READ_PATH, content=body)
            ).status_code == (404 if body.endswith('"') else 503)
            assert (
                await client.post(public_shares.REPORT_PATH, content=body)
            ).status_code == 204
    records = caplog.text + str(
        [(s.name, s.attributes, s.events) for s in captured.spans]
    )
    assert token not in records and digest not in records


async def test_unexpected_failures_name_only_the_route_and_error_class(
    api, shared_world, monkeypatch
):
    """A database failure answers safely, but the operator can see that it happened."""
    from reef.web import routes_shares

    token = "Z" * 43
    failed = []

    async def failure(*args, **kwargs):
        """Fail as a database would, quoting the credential."""
        raise RuntimeError(token)

    def record(name, error):
        """Keep what the alert helper receives."""
        failed.append((name, type(error).__name__))

    for module in (public_shares, routes_shares):
        monkeypatch.setattr(module, "report_share", failure)
        monkeypatch.setattr(module, "tool_failed", record)
    monkeypatch.setattr(public_shares, "read_by_token", failure)
    monkeypatch.setattr(routes_shares, "shared_with", failure)
    _login(api, shared_world[0])
    body = {"token": token, "reason": "other"}
    assert (await api.post("/api/shared/link", json=body)).status_code == 503
    assert (await api.post("/api/shared/link/report", json=body)).status_code == 204
    assert (await api.get("/api/shared")).status_code == 500
    named = await api.post(f"/api/shared/{uuid4()}/report", json=body, headers=CSRF)
    assert named.status_code == 204
    assert failed == [
        ("/api/shared/link", "RuntimeError"),
        ("/api/shared/link/report", "RuntimeError"),
        ("shares.listed", "RuntimeError"),
        ("shares.report", "RuntimeError"),
    ]
    failed.clear()
    # A visitor's malformed body is not a fault of ours.
    assert (await api.post("/api/shared/link", content="{")).status_code == 404
    assert failed == []


def test_browser_tests_use_the_real_page_policy(monkeypatch):
    """The page is tested under exactly the headers the server really sends."""
    monkeypatch.setattr(get_settings().web, "view_origin", "https://view.reef.test")
    text = Path("frontend/e2e/share-headers.json").read_text()
    text = text.replace("{view_origin}", "https://view.reef.test")
    assert json.loads(text) == public_shares.headers()


@pytest.mark.parametrize(
    "cause", ["stop", "expire", "block", "artifact", "space", "leave"]
)
async def test_web_shares_close_on_the_next_request(api, shared_world, seed, cause):
    """Both website read paths recheck the grant on every request."""
    _, bob, guest, team, ids = shared_world
    link = await make(bob, ids["artifact"])
    named = await make(bob, ids["artifact"], email=guest.email, version=1)
    if cause == "stop":
        await seed.execute("UPDATE artifact_shares SET stopped_at=now()")
    elif cause == "expire":
        await seed.execute(
            "UPDATE artifact_shares SET expires_at=now()-interval '1 second'"
        )
    elif cause == "block":
        await seed.execute(
            "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", ids["artifact"]
        )
    elif cause == "artifact":
        await seed.execute("DELETE FROM artifacts WHERE id=$1", ids["artifact"])
    elif cause == "space":
        await seed.execute("DELETE FROM spaces WHERE id=$1", team.id)
    else:
        await seed.execute(
            "DELETE FROM memberships WHERE person_id=$1 AND space_id=$2",
            bob.id,
            team.id,
        )
    _login(api, guest)
    async with app_role():
        public = await api.post(public_shares.READ_PATH, json={"token": link["token"]})
        named_response = await api.get(f"/api/shared/{named['id']}")
    assert public.status_code == named_response.status_code == 404
    assert public.content == named_response.content == b'{"error":"not_found"}'


def test_reporting_helper_is_frozen_in_a_migration():
    """The operator lookup must exist after a real deploy, not only in fixtures."""
    from reef.piccolo_migrations.reef_2026_12_24t20_00_00_000000 import STATEMENTS
    from reef.share_schema import report_statements

    assert without_former_names(STATEMENTS[1:]) == report_statements()


async def test_fixed_and_latest_after_edit_over_http_and_mcp(
    api, shared_world, monkeypatch
):
    """Fixed title and source stay fixed while current-only grants follow the edit."""
    from conftest import caller_for
    from fastmcp import Client

    from reef import server

    alice, _, guest, _, ids = shared_world
    fixed_link = await make(alice, ids["artifact"], version=1)
    latest_link = await make(alice, ids["artifact"])
    fixed = await make(alice, ids["artifact"], email=guest.email, version=1)
    edit = await make(alice, ids["artifact"], email=guest.email, level="edit")
    _login(api, guest)
    async with app_role():
        response = await api.put(
            f"/api/shared/{edit['id']}",
            headers=CSRF,
            json={
                "expected_version": 2,
                "title": "Third",
                "description": "Third",
                "source": "<p>3</p>",
            },
        )
        assert response.status_code == 200
        for share, version, title in (
            (fixed_link, 1, "Budget chart"),
            (latest_link, 3, "Third"),
        ):
            row = (
                await api.post(public_shares.READ_PATH, json={"token": share["token"]})
            ).json()
            assert (row["version"], row["title"], row["source"]) == (
                version,
                title,
                f"<p>{version}</p>",
            )
        assert (await api.get(f"/api/shared/{fixed['id']}")).json()["version"] == 1

    async def principal():
        """Use the recipient without broadening the database role."""
        return caller_for(guest).principal

    monkeypatch.setattr(server, "current_principal", principal)
    async with app_role(), Client(server.mcp) as client:
        rows = (
            await client.call_tool(
                "open", {"refs": ["share:" + fixed["id"], "share:" + edit["id"]]}
            )
        ).data
    assert [(row["version"], row["title"]) for row in rows] == [
        (1, "Budget chart"),
        (3, "Third"),
    ]


def test_public_windows_reset_without_retaining_visitor_keys(monkeypatch):
    """Each endpoint stores just one bounded counter and a window start."""
    now = [100.0]
    monkeypatch.setattr(public_shares.time, "monotonic", lambda: now[0])
    budget = public_shares.Limit(2)
    assert [budget.take(), budget.take(), budget.take()] == [0, 0, 60]
    now[0] += 60
    assert budget.take() == 0 and budget.used == 1


async def test_streamed_public_body_is_bounded_before_storage(api, monkeypatch):
    """An absent or forged Content-Length cannot bypass the streaming cap."""

    async def chunks():
        """Supply more than the public cap without a Content-Length header."""
        yield b'{"token":"'
        yield b"x" * (public_shares.PUBLIC_BODY_BYTES + 1)

    async def forbidden(*args, **kwargs):
        """Storage must not run for an oversized streamed body."""
        pytest.fail("oversized body reached storage")

    monkeypatch.setattr(public_shares, "read_by_token", forbidden)
    response = await api.post(public_shares.READ_PATH, content=chunks())
    assert response.status_code == 404


async def test_edit_recipient_cannot_manage_or_restore_the_artifact(api, shared_world):
    """An edit grant never opens the member-only routes, even with a known id."""
    alice, _, guest, _, ids = shared_world
    share = await make(alice, ids["artifact"], email=guest.email, level="edit")
    _login(api, guest)
    async with app_role():
        for space in ("team", "personal"):
            path = f"/api/artifacts/{space}/{ids['artifact']}"
            for suffix in ("", "/versions", "/shares"):
                assert (await api.get(path + suffix)).status_code == 404
            assert (await api.delete(path, headers=CSRF)).status_code == 404
            assert (
                await api.post(path + "/restore", json={"version": 1}, headers=CSRF)
            ).status_code == 404
            assert (
                await api.post(path + "/shares", json={"level": "view"}, headers=CSRF)
            ).status_code == 404
        assert (
            await api.delete(f"/api/shares/{share['id']}", headers=CSRF)
        ).status_code == 404
        assert (await api.get(f"/api/shared/{share['id']}")).json()["version"] == 2


async def test_closed_and_invalid_reports_emit_nothing(
    api, shared_world, seed, captured, monkeypatch
):
    """Closed grants and free-text reasons cannot add an operator event."""
    alice, _, guest, _, ids = shared_world
    monkeypatch.setattr("reef.telemetry._configured", True)
    link = await make(alice, ids["artifact"])
    named = await make(alice, ids["artifact"], email=guest.email)
    _login(api, guest)
    async with app_role():
        assert (
            await api.post(
                public_shares.REPORT_PATH,
                json={"token": link["token"], "reason": "free text"},
            )
        ).status_code == 204
    await seed.execute(
        "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", ids["artifact"]
    )
    async with app_role():
        assert (
            await api.post(
                public_shares.REPORT_PATH,
                json={"token": link["token"], "reason": "other"},
            )
        ).status_code == 204
        assert (
            await api.post(
                f"/api/shared/{named['id']}/report",
                json={"reason": "other"},
                headers=CSRF,
            )
        ).status_code == 204
    assert not [
        s
        for s in captured.spans
        if s.attributes.get("logfire.msg_template") == "reef.artifact.reported"
    ]
