"""Native browser handoff and device authority against real RLS/API routes."""

import asyncio
import base64
import hashlib
from datetime import timedelta
from uuid import UUID

import pytest
from conftest import _login

from reef.oauth_store import build_oauth_store
from reef.web import native_session, routes_native
from reef.web.session import seal

CSRF = {"x-reef-csrf": "1"}
ROOT = "/api/native/v1"
VERIFIER = "synthetic-verifier-" + "a" * 43
STATE = "s" * 43


@pytest.fixture(autouse=True)
def grants(monkeypatch, tmp_path):
    from reef.config import get_settings

    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    store = build_oauth_store(str(tmp_path), "synthetic-grant-key-only-for-tests")
    monkeypatch.setattr(routes_native, "grant_store", lambda: store)
    return store


def authorization(token):
    return {"authorization": "Bearer " + token}


async def start(api):
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    r = await api.post(ROOT + "/sign-in", json={"challenge": challenge, "state": STATE})
    assert r.status_code == 200, r.text
    assert VERIFIER not in r.text
    return r.json()["request"]


async def sign_in(api, person):
    token = await start(api)
    _login(api, person)
    approved = await api.post(ROOT + "/approve", json={"request": token}, headers=CSRF)
    assert approved.status_code == 200, approved.text
    assert approved.json()["callback_url"] == routes_native.CALLBACK + "?state=" + STATE
    api.cookies.clear()
    r = await api.post(ROOT + "/token", json={"request": token, "verifier": VERIFIER})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    assert "set-cookie" not in r.headers
    return r.json(), token


async def test_real_sign_in_refresh_and_browser_revocation(api, world):
    creds, _ = await sign_in(api, world[0])
    access = authorization(creds["access_token"])
    r = await api.get(ROOT + "/me", headers=access)
    assert r.status_code == 200 and r.json()["email"] == world[0].email
    assert "set-cookie" not in r.headers
    renew = await api.post(
        ROOT + "/refresh", headers=authorization(creds["refresh_token"])
    )
    assert renew.status_code == 200
    assert renew.json()["device_id"] == creds["device_id"]
    # Native access never becomes a browser session, and refresh is not access.
    assert (await api.get("/api/me", headers=access)).status_code == 401
    assert (
        await api.get(ROOT + "/me", headers=authorization(creds["refresh_token"]))
    ).status_code == 401
    _login(api, world[0])
    listed = (await api.get("/api/me/devices")).json()["devices"]
    assert any(
        d["id"] == creds["device_id"] and d["label"] == "Reef for iPhone"
        for d in listed
    )
    assert (
        await api.delete("/api/me/devices/" + creds["device_id"], headers=CSRF)
    ).status_code == 200
    for path in ("/me", "/index", "/folders?space=personal"):
        assert (await api.get(ROOT + path, headers=access)).status_code == 401
    assert (
        await api.post(ROOT + "/refresh", headers=authorization(creds["refresh_token"]))
    ).status_code == 401
    assert (
        await api.post(
            ROOT + "/spaces/personal/files", headers=access, content=b"queued data"
        )
    ).status_code == 401
    assert (await api.get("/api/me")).status_code == 200


async def test_native_rejects_browser_cookie_and_native_token_in_cookie(api, world):
    _login(api, world[0])
    assert (await api.get(ROOT + "/me")).status_code == 401
    creds, _ = await sign_in(api, world[0])
    api.cookies.set(
        "__Host-reef_session", creds["access_token"].removeprefix(native_session.PREFIX)
    )
    assert (await api.get("/api/me")).status_code == 401
    assert (await api.get(ROOT + "/me")).status_code == 401


async def test_proof_one_use_and_duplicate_consent(api, world):
    request = await start(api)
    _login(api, world[0])
    assert (
        await api.post(ROOT + "/approve", json={"request": request})
    ).status_code == 403
    assert (
        await api.post(ROOT + "/approve", json={"request": request}, headers=CSRF)
    ).status_code == 200
    bad = await api.post(
        ROOT + "/token", json={"request": request, "verifier": "b" * 64}
    )
    assert bad.status_code == 400
    responses = await asyncio.gather(
        *[
            api.post(ROOT + "/token", json={"request": request, "verifier": VERIFIER})
            for _ in range(2)
        ]
    )
    assert sorted(r.status_code for r in responses) == [200, 400]
    assert (
        await api.post(ROOT + "/approve", json={"request": request}, headers=CSRF)
    ).status_code == 200
    assert (
        await api.post(ROOT + "/token", json={"request": request, "verifier": VERIFIER})
    ).status_code == 400


