"""Folder access, atomic moves, stable file addresses and assistant paths."""

import base64
from uuid import UUID

import pytest
from conftest import Store, _login, caller_for

from reef.access import arm
from reef.attachments import add_attachment
from reef.context import build_index
from reef.db import transaction_scope
from reef.methods import capture, find
from reef.models import Attachment, Folder

HEADERS = {"X-Reef-Csrf": "1"}


async def test_unicode_controls_are_normal_validation_errors(api, world, monkeypatch):
    """Web creation, renaming and assistant paths reject invisible separators."""
    from reef.methods import MethodError

    alice, _, _ = world
    _login(api, alice)
    existing = await create(api, "Visible")
    monkeypatch.setattr(capture, "S3ObjectStore", Store)
    codes = [0, 0x85, 0xAD, 0x61C, 0x2028, 0x2029, 0xFEFF, 0xE0001]
    codes += list(range(0x200B, 0x2010))
    codes += list(range(0x202A, 0x202F))
    codes += list(range(0x2060, 0x206A))
    for code in codes:
        name = f"A{chr(code)}"
        for method, path, body in [
            ("POST", "/api/folders", {"space": "personal", "name": name}),
            ("PATCH", f"/api/folders/{existing['id']}", {"name": name}),
        ]:
            response = await api.request(method, path, headers=HEADERS, json=body)
            assert response.status_code == 400, (hex(code), response.text)
            assert response.json()["error"] == "bad_request"
            assert "control characters" in response.json()["detail"]
        with pytest.raises(MethodError) as error:
            await capture.store_file(
                caller_for(alice),
                "Keep",
                "personal",
                "x.txt",
                "eA==",
                "text/plain",
                "x",
                folder=f"Parent/{name}",
            )
        assert error.value.code == "invalid_folder"
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        assert await Folder.count() == 1
        assert await Attachment.count() == 0


async def test_nfc_names_and_lowercase_matching_agree_across_writers(api, world):
    """Web and assistant paths store NFC and use lower rather than casefold."""
    alice, _, _ = world
    _login(api, alice)
    composed = await create(api, "Cafe\u0301")
    assert composed["name"] == "Café"
    file = await store(alice, folder="CAFE\u0301")
    assert str(file.folder_id) == composed["id"]
    duplicate = await api.post(
        "/api/folders", headers=HEADERS, json={"space": "personal", "name": "CAFÉ"}
    )
    assert duplicate.status_code == 400
    assert duplicate.json()["detail"] == "A folder with this name already exists here."
    upper = await create(api, "STRASSE")
    lower = await create(api, "straße")
    assert upper["id"] != lower["id"]
    assert str((await store(alice, folder="Straße")).folder_id) == lower["id"]
    assert str((await store(alice, folder="strasse")).folder_id) == upper["id"]
    moved = await api.patch(
        f"/api/folders/{lower['id']}", headers=HEADERS, json={"name": "Straße"}
    )
    assert moved.status_code == 200
    renamed = await api.patch(
        f"/api/folders/{upper['id']}",
        headers=HEADERS,
        json={"name": "Re\u0301sume\u0301"},
    )
    assert renamed.json()["name"] == "Résumé"
    assert (
        str((await store(alice, folder="Re\u0301sume\u0301")).folder_id) == upper["id"]
    )
    assistant_created = await store(alice, folder="E\u0301tage")
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        row = (
            await Folder.objects()
            .where(Folder.id == assistant_created.folder_id)
            .first()
        )
        assert row.name == "Étage"


