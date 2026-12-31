"""Fixed public example → explicit Personal copy, using the real registered server."""

import asyncio
import json
from urllib.parse import parse_qs, urlparse

import pytest
import test_plg_integration as integration
from conftest import _login, caller_for
from test_open_door import _open

from reef import trip_example as trip
from reef.config import get_settings
from reef.db import transaction_scope
from reef.export import build_json_export
from reef.methods import find

CSRF = {"X-Reef-Csrf": "1"}
PREVIEW = "/api/examples/trip"
COPY = PREVIEW + "/copy"
RETURN = "/app/example-trip?entry=example-trip"
door = integration.door


def confirmation():
    return {"revision": trip.REVISION, "confirm": True}


async def copies(seed):
    return await seed.fetchval(
        "SELECT count(*) FROM engrams WHERE path LIKE 'trip-example-%'"
    )


async def test_public_page_is_fixed_and_never_resolves_query_sources(api, world, seed):
    _login(api, world[0])
    await api.put(
        "/api/engrams/personal/control.md",
        headers=CSRF,
        json={"body": "PRIVATE CONTROL NEVER PUBLIC", "message": "test"},
    )
    api.cookies.clear()
    public = await api.get("/examples/trip")
    assert public.status_code == 200 and "west door" in public.text
    assert "Synthetic, deliberately public example" in public.text
    assert RETURN in public.text and public.headers["cache-control"] == "no-store"
    selected = await api.get("/examples/trip?source=personal/control.md&token=private")
    assert selected.text == public.text and "PRIVATE CONTROL" not in selected.text
    assert (await api.get("/examples/trip/private-source")).status_code == 404
    assert (await api.get("/api/engrams/personal/control.md")).status_code == 401
    assert (await api.get(PREVIEW)).status_code == 401
    assert (await api.post(COPY, json=confirmation(), headers=CSRF)).status_code == 401
    assert await copies(seed) == 0
    alias = await api.get("/site/example-trip.html")
    assert alias.status_code == 301 and alias.headers["location"] == "/examples/trip"


async def test_read_preview_and_cancel_create_no_note_or_invitation(api, world, seed):
    _login(api, world[0])
    before = await seed.fetchval("SELECT count(*) FROM memberships")
    response = await api.get(PREVIEW)
    assert response.status_code == 200
    assert response.json()["copy"] is None and response.json()["body"] == trip.BODY
    await api.get("/examples/trip")  # The cancel destination does not mutate.
    assert await copies(seed) == 0
    assert await seed.fetchval("SELECT count(*) FROM memberships") == before


async def test_removed_page_stops_new_copies(api, world, seed, monkeypatch, tmp_path):
    _login(api, world[0])
    await api.get(PREVIEW)
    monkeypatch.setattr(get_settings().web, "site_dir", str(tmp_path))
    page = await api.get("/examples/trip")
    assert page.status_code == 410 and 'name="viewport"' in page.text
    assert "west door" not in page.text
    assert (await api.get(PREVIEW)).status_code == 410
    assert (await api.post(COPY, json=confirmation(), headers=CSRF)).status_code == 410
    assert await copies(seed) == 0


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"confirm": False, "revision": "north-quay-v1"},
        {"confirm": True, "revision": "north-quay-v1", "space": "team"},
        {"confirm": True, "revision": "north-quay-v1", "source": "personal/control.md"},
        {"confirm": True, "revision": "north-quay-v1", "body": "private"},
    ],
)
async def test_copy_requires_explicit_fixed_confirmation(api, world, seed, data):
    _login(api, world[0])
    assert (await api.post(COPY, json=data, headers=CSRF)).status_code == 400
    assert await copies(seed) == 0


async def test_copy_csrf_and_stale_preview_refuse(api, world, seed):
    _login(api, world[0])
    assert (await api.post(COPY, json=confirmation())).status_code == 403
    assert (
        await api.post(
            COPY, json={"revision": "expired", "confirm": True}, headers=CSRF
        )
    ).status_code == 409
    assert await copies(seed) == 0


async def test_duplicate_confirmations_create_once_and_never_overwrite(
    api, world, seed
):
    _login(api, world[0])
    await api.get(PREVIEW)
    responses = await asyncio.gather(
        *(api.post(COPY, json=confirmation(), headers=CSRF) for _ in range(5))
    )
    assert [r.status_code for r in responses] == [200] * 5
    paths = {r.json()["copy"]["path"] for r in responses}
    assert len(paths) == 1 and await copies(seed) == 1
    path = paths.pop()
    row = await seed.fetchrow("SELECT id,version,body FROM engrams WHERE path=$1", path)
    assert row["version"] == 1 and row["body"] == trip.BODY
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM revisions WHERE engram_id=$1", row["id"]
        )
        == 1
    )
    edited = await api.put(
        "/api/engrams/personal/" + path,
        headers=CSRF,
        json={
            "body": "My own revised plan.",
            "message": "Change my copy",
            "expected_version": 1,
        },
    )
    assert edited.status_code == 200
    again = await api.post(COPY, json=confirmation(), headers=CSRF)
    assert again.json()["copy"]["body"] == "My own revised plan."
    assert (
        await seed.fetchval("SELECT version FROM engrams WHERE id=$1", row["id"]) == 2
    )
    original = await api.get("/examples/trip")
    assert "west door" in original.text and "My own revised plan" not in original.text