async def test_logout_preserves_other_device(api, world):
    first, _ = await sign_in(api, world[0])
    second, _ = await sign_in(api, world[0])
    assert first["device_id"] != second["device_id"]
    assert (
        await api.post(ROOT + "/logout", headers=authorization(first["refresh_token"]))
    ).status_code == 200
    assert (
        await api.get(ROOT + "/me", headers=authorization(first["access_token"]))
    ).status_code == 401
    assert (
        await api.get(ROOT + "/me", headers=authorization(second["access_token"]))
    ).status_code == 200


@pytest.mark.parametrize("column,days", [("last_seen_at", 91), ("created_at", 366)])
async def test_expired_device_cannot_renew(api, world, seed, column, days):
    creds, _ = await sign_in(api, world[0])
    await seed.execute(
        f"UPDATE browser_sessions SET {column}=CURRENT_TIMESTAMP - $1::interval WHERE id=$2",
        timedelta(days=days),
        UUID(creds["device_id"]),
    )
    assert (
        await api.post(ROOT + "/refresh", headers=authorization(creds["refresh_token"]))
    ).status_code == 401


async def test_global_revocation_and_account_isolation(api, world):
    alice, _ = await sign_in(api, world[0])
    bob, _ = await sign_in(api, world[1])
    bob_headers = authorization(bob["access_token"])
    assert (
        await api.delete(
            ROOT + "/me/devices/" + alice["device_id"], headers=bob_headers
        )
    ).status_code == 200
    assert (
        await api.get(ROOT + "/me", headers=authorization(alice["access_token"]))
    ).status_code == 200
    _login(api, world[0])
    assert (await api.delete("/api/me/devices", headers=CSRF)).status_code == 200
    assert (
        await api.post(ROOT + "/refresh", headers=authorization(alice["refresh_token"]))
    ).status_code == 401
    assert (await api.get(ROOT + "/me", headers=bob_headers)).status_code == 200


async def test_expired_access_can_refresh_but_not_access(api, world):
    creds, _ = await sign_in(api, world[0])
    expired = native_session.PREFIX + seal(
        world[0].id,
        world[0].email,
        secret=native_session.secret("access"),
        now=1,
        ttl_seconds=1,
        device_id=UUID(creds["device_id"]),
    )
    assert (
        await api.get(ROOT + "/me", headers=authorization(expired))
    ).status_code == 401
    assert (
        await api.post(ROOT + "/refresh", headers=authorization(creds["refresh_token"]))
    ).status_code == 200


async def test_invalid_requests_are_bounded_and_do_not_redirect(api):
    for payload in ({}, [], {"challenge": "bad", "state": STATE}):
        assert (await api.post(ROOT + "/sign-in", json=payload)).status_code == 400
    assert (await api.post(ROOT + "/sign-in", content=b"x" * 4097)).status_code == 400
    assert (
        await api.post(
            ROOT + "/token", json={"request": "tampered", "verifier": VERIFIER}
        )
    ).status_code == 400


async def test_native_reads_and_versioned_saves_keep_space_boundaries(api, world):
    alice, _ = await sign_in(api, world[0])
    a = authorization(alice["access_token"])
    payload = {
        "body": "Synthetic personal note.",
        "message": "create",
        "expected_version": 0,
    }
    first = await api.put(
        ROOT + "/engrams/personal/private.md", json=payload, headers=a
    )
    assert first.status_code == 200, first.text
    assert (
        await api.put(
            ROOT + "/engrams/personal/private.md",
            json={"body": "replacement", "message": "edit"},
            headers=a,
        )
    ).status_code == 400
    saved = await api.put(
        ROOT + "/engrams/personal/private.md",
        json={
            **payload,
            "body": "new version",
            "expected_version": first.json()["version"],
        },
        headers=a,
    )
    assert saved.status_code == 200, saved.text
    conflict = await api.put(
        ROOT + "/engrams/personal/private.md", json=payload, headers=a
    )
    assert (
        conflict.status_code == 409 and conflict.json()["error"] == "version_conflict"
    )
    bob, _ = await sign_in(api, world[1])
    b = authorization(bob["access_token"])
    assert (
        await api.get(ROOT + "/engrams/personal/private.md", headers=b)
    ).status_code == 404
    search = await api.get(ROOT + "/items?q=Synthetic", headers=b)
    assert search.status_code == 200 and "private.md" not in search.text
    empty = await api.get(ROOT + "/folders?space=missing", headers=b)
    assert empty.status_code == 200 and empty.json()["spaces"] == []