async def test_assistant_unique_violation_becomes_folder_validation(world, monkeypatch):
    """An index uniqueness error never escapes the assistant as a database error."""
    from asyncpg import UniqueViolationError

    from reef.methods import MethodError

    alice, _, _ = world
    original = Folder.raw

    def conflicting_insert(query, *args, **kwargs):
        """Simulate a database uniqueness violation for an attempted insertion.

        :param query: SQL statement
        :param args: bound SQL arguments
        :param kwargs: query options
        :returns: original query for non-inserts
        """
        if query.startswith("INSERT INTO folders"):
            raise UniqueViolationError("folders_sibling_name")
        return original(query, *args, **kwargs)

    monkeypatch.setattr(Folder, "raw", conflicting_insert)
    monkeypatch.setattr(capture, "S3ObjectStore", Store)
    with pytest.raises(MethodError) as error:
        await capture.store_file(
            caller_for(alice),
            "Keep",
            "personal",
            "x.txt",
            "eA==",
            "text/plain",
            "x",
            folder="Clash",
        )
    assert error.value.code == "invalid_folder"
    assert str(error.value) == "A folder with this name already exists here."


async def create(api, name="House", space="personal", parent=None):
    """Create a folder through the API and return its metadata.

    :param api: authenticated client
    :param name: folder name
    :param space: space alias
    :param parent: optional parent UUID
    :returns: folder response
    """
    response = await api.post(
        "/api/folders",
        headers=HEADERS,
        json={
            "space": space,
            "name": name,
            "parent_id": parent,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def store(person, space="personal", folder=None):
    """Store a small file in a chosen folder.

    :param person: owner
    :param space: space alias
    :param folder: optional folder path
    :returns: ready attachment
    """
    return await add_attachment(
        caller_for(person).principal,
        space,
        b"contract",
        "text/plain",
        filename="contract.txt",
        description="contract",
        store=Store(),
        folder=folder,
    )


async def test_moves_and_delete_keep_files_and_addresses(api, world, monkeypatch):
    """Nested deletion unsorts files and preserves their immutable addresses."""
    alice, _, _ = world
    from reef.web import routes_api

    monkeypatch.setattr(routes_api, "S3ObjectStore", Store)
    file = await store(alice)
    _login(api, alice)
    root = await create(api)
    child = await create(api, "Contracts", parent=root["id"])
    before = await api.get(
        f"/api/files/personal/{file.object_key}", follow_redirects=False
    )
    moved = await api.post(
        "/api/files/move",
        headers=HEADERS,
        json={"keys": [file.object_key], "folder_id": child["id"]},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["folder"]["path"] == "House/Contracts"
    assert (await api.get("/api/files", params={"folder": root["id"]})).json()[
        "total"
    ] == 0
    assert (
        await api.get("/api/files", params={"folder": root["id"], "subfolders": "true"})
    ).json()["total"] == 1
    after = await api.get(
        f"/api/files/personal/{file.object_key}", follow_redirects=False
    )
    assert before.status_code == after.status_code
    assert before.status_code == 302
    assert before.headers.get("location") == after.headers.get("location")
    renamed = await api.patch(
        f"/api/folders/{root['id']}", headers=HEADERS, json={"name": "Home"}
    )
    assert renamed.status_code == 200
    assert (await api.get("/api/files")).json()["files"][0]["folder"][
        "path"
    ] == "Home/Contracts"
    deleted = await api.delete(f"/api/folders/{root['id']}", headers=HEADERS)
    assert deleted.json()["moved_to_unsorted"] == 1
    listed = (await api.get("/api/files?folder=unsorted")).json()["files"]
    assert [entry["key"] for entry in listed] == [file.object_key]
    assert listed[0]["folder"] is None
    final = await api.get(
        f"/api/files/personal/{file.object_key}", follow_redirects=False
    )
    assert final.headers["location"] == before.headers["location"]
    assert (await api.get("/api/folders")).json()["spaces"][0]["folders"] == []


async def test_private_folders_and_atomic_cross_space_moves(api, world):
    """No route exposes private folders or partly applies an invalid move."""
    alice, bob, _ = world
    private = await store(alice)
    shared = await store(alice, "team")
    _login(api, alice)
    root = await create(api)
    target = await create(api, "Team", "team")
    failed = await api.post(
        "/api/files/move",
        headers=HEADERS,
        json={
            "keys": [shared.object_key, private.object_key],
            "folder_id": target["id"],
        },
    )
    assert failed.status_code == 400
    assert all(
        file["folder"] is None for file in (await api.get("/api/files")).json()["files"]
    )
    assert (
        await api.patch(
            f"/api/folders/{root['id']}",
            headers=HEADERS,
            json={"parent_id": target["id"]},
        )
    ).status_code == 400
    _login(api, bob)
    assert all(
        folder["id"] != root["id"]
        for space in (await api.get("/api/folders")).json()["spaces"]
        for folder in space["folders"]
    )
    for method, path, body in [
        (
            "POST",
            "/api/folders",
            {"space": "personal", "name": "Hidden", "parent_id": root["id"]},
        ),
        ("PATCH", f"/api/folders/{root['id']}", {"name": "Hidden"}),
        ("PATCH", f"/api/folders/{target['id']}", {"parent_id": root["id"]}),
        ("DELETE", f"/api/folders/{root['id']}", None),
        (
            "POST",
            "/api/files/move",
            {"keys": [shared.object_key], "folder_id": root["id"]},
        ),
        (
            "POST",
            "/api/files/move",
            {
                "keys": [shared.object_key, private.object_key],
                "folder_id": target["id"],
            },
        ),
    ]:
        assert (
            await api.request(method, path, headers=HEADERS, json=body)
        ).status_code == 404


async def test_viewers_read_but_every_writing_route_refuses(api, world, graph):
    """Viewer access follows existing file permissions on every changing route."""
    alice, bob, team = world
    file = await store(alice, "team")
    _login(api, alice)
    root = await create(api, space="team")
    await graph.set_role(bob, team, "viewer")
    _login(api, bob)
    listed = (await api.get("/api/folders")).json()["spaces"]
    shared = next(item for item in listed if item["space"] == "team")
    assert shared["writable"] is False
    assert shared["folders"][0]["id"] == root["id"]
    for method, path, body in [
        ("POST", "/api/folders", {"space": "team", "name": "New"}),
        ("PATCH", f"/api/folders/{root['id']}", {"name": "Renamed"}),
        ("PATCH", f"/api/folders/{root['id']}", {"parent_id": None}),
        ("DELETE", f"/api/folders/{root['id']}", None),
        (
            "POST",
            "/api/files/move",
            {"keys": [file.object_key], "folder_id": root["id"]},
        ),
        ("POST", "/api/files/move", {"keys": [file.object_key], "folder_id": None}),
    ]:
        response = await api.request(method, path, headers=HEADERS, json=body)
        assert response.status_code == 403, response.text


async def test_cycles_names_depth_and_csrf(api, world):
    """Tree constraints apply to roots, nested moves and case-insensitive names."""
    alice, _, _ = world
    _login(api, alice)
    root = await create(api)
    child = await create(api, "Child", parent=root["id"])
    assert (
        await api.patch(
            f"/api/folders/{root['id']}",
            headers=HEADERS,
            json={"parent_id": child["id"]},
        )
    ).status_code == 400
    for name in [
        "house",
        "HOUSE",
        "bad/name",
        "bad\\name",
        "bad\nname",
        "x" * 121,
        "..",
    ]:
        assert (
            await api.post(
                "/api/folders",
                headers=HEADERS,
                json={"space": "personal", "name": name},
            )
        ).status_code == 400
    for depth in range(3, 9):
        child = await create(api, str(depth), parent=child["id"])
    assert (
        await api.post(
            "/api/folders",
            headers=HEADERS,
            json={"space": "personal", "name": "9", "parent_id": child["id"]},
        )
    ).status_code == 400
    assert (
        await api.post("/api/folders", json={"space": "personal", "name": "No CSRF"})
    ).status_code == 403


async def test_rls_hides_and_refuses_other_persons_folders(world):
    """RLS protects folder rows even when no route checks access."""
    alice, bob, _ = world
    file = await store(alice, folder="House/Contracts")
    async with transaction_scope():
        await arm(caller_for(bob).principal)
        assert await Folder.select().where(Folder.id == file.folder_id) == []
        assert (
            await Folder.update({Folder.name: "Changed"})
            .where(Folder.id == file.folder_id)
            .returning(Folder.id)
            == []
        )
        assert (
            await Folder.delete()
            .where(Folder.id == file.folder_id)
            .returning(Folder.id)
            == []
        )
    with pytest.raises(Exception, match="row-level security"):
        async with transaction_scope():
            await arm(caller_for(bob).principal)
            await Folder(space_id=file.space_id, name="Hidden").save()


async def test_assistant_paths_on_store_open_search_and_index(world, monkeypatch):
    """The assistant can file uploads and gets the same path on every result."""
    alice, _, _ = world
    monkeypatch.setattr(capture, "S3ObjectStore", Store)
    monkeypatch.setattr(find, "S3ObjectStore", Store)
    caller = caller_for(alice)
    result = await capture.store_file(
        caller,
        "Keep contract",
        "personal",
        "contract.txt",
        base64.b64encode(b"contract").decode(),
        "text/plain",
        "contract",
        folder="House/Contracts",
    )
    assert result["folder"] == "House/Contracts"
    async with transaction_scope():
        await arm(caller.principal)
        opened = await find._read_file(
            caller.principal, "personal", result["key"], page=1
        )
        assert opened["folder"] == "House/Contracts"
        index = await build_index(caller.principal)
        assert index.spaces[0].attachments[0]["folder"] == "House/Contracts"
        from reef.search import search_engrams

        hits = await search_engrams(caller.principal, "contract", semantic=False)
        assert (
            next(hit for hit in hits if hit["kind"] == "file")["folder"]
            == "House/Contracts"
        )
        row = (
            await Attachment.objects()
            .where(Attachment.object_key == result["key"])
            .first()
        )
        assert isinstance(row.folder_id, UUID)


async def test_sibling_clashes_rename_and_concurrent_cycles(api, world):
    """Concurrent parent swaps cannot create a cycle; siblings cannot collide."""
    import asyncio

    alice, _, _ = world
    _login(api, alice)
    one = await create(api, "One")
    two = await create(api, "Two")
    await create(api, "Same", parent=one["id"])
    await create(api, "Same", parent=two["id"])
    assert (
        await api.patch(
            f"/api/folders/{two['id']}", headers=HEADERS, json={"name": "ONE"}
        )
    ).status_code == 400
    answers = await asyncio.gather(
        api.patch(
            f"/api/folders/{one['id']}", headers=HEADERS, json={"parent_id": two["id"]}
        ),
        api.patch(
            f"/api/folders/{two['id']}", headers=HEADERS, json={"parent_id": one["id"]}
        ),
    )
    assert sorted(response.status_code for response in answers) == [200, 400]


async def test_store_reuses_case_insensitive_paths_and_refuses_bad_paths(
    world, monkeypatch
):
    """Folder paths are validated before any file or folder is stored."""
    from reef.methods import MethodError

    alice, _, _ = world
    first = await store(alice, folder="House/Contracts")
    second = await store(alice, folder="house/contracts")
    assert first.folder_id == second.folder_id
    monkeypatch.setattr(capture, "S3ObjectStore", Store)
    for path in [
        "/House",
        "House//Contracts",
        "House/..",
        "House/Bad\nName",
        "/".join(["x"] * 9),
    ]:
        with pytest.raises(MethodError) as error:
            await capture.store_file(
                caller_for(alice),
                "Keep",
                "personal",
                "x.txt",
                "eA==",
                "text/plain",
                "x",
                folder=path,
            )
        assert error.value.code == "invalid_folder"
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        assert await Folder.count() == 2
        assert await Attachment.count() == 2
