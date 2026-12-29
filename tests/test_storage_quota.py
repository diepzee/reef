"""Owner quotas cover every writer, races, lifecycle and private totals."""

import asyncio
from uuid import uuid4

import asyncpg
import pytest
from conftest import MemoryStore, _login, caller_for, probe_dsn

from reef.access import arm
from reef.attachments import add_attachment
from reef.db import StorageLimitExceeded, transaction_scope
from reef.methods import capture
from reef.models import AccountStorage, Engram
from reef.storage import account_usage, expire_reservations


@pytest.fixture
def stored(monkeypatch):
    MemoryStore.objects.clear()
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    return MemoryStore.objects


async def usage(person):
    async with transaction_scope():
        await arm(caller_for(person).principal)
        return await account_usage(caller_for(person).principal)


async def allowance(seed, person, size):
    await seed.execute(
        "UPDATE account_storage SET limit_bytes=$1 WHERE person_id=$2", size, person.id
    )


async def upload(person, size, space="personal", store=None):
    return await add_attachment(
        caller_for(person).principal,
        space,
        b"x" * size,
        "text/plain",
        filename="file.txt",
        description="Test file",
        store=store or MemoryStore(),
    )


async def test_default_and_shared_charge_owner_once(graph, seed):
    owner = await graph.person("owner@example.test", "Owner")
    guest = await graph.person("guest@example.test", "Guest")
    await graph.personal_space(owner)
    await graph.personal_space(guest)
    await graph.shared_space("shared", owner, guest)
    await upload(owner, 4)
    await upload(guest, 6, "shared")
    assert await usage(owner) == {
        "used_bytes": 10,
        "limit_bytes": 5_000_000_000,
        "remaining_bytes": 4_999_999_990,
    }
    assert (await usage(guest))["used_bytes"] == 0
    async with transaction_scope():
        await arm(caller_for(guest).principal)
        assert len(await AccountStorage.select()) == 1


async def test_exact_boundary_and_http_refusal_without_object(api, world, seed, stored):
    owner = world[0]
    current = (await usage(owner))["used_bytes"]
    await allowance(seed, owner, current + 3)
    _login(api, owner)
    first = await api.post(
        "/api/spaces/personal/files",
        files={"file": ("a.txt", b"abc", "text/plain")},
        headers={"x-reef-csrf": "1"},
    )
    assert first.status_code == 200, first.text
    second = await api.post(
        "/api/spaces/personal/files",
        files={"file": ("b.txt", b"d", "text/plain")},
        headers={"x-reef-csrf": "1"},
    )
    assert second.status_code == 409, second.text
    assert second.json()["error"] == "storage_limit"
    assert len(stored) == 1
    assert (await api.get("/api/me/storage")).json()["remaining_bytes"] == 0


async def test_unicode_edits_and_delete_release_bytes(graph, seed):
    owner = await graph.person("notes@example.test", "Notes")
    space = await graph.personal_space(owner)
    await allowance(seed, owner, 4)
    principal = caller_for(owner).principal
    async with transaction_scope():
        await arm(principal)
        note = Engram(space_id=space.id, path="note.md", title="Note", body="éé")
        await note.save()
    assert (await usage(owner))["used_bytes"] == 4
    with pytest.raises(StorageLimitExceeded):
        async with transaction_scope():
            await arm(principal)
            await Engram.update({Engram.body: "ééx"}).where(Engram.id == note.id)
    # Lowering the allowance never prevents a shrinking edit or deletion.
    await allowance(seed, owner, 1)
    async with transaction_scope():
        await arm(principal)
        await Engram.update({Engram.body: "é"}).where(Engram.id == note.id)
    assert (await usage(owner))["used_bytes"] == 2
    async with transaction_scope():
        await arm(principal)
        await Engram.delete().where(Engram.id == note.id)
    assert (await usage(owner))["used_bytes"] == 0