async def test_native_upload_refuses_unsupported_idempotency(api, world):
    creds, _ = await sign_in(api, world[0])
    response = await api.post(
        ROOT + "/spaces/personal/files",
        headers={
            **authorization(creds["access_token"]),
            "idempotency-key": "synthetic",
        },
        content=b"data",
    )
    assert response.status_code == 400
    assert response.json()["error"] == "unsupported_idempotency"


async def test_browser_oidc_flow_returns_to_native_consent(
    api, world, monkeypatch, captured
):
    from urllib.parse import parse_qs, urlsplit

    from test_web_auth_routes import FakeOIDC

    from reef import signup_alerts
    from reef.config import get_settings
    from reef.server import mcp
    from reef.web.routes_auth import register_auth_routes

    monkeypatch.setattr(signup_alerts, "is_configured", lambda: True)
    settings = get_settings()
    monkeypatch.setattr(settings.auth, "workos_authkit_domain", "fake.authkit.app")
    monkeypatch.setattr(settings.auth, "workos_client_id", "client_synthetic")
    monkeypatch.setattr(settings.web, "base_url", "https://reef.example")
    register_auth_routes(
        mcp,
        client_factory=lambda: FakeOIDC(
            {
                "sub": "native-synthetic-person",
                "email": world[0].email,
                "email_verified": True,
            }
        ),
    )
    request = await start(api)
    consent = "/app/native-connect?request=" + request
    entry = await api.get(consent)
    assert entry.status_code == 302 and entry.headers["location"].startswith(
        "/api/auth/login?"
    )
    login = await api.get(entry.headers["location"])
    state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
    callback = await api.get(
        "/api/auth/callback", params={"code": "synthetic-code", "state": state}
    )
    assert callback.status_code == 303 and callback.headers["location"] == consent
    # First invited identity binding commits through the shared browser path.
    assert len([s for s in captured.spans if s.name == signup_alerts.EVENT]) == 1
    page = await api.get(callback.headers["location"])
    assert page.status_code == 200 and world[0].email in page.text
    assert page.headers["referrer-policy"] == "no-referrer"
    approved = await api.post(
        ROOT + "/approve", headers=CSRF, json={"request": request}
    )
    assert approved.status_code == 200
    api.cookies.clear()
    token = await api.post(
        ROOT + "/token", json={"request": request, "verifier": VERIFIER}
    )
    assert token.status_code == 200
    assert (
        await api.get(ROOT + "/me", headers=authorization(token.json()["access_token"]))
    ).status_code == 200
    renewed = await api.post(
        ROOT + "/refresh", headers=authorization(token.json()["refresh_token"])
    )
    assert renewed.status_code == 200
    await sign_in(api, world[0])
    # Device approvals, token exchange, renewal and later native sign-in are not signups.
    assert len([s for s in captured.spans if s.name == signup_alerts.EVENT]) == 1


async def test_grant_cannot_switch_accounts_or_restore_revoked_device(api, world):
    request = await start(api)
    _login(api, world[0])
    assert (
        await api.post(ROOT + "/approve", json={"request": request}, headers=CSRF)
    ).status_code == 200
    listed = (await api.get("/api/me/devices")).json()["devices"]
    native = next(d for d in listed if d["label"] == "Reef for iPhone")
    _login(api, world[1])
    assert (
        await api.post(ROOT + "/approve", json={"request": request}, headers=CSRF)
    ).status_code == 400
    _login(api, world[0])
    assert (
        await api.delete("/api/me/devices/" + native["id"], headers=CSRF)
    ).status_code == 200
    api.cookies.clear()
    assert (
        await api.post(ROOT + "/token", json={"request": request, "verifier": VERIFIER})
    ).status_code == 400


