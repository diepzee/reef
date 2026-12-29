"""One atomic filing operation for all kinds, without changing their content."""

from uuid import UUID, uuid4

import asyncpg
import pytest
from conftest import _login
from test_artifact_methods import keep
from test_folders import HEADERS, create, store


async def put(api, path="notes.md", **extra):
    return await api.put(
        f"/api/engrams/personal/{path}",
        headers=HEADERS,
        json={
            "body": "Keep this text.",
            "message": "Keep",
            "expected_version": 0,
            **extra,
        },
    )


async def move(api, refs, folder):
    return await api.post(
        "/api/items/move", headers=HEADERS, json={"refs": refs, "folder_id": folder}
    )


async def test_mixed_selection_and_delete_preserve_content(api, world, seed):
    alice, _, _ = world
    _login(api, alice)
    assert (await put(api)).status_code == 200
    file = await store(alice)
    artifact = await keep(alice, "personal")
    folder = await create(api)
    before = dict(await seed.fetchrow("SELECT * FROM engrams WHERE path = 'notes.md'"))
    refs = ["personal/notes.md", f"personal/file/{file.object_key}", artifact["ref"]]
    result = await move(api, refs, folder["id"])
    assert result.status_code == 200, result.text
    assert result.json()["moved"] == 3
    assert (
        dict(await seed.fetchrow("SELECT * FROM engrams WHERE path = 'notes.md'"))
        == before
    )
    listed = (
        await api.get(
            "/api/items", params={"space": "personal", "folder": folder["id"]}
        )
    ).json()
    assert {row["kind"] for row in listed["items"]} == {"engram", "file", "artifact"}
    engram = next(row["engram"] for row in listed["items"] if row["kind"] == "engram")
    assert engram["path"] == "notes.md"
    assert engram["folder"]["id"] == folder["id"]
    space = (await api.get("/api/folders")).json()["spaces"][0]
    assert space["total_engrams"] == space["folders"][0]["total_engram_count"] == 1
    assert space["unsorted_engrams"] == 0
    assert (
        await api.delete(f"/api/folders/{folder['id']}", headers=HEADERS)
    ).status_code == 200
    assert (
        await seed.fetchval("SELECT count(*) FROM items WHERE folder_id IS NOT NULL")
        == 0
    )
    assert (
        dict(await seed.fetchrow("SELECT * FROM engrams WHERE path = 'notes.md'"))
        == before
    )
    assert (
        await api.get("/api/items", params={"space": "personal", "folder": "unsorted"})
    ).json()["total"] == 3


async def test_bad_member_ref_or_destination_moves_nothing(api, world, seed):
    _login(api, world[0])
    await put(api)
    file = await store(world[0])
    folder = await create(api)
    for invalid in [
        "personal/missing.md",
        "personal/notes.md#part=1",
        f"personal/file/{file.object_key}#page=1",
        "personal/artifact/not-a-uuid",
        "not-a-ref",
    ]:
        refused = await move(api, ["personal/notes.md", invalid], folder["id"])
        assert refused.status_code in {400, 404}, refused.text
        assert (
            await seed.fetchval(
                "SELECT count(*) FROM items WHERE folder_id IS NOT NULL"
            )
            == 0
        )
    shared = await api.post(
        "/api/folders", headers=HEADERS, json={"space": "team", "name": "Team"}
    )
    refused = await move(api, ["personal/notes.md"], shared.json()["id"])
    assert refused.status_code == 400
    assert (
        await seed.fetchval("SELECT count(*) FROM items WHERE folder_id IS NOT NULL")
        == 0
    )


async def test_creation_in_folder_is_atomic_and_later_edits_keep_it(api, world, seed):
    _login(api, world[0])
    refused = await put(api, folder_id=str(uuid4()))
    assert refused.status_code == 404
    assert await seed.fetchval("SELECT count(*) FROM engrams") == 0
    folder = await create(api)
    made = await put(api, folder_id=folder["id"])
    assert made.status_code == 200, made.text
    await put(api, expected_version=1, body="Edited")
    assert await seed.fetchval("SELECT folder_id FROM items") == UUID(folder["id"])
    assert await seed.fetchval("SELECT version FROM engrams") == 2


async def test_old_and_new_writers_see_the_same_filing(api, world, seed):
    _login(api, world[0])
    file = await store(world[0], folder="Old")
    artifact = await keep(world[0], "personal", folder="Old")
    dest = await create(api, "New")
    for table, ident in [
        ("attachments", file.id),
        ("artifacts", UUID(artifact["artifact"])),
    ]:
        assert (
            await seed.fetchval("SELECT folder_id FROM items WHERE id=$1", ident)
            == file.folder_id
        )
        await seed.execute(
            f"UPDATE {table} SET folder_id=$1 WHERE id=$2", UUID(dest["id"]), ident
        )
        assert await seed.fetchval(
            "SELECT folder_id FROM items WHERE id=$1", ident
        ) == UUID(dest["id"])
        await seed.execute("UPDATE items SET folder_id=NULL WHERE id=$1", ident)
        assert (
            await seed.fetchval(f"SELECT folder_id FROM {table} WHERE id=$1", ident)
            is None
        )


async def test_database_refuses_cross_space_folder(api, world, seed):
    _login(api, world[0])
    await put(api)
    folder = (
        await api.post(
            "/api/folders", headers=HEADERS, json={"space": "team", "name": "Team"}
        )
    ).json()
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await seed.execute("UPDATE items SET folder_id=$1", UUID(folder["id"]))


async def test_viewer_cannot_file_engram(api, world, graph, seed):
    alice, _, shared = world
    _login(api, alice)
    await api.put(
        "/api/engrams/team/note.md",
        headers=HEADERS,
        json={"body": "Note", "message": "Keep"},
    )
    folder = (
        await api.post(
            "/api/folders", headers=HEADERS, json={"space": "team", "name": "Team"}
        )
    ).json()
    viewer = await graph.person("folder-viewer@example.test", "Viewer")
    await graph.add_membership(viewer, shared, "viewer", alias="team")
    _login(api, viewer)
    assert (await move(api, ["team/note.md"], folder["id"])).status_code == 403
    assert (
        await seed.fetchval("SELECT count(*) FROM items WHERE folder_id IS NOT NULL")
        == 0
    )


async def test_json_export_preserves_engram_filing(api, world):
    import json

    from conftest import caller_for

    from reef.export import build_json_export

    _login(api, world[0])
    folder = await create(api, "Papers")
    assert (await put(api, folder_id=folder["id"])).status_code == 200
    from reef.db import transaction_scope

    async with transaction_scope():
        exported = json.loads(await build_json_export(caller_for(world[0]).principal))
    entry = next(
        e
        for space in exported["spaces"]
        for e in space["engrams"]
        if e["path"] == "notes.md"
    )
    assert entry["folder"] == "Papers"