@pytest.mark.parametrize("cancel", [False, True])
async def test_failed_or_cancelled_put_releases_reservation(graph, seed, cancel):
    owner = await graph.person("failed@example.test", "Failed")
    await graph.personal_space(owner)
    await allowance(seed, owner, 10)

    class Broken(MemoryStore):
        async def put(self, *args):
            assert (await usage(owner))["used_bytes"] == 10
            raise asyncio.CancelledError() if cancel else RuntimeError("failed")

    with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
        await upload(owner, 10, store=Broken())
    assert (await usage(owner))["used_bytes"] == 0
    await upload(owner, 10)


async def test_concurrent_uploads_cannot_overspend(graph, seed):
    owner = await graph.person("race@example.test", "Race")
    await graph.personal_space(owner)
    await allowance(seed, owner, 10)
    results = await asyncio.gather(
        upload(owner, 6), upload(owner, 6), return_exceptions=True
    )
    assert sum(isinstance(result, StorageLimitExceeded) for result in results) == 1
    assert (await usage(owner))["used_bytes"] == 6


async def test_abandoned_reservations_expire_and_late_completion_rechecks(graph, seed):
    owner = await graph.person("stale@example.test", "Stale")
    space = await graph.personal_space(owner)
    await allowance(seed, owner, 10)
    key = uuid4()
    await seed.execute(
        "INSERT INTO attachments (id,space_id,object_key,filename,mime,byte_size,description,status,created_at) VALUES ($1,$2,'stale','a.txt','text/plain',10,'','pending',current_timestamp-interval '25 hours')",
        key,
        space.id,
    )
    assert (await usage(owner))["used_bytes"] == 10
    async with transaction_scope():
        assert await expire_reservations() == 1
    assert (await usage(owner))["used_bytes"] == 0
    await upload(owner, 10)
    with pytest.raises(asyncpg.CheckViolationError, match="no room"):
        await seed.execute("UPDATE attachments SET status='ready' WHERE id=$1", key)


async def test_transfer_moves_charge_and_refuses_full_destination(graph, seed):
    first = await graph.person("first@example.test", "First")
    second = await graph.person("second@example.test", "Second")
    await graph.personal_space(second)
    space = await graph.shared_space("shared", first, second)
    await upload(first, 9, "shared")
    await allowance(seed, second, 8)
    with pytest.raises(asyncpg.CheckViolationError, match="no room"):
        await seed.execute(
            "UPDATE spaces SET owner_person_id=$1 WHERE id=$2", second.id, space.id
        )
    assert (await usage(first))["used_bytes"] == 9
    assert (await usage(second))["used_bytes"] == 0
    await allowance(seed, second, 9)
    await seed.execute(
        "UPDATE spaces SET owner_person_id=$1 WHERE id=$2", second.id, space.id
    )
    assert (await usage(first))["used_bytes"] == 0
    assert (await usage(second))["used_bytes"] == 9
    await seed.execute("DELETE FROM spaces WHERE id=$1", space.id)
    assert (await usage(second))["used_bytes"] == 0


async def test_counters_and_internal_helpers_are_not_app_writable(graph):
    owner = await graph.person("rights@example.test", "Rights")
    await graph.personal_space(owner)
    conn = await asyncpg.connect(probe_dsn())
    try:
        for statement in (
            "UPDATE account_storage SET limit_bytes=99999999999",
            "UPDATE account_storage SET used_bytes=0",
            "UPDATE spaces SET storage_bytes=0",
            "UPDATE items SET storage_bytes=0",
            "SELECT reef_storage_charge(NULL, -100)",
        ):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute(statement)
    finally:
        await conn.close()