async def test_native_upload_records_person_and_keeps_quota_authority(
    api, world, monkeypatch, seed
):
    from conftest import MemoryStore

    from reef import filetext
    from reef.config import get_settings
    from reef.methods import capture

    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    monkeypatch.setattr(filetext, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    creds, _ = await sign_in(api, world[0])
    headers = authorization(creds["access_token"])
    file = ("synthetic.txt", b"Native upload fixture.", "text/plain")
    first = await api.post(
        ROOT + "/spaces/personal/files", headers=headers, files={"file": file}
    )
    assert first.status_code == 200, first.text
    assert MemoryStore.objects[first.json()["key"]] == file[1]
    duplicate = await api.post(
        ROOT + "/spaces/personal/files", headers=headers, files={"file": file}
    )
    # Current uploads create independent originals, not an idempotent retry.
    assert (
        duplicate.status_code == 200 and duplicate.json()["key"] != first.json()["key"]
    )
    assert (
        await seed.fetchval("SELECT COUNT(*) FROM call_log WHERE method='store_file'")
        == 0
    )
    monkeypatch.setattr(get_settings().files, "max_bytes", 4)
    refused = await api.post(
        ROOT + "/spaces/personal/files",
        headers=headers,
        files={"file": ("large.txt", b"too large", "text/plain")},
    )
    assert refused.status_code == 400 and refused.json()["error"] == "file_too_large"

    await seed.execute(
        "UPDATE account_storage SET limit_bytes=used_bytes WHERE person_id=$1",
        world[0].id,
    )
    quota = await api.post(
        ROOT + "/spaces/personal/files",
        headers=headers,
        files={"file": ("extra.txt", b"abc", "text/plain")},
    )
    assert quota.status_code == 409 and quota.json()["error"] == "storage_limit"


async def test_production_oauth_middleware_keeps_native_and_mcp_separate(
    api, world, monkeypatch, tmp_path
):
    import httpx
    from fastmcp import FastMCP

    from reef.config import get_settings
    from reef.server import _build_auth

    settings = get_settings()
    monkeypatch.setattr(
        settings.auth, "workos_authkit_domain", "https://fake.authkit.test"
    )
    monkeypatch.setattr(settings.web, "base_url", "https://reef.example")
    monkeypatch.setattr(settings.auth, "workos_mcp_client_id", "client_synthetic")
    monkeypatch.setattr(settings.auth, "workos_mcp_client_secret", "synthetic-only")
    monkeypatch.setattr(settings.auth, "jwt_signing_key", "ab" * 32)
    monkeypatch.setattr(settings.auth, "oauth_store_dir", str(tmp_path / "oauth"))
    native, _ = await sign_in(api, world[0])
    server = FastMCP("native-provider-test", auth=_build_auth())
    routes_native.register_native_routes(server)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.http_app()),
        base_url="https://reef.example",
    ) as protected:
        headers = authorization(native["access_token"])
        me = await protected.get(ROOT + "/me", headers=headers)
        assert me.status_code == 200 and me.json()["email"] == world[0].email
        assert (await protected.get("/mcp", headers=headers)).status_code == 401
        assert (
            await protected.get(
                ROOT + "/me", headers=authorization("synthetic-unverified")
            )
        ).status_code == 401


async def test_native_sign_in_refuses_missing_secure_configuration(api, monkeypatch):
    from reef.config import get_settings

    monkeypatch.setattr(get_settings().web, "base_url", "http://reef.example")
    assert (await api.post(ROOT + "/sign-in", json={})).status_code == 503
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    monkeypatch.setattr(get_settings().web, "session_secret", "")
    assert (await api.post(ROOT + "/sign-in", json={})).status_code == 503


