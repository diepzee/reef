"""Home resolves one fresh file through the real authenticated route, not a title."""

import pytest
from conftest import _login, caller_for, store_as

CSRF = {"X-Reef-Csrf": "1"}


async def stored(person, space="personal", content=b"Synthetic source"):
    return await store_as(
        caller_for(person),
        space,
        "same-name.txt",
        content,
        "text/plain",
        "Synthetic file",
    )


async def metadata(api, key, space="personal"):
    return await api.get("/api/files/metadata", params={"space": space, "key": key})


@pytest.mark.parametrize("status", ["read", "waiting", "unreadable", "partly_read"])
async def test_exact_key_fresh_metadata_without_recording_use(api, world, seed, status):
    alice, _, _ = world
    first = await stored(alice)
    second = await stored(alice, content=b"Different synthetic source")
    _login(api, alice)
    before = await seed.fetchval("SELECT count(*) FROM engram_access")
    await seed.execute(
        "UPDATE attachments SET text_status=$1,pages=1,filename='Renamed.txt' WHERE id=$2",
        status,
        second.id,
    )
    response = await metadata(api, second.object_key)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    file = response.json()
    assert (file["key"], file["filename"], file["text_status"]) == (
        second.object_key,
        "Renamed.txt",
        status,
    )
    assert file["space"] == "personal" and file["pages"] == 1
    assert "text" not in file and "body" not in file
    assert (await metadata(api, first.object_key)).json()["filename"] == "same-name.txt"
    assert await seed.fetchval("SELECT count(*) FROM engram_access") == before


async def test_metadata_requires_session_and_exact_current_access(api, world, seed):
    alice, bob, _ = world
    private = await stored(alice)
    shared = await stored(alice, "team")
    assert (await metadata(api, private.object_key)).status_code == 401
    _login(api, bob)
    denied = await metadata(api, private.object_key)
    wrong_space = await metadata(api, shared.object_key)
    missing = await metadata(api, "attachments/missing")
    unknown_space = await metadata(api, shared.object_key, "unknown")
    assert all(
        r.status_code == 404 for r in [denied, wrong_space, missing, unknown_space]
    )
    assert all(
        r.json() == {"error": "not_found"}
        for r in [denied, wrong_space, missing, unknown_space]
    )
    assert all(
        r.headers["cache-control"] == "no-store"
        for r in [denied, wrong_space, missing, unknown_space]
    )
    assert (await metadata(api, shared.object_key, "team")).status_code == 200
    _login(api, alice)
    assert (
        await api.delete("/api/spaces/team/members/bob@x.com", headers=CSRF)
    ).status_code == 200
    _login(api, bob)
    response = await metadata(api, shared.object_key, "team")
    assert response.status_code == 404 and response.json() == missing.json()
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("state", ["pending", "failed", "deleted"])
async def test_stale_shortcut_does_not_describe_unavailable_file(
    api, world, seed, state
):
    alice, _, _ = world
    file = await stored(alice)
    _login(api, alice)
    assert (await metadata(api, file.object_key)).status_code == 200
    if state == "deleted":
        await seed.execute("DELETE FROM attachments WHERE id=$1", file.id)
    else:
        await seed.execute(
            "UPDATE attachments SET status=$1 WHERE id=$2", state, file.id
        )
    response = await metadata(api, file.object_key)
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}


async def test_file_disappearing_during_metadata_lookup_is_refused(
    api, world, monkeypatch
):
    from reef import library

    alice, _, _ = world
    file = await stored(alice)
    _login(api, alice)

    async def disappeared(*_args):
        return {}

    monkeypatch.setattr(library, "describe_files", disappeared)
    response = await metadata(api, file.object_key)
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}