async def test_artifact_current_source_data_and_comments_count_once(graph, seed):
    owner = await graph.person("artifact@example.test", "Artifact")
    space = await graph.personal_space(owner)
    artifact = uuid4()
    await seed.execute(
        "INSERT INTO artifacts (id,space_id,title,kind,description) VALUES ($1,$2,'A','html','A')",
        artifact,
        space.id,
    )
    await seed.execute(
        "INSERT INTO artifact_versions (id,artifact_id,number,title,description,source,message) VALUES ($1,$2,1,'A','A','old','kept')",
        uuid4(),
        artifact,
    )
    assert (await usage(owner))["used_bytes"] == 3
    await seed.execute(
        "INSERT INTO artifact_versions (id,artifact_id,number,title,description,source,message) VALUES ($1,$2,2,'A','A','hello','kept')",
        uuid4(),
        artifact,
    )
    # Not current yet; retained historical sources never double the charge.
    assert (await usage(owner))["used_bytes"] == 3
    await seed.execute("UPDATE artifacts SET version=2 WHERE id=$1", artifact)
    assert (await usage(owner))["used_bytes"] == 5
    await seed.execute(
        "INSERT INTO artifact_data (id,artifact_id,person_id,key,value) VALUES ($1,$2,$3,'x','123')",
        uuid4(),
        artifact,
        owner.id,
    )
    await seed.execute(
        "INSERT INTO artifact_comments (id,artifact_id,version,text,quote) VALUES ($1,$2,2,'abc','hi')",
        uuid4(),
        artifact,
    )
    assert (await usage(owner))["used_bytes"] == 14
    await seed.execute("DELETE FROM artifacts WHERE id=$1", artifact)
    assert (await usage(owner))["used_bytes"] == 0


async def test_assistant_gets_storage_refusal_and_no_partial_artifact(graph, seed):
    from reef.methods import MethodError
    from reef.methods.artifacts import keep_artifact

    owner = await graph.person("assistant@example.test", "Assistant")
    await graph.personal_space(owner)
    await allowance(seed, owner, 2)
    with pytest.raises(MethodError) as refused:
        await keep_artifact(
            caller_for(owner),
            "keep",
            "personal",
            title="A",
            kind="html",
            source="<p>hello</p>",
            description="A",
        )
    assert refused.value.code == "storage_limit"
    assert await seed.fetchval("SELECT count(*) FROM artifacts") == 0
    assert (await usage(owner))["used_bytes"] == 0


async def test_item_move_between_owners_moves_storage(graph, seed):
    first = await graph.person("move1@example.test", "First")
    second = await graph.person("move2@example.test", "Second")
    await graph.personal_space(first)
    destination = await graph.personal_space(second)
    file = await upload(first, 9)
    await allowance(seed, second, 8)
    with pytest.raises(asyncpg.CheckViolationError, match="no room"):
        await seed.execute(
            "UPDATE attachments SET space_id=$1 WHERE id=$2", destination.id, file.id
        )
    assert (await usage(first))["used_bytes"] == 9
    assert (await usage(second))["used_bytes"] == 0
    await allowance(seed, second, 9)
    await seed.execute(
        "UPDATE attachments SET space_id=$1 WHERE id=$2", destination.id, file.id
    )
    assert (await usage(first))["used_bytes"] == 0
    assert (await usage(second))["used_bytes"] == 9


async def test_folder_response_discloses_only_callers_account_usage(api, graph):
    owner = await graph.person("folder-owner@example.test", "Owner")
    guest = await graph.person("folder-guest@example.test", "Guest")
    await graph.personal_space(owner)
    await graph.personal_space(guest)
    await graph.shared_space("team", owner, guest)
    await upload(owner, 100)
    await upload(guest, 20)
    _login(api, guest)
    payload = (await api.get("/api/folders")).json()
    assert payload["storage"]["used_bytes"] == 20
    assert payload["storage"]["owned_spaces"] == ["personal"]
    assert "team" in {space["space"] for space in payload["spaces"]}


async def test_artifact_shrinks_when_account_is_already_over_limit(graph, seed):
    from reef.artifacts import save_artifact

    owner = await graph.person("shrink@example.test", "Shrink")
    await graph.personal_space(owner)
    principal = caller_for(owner).principal
    async with transaction_scope():
        saved = await save_artifact(
            principal,
            "personal",
            title="A",
            kind="html",
            source="<p>long</p>",
            description="A",
            message="Keep",
            channel="person",
        )
    await allowance(seed, owner, 1)
    async with transaction_scope():
        await save_artifact(
            principal,
            "personal",
            artifact=str(saved.id),
            expected_version=1,
            title="A",
            kind="html",
            source="<p>x</p>",
            description="A",
            message="Shorter",
            channel="person",
        )
    assert (await usage(owner))["used_bytes"] == len("<p>x</p>")