async def test_private_isolation_source_recall_export_and_delete(api, world, seed):
    alice, bob, _ = world
    _login(api, alice)
    response = await api.post(COPY, json=confirmation(), headers=CSRF)
    note = response.json()["copy"]
    ref = "personal/" + note["path"]
    rows = await find.open(caller_for(alice), "Inspect my synthetic copy", [ref])
    assert "west door" in rows[0]["body"]
    hits = await find.recall(
        caller_for(alice), "Find my synthetic trip", question="map room west door"
    )
    assert any(note["path"] in hit["ref"] for hit in hits)
    async with transaction_scope():
        exported = json.loads(
            await build_json_export(caller_for(alice).principal, "personal")
        )
    assert trip.BODY in [n["body"] for s in exported["spaces"] for n in s["engrams"]]
    _login(api, bob)
    assert (await api.get("/api/engrams/personal/" + note["path"])).status_code == 404
    assert (await api.get(PREVIEW)).json()["copy"] is None
    other = await api.post(COPY, json=confirmation(), headers=CSRF)
    assert other.json()["copy"]["path"] != note["path"]
    assert await copies(seed) == 2
    _login(api, alice)
    deleted = await api.delete("/api/engrams/personal/" + note["path"], headers=CSRF)
    assert deleted.status_code == 200
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM revisions WHERE path=$1", note["path"]
        )
        == 0
    )
    assert (await api.get(PREVIEW)).json()["copy"] is None
    assert await copies(seed) == 1  # Preview after deletion does not recreate.


@pytest.mark.parametrize("withdrawn", [False, True])
async def test_revoke_after_preview_refuses_and_preserves_owned_copy(
    api, world, seed, monkeypatch, withdrawn
):
    _login(api, world[0])
    await api.get(PREVIEW)
    monkeypatch.setattr(trip, "PUBLISHED" if withdrawn else "COPYABLE", False)
    response = await api.post(COPY, json=confirmation(), headers=CSRF)
    assert response.status_code == (410 if withdrawn else 403)
    assert await copies(seed) == 0
    page = await api.get("/examples/trip")
    assert page.status_code == (410 if withdrawn else 200)
    assert "Use this as a starting point" not in page.text
    monkeypatch.setattr(trip, "PUBLISHED", True)
    monkeypatch.setattr(trip, "COPYABLE", True)
    path = (await api.post(COPY, json=confirmation(), headers=CSRF)).json()["copy"][
        "path"
    ]
    monkeypatch.setattr(trip, "PUBLISHED", False)
    assert (await api.get(PREVIEW)).status_code == 410
    assert (await api.get("/api/engrams/personal/" + path)).status_code == 200


async def test_new_and_returning_account_preserve_goal_without_implicit_copy(
    door, seed, monkeypatch
):
    client, _ = door
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)
    caller, target = await integration.joined(client, seed, RETURN)
    assert target == RETURN and await copies(seed) == 0
    assert (await client.get(PREVIEW)).json()["copy"] is None
    first = await seed.fetchrow(
        "SELECT entry,saved FROM onboarding WHERE person_id=$1",
        caller.principal.person_id,
    )
    assert first["entry"] == "example-trip" and first["saved"] is None
    login = await client.get(
        "/api/auth/login", params={"return_to": RETURN, "reauth": "1"}
    )
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    callback = await client.get(
        "/api/auth/callback", params={"code": "return", "state": state}
    )
    assert callback.status_code == 303 and callback.headers["location"] == RETURN
    assert await copies(seed) == 0
    assert (
        await client.post(COPY, json=confirmation(), headers=CSRF)
    ).status_code == 200
    assert await copies(seed) == 1
    assert await seed.fetchval(
        "SELECT saved IS NOT NULL FROM onboarding WHERE person_id=$1",
        caller.principal.person_id,
    )
    assert await seed.fetchval("SELECT count(*) FROM spaces WHERE kind='shared'") == 0


async def test_trip_copy_sharing_requires_separate_review_and_confirmation(
    api, world, seed, monkeypatch
):
    from reef.methods import staged

    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    monkeypatch.setattr(staged, "_secret", lambda: "s" * 64)
    _login(api, world[0])
    members = await seed.fetchval("SELECT count(*) FROM memberships")
    response = await api.post(COPY, json=confirmation(), headers=CSRF)
    assert response.status_code == 200
    owned = response.json()["copy"]
    values = {
        "space": "personal",
        "path": owned["path"],
        "destination": "team",
        "email": "trip-recipient@example.test",
    }
    assert await seed.fetchval("SELECT count(*) FROM memberships") == members
    assert (await api.get(f"/api/engrams/team/{owned['path']}")).status_code == 404
    review = await api.post("/api/note-invitations", json=values, headers=CSRF)
    assert review.status_code == 200, review.text
    consent = review.json()
    assert consent["text"] == owned["body"]
    assert consent["original_moves"] is True
    assert await seed.fetchval("SELECT count(*) FROM memberships") == members
    assert (await api.get(f"/api/engrams/personal/{owned['path']}")).json()[
        "body"
    ] == owned["body"]
    # Cancelling here means no confirmation; the private copy is unchanged.
    assert (await api.get(f"/api/engrams/team/{owned['path']}")).status_code == 404
    confirmed = await api.post(
        "/api/note-invitations",
        json={**values, "confirm": consent["token"]},
        headers=CSRF,
    )
    assert confirmed.status_code == 200, confirmed.text
    repeated = await api.post(
        "/api/note-invitations",
        json={**values, "confirm": consent["token"]},
        headers=CSRF,
    )
    assert repeated.json() == confirmed.json()
    assert await seed.fetchval("SELECT count(*) FROM memberships") == members + 1
    assert (await api.get(f"/api/engrams/team/{owned['path']}")).json()[
        "body"
    ] == owned["body"]
    assert (await api.get("/examples/trip")).status_code == 200
    assert (await api.get(PREVIEW)).json()["body"] == trip.BODY