async def test_public_native_requests_share_workload_and_keep_status_available(
    api, world, seed, monkeypatch
):
    """Native authority cannot bypass public budgets or charge status as work."""
    from reef.config import get_settings

    creds, _ = await sign_in(api, world[0])
    await seed.execute(
        "UPDATE persons SET joined_open_door=true WHERE id=$1", world[0].id
    )
    monkeypatch.setattr(get_settings().workload, "enabled", True)
    monkeypatch.setattr(get_settings().workload, "person_minute", 1)
    headers = authorization(creds["access_token"])
    assert (await api.get(ROOT + "/index", headers=headers)).status_code == 200
    refused = await api.get(ROOT + "/index", headers=headers)
    assert refused.status_code == 429
    assert refused.json()["error"] == "rate_limited"
    assert int(refused.headers["retry-after"]) > 0
    attachments_before = await seed.fetchval("SELECT count(*) FROM attachments")
    upload_refused = await api.post(
        ROOT + "/spaces/personal/files",
        headers=headers,
        files={"file": ("synthetic.txt", b"public native fixture", "text/plain")},
    )
    assert upload_refused.status_code == 429
    assert upload_refused.json()["error"] == "rate_limited"
    assert await seed.fetchval("SELECT count(*) FROM attachments") == attachments_before
    assert (await api.get(ROOT + "/me", headers=headers)).status_code == 200
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='work'")
        == 1
    )
    assert (
        await seed.fetchval("SELECT count(*) FROM workload_events WHERE kind='status'")
        == 1
    )
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == 0
    # Invalid native authority is rejected before any workload reservation.
    assert (await api.get(ROOT + "/index")).status_code == 401
    assert await seed.fetchval("SELECT count(*) FROM workload_events") == 2


@pytest.mark.parametrize(
    "bound",
    [
        "person_minute",
        "total_minute",
        "person_day",
        "total_day",
        "person_active",
        "total_active",
        "accounting_unavailable",
    ],
)
async def test_public_native_logout_recovers_without_work_allowance(
    api, world, seed, monkeypatch, bound
):
    """Exhausted ordinary work cannot prevent authenticated self-revocation."""
    from test_workload import acquire_as

    from reef import workload
    from reef.access import Principal
    from reef.config import get_settings

    first, _ = await sign_in(api, world[0])
    second, _ = await sign_in(api, world[0])
    await seed.execute(
        "UPDATE persons SET joined_open_door=true WHERE id=$1", world[0].id
    )
    settings = get_settings().workload
    monkeypatch.setattr(settings, "enabled", True)
    if bound == "accounting_unavailable":

        async def unavailable(*args, **kwargs):
            raise RuntimeError("synthetic accounting outage")

        monkeypatch.setattr(workload, "_query", unavailable)
    else:
        monkeypatch.setattr(settings, bound, 1)
        assert "id" in await acquire_as(Principal(world[0].id, world[0].email))
    refused = await api.get(
        ROOT + "/index", headers=authorization(first["access_token"])
    )
    assert refused.status_code == (503 if bound == "accounting_unavailable" else 429)
    # The exemption does not include refresh or revoking a different device.
    assert (
        await api.post(
            ROOT + "/refresh", headers=authorization(second["refresh_token"])
        )
    ).status_code == refused.status_code
    assert (
        await api.delete(
            ROOT + "/me/devices/" + second["device_id"],
            headers=authorization(first["access_token"]),
        )
    ).status_code == refused.status_code
    events_before = await seed.fetchval("SELECT count(*) FROM workload_events")
    leases_before = await seed.fetchval("SELECT count(*) FROM workload_leases")
    # The recovery exemption still requires this device's renewal authority.
    for headers in ({}, authorization(first["access_token"])):
        assert (await api.post(ROOT + "/logout", headers=headers)).status_code == 401
    logged_out = await api.post(
        ROOT + "/logout", headers=authorization(first["refresh_token"])
    )
    assert logged_out.status_code == 200
    assert await seed.fetchval(
        "SELECT revoked_at IS NOT NULL FROM browser_sessions WHERE id=$1",
        UUID(first["device_id"]),
    )
    assert not await seed.fetchval(
        "SELECT revoked_at IS NOT NULL FROM browser_sessions WHERE id=$1",
        UUID(second["device_id"]),
    )
    assert await seed.fetchval("SELECT count(*) FROM workload_events") == events_before
    assert await seed.fetchval("SELECT count(*) FROM workload_leases") == leases_before
    # Neither a retried logout nor renewal can restore a revoked device.
    for path in ("/logout", "/refresh"):
        assert (
            await api.post(ROOT + path, headers=authorization(first["refresh_token"]))
        ).status_code == 401
    monkeypatch.setattr(settings, "enabled", False)
    assert (
        await api.post(ROOT + "/refresh", headers=authorization(first["refresh_token"]))
    ).status_code == 401
    assert (
        await api.get(ROOT + "/me", headers=authorization(first["access_token"]))
    ).status_code == 401
    assert (
        await api.get(ROOT + "/me", headers=authorization(second["access_token"]))
    ).status_code == 200
