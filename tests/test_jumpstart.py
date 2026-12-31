"""Private drops, admission, background work and durable first-drop allowances."""

import asyncio
from uuid import UUID

import httpx
import pytest
from conftest import MemoryStore, _login, caller_for, save_as
from filefixtures import docx_bytes, text_pdf
from test_embedding import FakeEmbedder

from reef import embedding, filetext, jumpstart
from reef.access import AccessDenied, arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.models import Attachment, FilePage, JumpstartBatch, Person
from reef.web import routes_jumpstart
from reef.worker import drain

CSRF = {"X-Reef-Csrf": "1"}


@pytest.fixture
def enabled(monkeypatch):
    """Enable only local reading and in-memory object storage.

    :returns: the product settings
    """
    settings = get_settings()
    monkeypatch.setattr(settings.jumpstart, "enabled", True)
    monkeypatch.setattr(settings.reading, "enabled", True)
    monkeypatch.setattr(settings.embedding, "url", "")
    monkeypatch.setattr(settings.rerank, "url", "")
    monkeypatch.setattr(filetext, "S3ObjectStore", MemoryStore)
    monkeypatch.setattr(routes_jumpstart, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    return settings


async def new_batch(principal, names=None, data=b"A remembered garden."):
    """Create a fixed personal manifest.

    :param principal: the owner
    :param names: file names, or one text file
    :param data: bytes each file declares
    :returns: the batch identifier
    """
    async with transaction_scope():
        batch = await jumpstart.create(
            principal,
            [
                {"name": name, "mime": "text/plain", "size": len(data)}
                for name in (names or ["garden.txt"])
            ],
        )
    return UUID(batch["id"])


async def test_off_by_default_and_auth_csrf(api, world, monkeypatch):
    """The feature is off by default and mutations require session and CSRF."""
    from reef.config import JumpstartSettings

    assert JumpstartSettings().enabled is False
    assert (await api.get("/api/jumpstart")).status_code == 401
    _login(api, world[0])
    assert (await api.get("/api/jumpstart")).json() == {"enabled": False, "batches": []}
    assert (
        await api.post("/api/jumpstart", json={"files": []}, headers=CSRF)
    ).status_code == 404
    monkeypatch.setattr(get_settings().jumpstart, "enabled", True)
    assert (await api.post("/api/jumpstart", json={"files": []})).status_code == 403


async def test_twenty_mixed_files_get_states_and_worker_reads(
    api, world, enabled, seed
):
    """Twenty mixed files get immediate states and are read by one worker."""
    _login(api, world[0])
    recipes = [
        ("note.txt", b"The garden key is in the blue pot.", "text/plain"),
        ("note.md", b"# Garden\nThe gate opens at noon.", "text/markdown"),
        ("note.html", b"<p>The gate opens at noon.</p>", "text/html"),
        (
            "note.pdf",
            text_pdf(["The garden key is in the blue pot."]),
            "application/pdf",
        ),
        (
            "note.docx",
            docx_bytes(["The garden key is in the blue pot."]),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    ] * 4
    response = await api.post(
        "/api/jumpstart",
        json={
            "files": [
                {"name": name, "mime": mime, "size": len(data)}
                for name, data, mime in recipes
            ]
        },
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    batch = response.json()
    assert len(batch["files"]) == 20
    for item, (_, data, _) in enumerate(recipes):
        response = await api.put(
            f"/api/jumpstart/{batch['id']}/{item}", content=data, headers=CSRF
        )
        assert response.status_code == 200, response.text
    states = (await api.get("/api/jumpstart")).json()["batches"][0]["files"]
    assert len(states) == 20 and all(file["state"] == "waiting" for file in states)
    assert await drain("jumpstart-test") >= 1
    states = (await api.get("/api/jumpstart")).json()["batches"][0]["files"]
    assert all(file["state"] == "read" for file in states), states
    assert await seed.fetchval("SELECT count(*) FROM file_pages") == 20


async def test_manifest_bound_size_rejection_and_immutable_slot(api, world, enabled):
    """Bound the manifest, persist size refusals and refuse reused slots."""
    _login(api, world[0])
    file = {"name": "x.txt", "mime": "text/plain", "size": 1}
    response = await api.post(
        "/api/jumpstart", json={"files": [file] * 51}, headers=CSRF
    )
    assert response.status_code == 400 and "50" in response.json()["detail"]
    response = await api.post(
        "/api/jumpstart",
        json={"files": [file, {**file, "size": get_settings().files.max_bytes + 1}]},
        headers=CSRF,
    )
    batch = response.json()
    assert batch["files"][1]["state"] == "refused"
    assert (
        await api.put(f"/api/jumpstart/{batch['id']}/1", content=b"x", headers=CSRF)
    ).status_code == 400
    assert (
        await api.put(f"/api/jumpstart/{batch['id']}/2", content=b"x", headers=CSRF)
    ).status_code == 400
    assert (
        await api.put(f"/api/jumpstart/{batch['id']}/0", content=b"xx", headers=CSRF)
    ).status_code == 400
    assert (
        await api.put(f"/api/jumpstart/{batch['id']}/0", content=b"x", headers=CSRF)
    ).status_code == 200
    assert (
        await api.put(f"/api/jumpstart/{batch['id']}/0", content=b"x", headers=CSRF)
    ).status_code == 400
    assert (await api.get("/api/jumpstart")).json()["batches"][0]["files"][1][
        "reason"
    ] == f"Larger than {get_settings().files.max_bytes / 1_000_000:g} MB"


async def test_first_drop_uses_bonus_second_uses_daily_and_removal_cannot_reset(
    world, enabled, seed
):
    """A depleted daily allowance does not block the first drop or reset on removal."""
    principal = caller_for(world[0]).principal
    await seed.execute(
        "INSERT INTO reading_spend (id, person_id, day, reader, pages) VALUES (gen_random_uuid(), $1, CURRENT_DATE, 'plain', 2000)",
        principal.person_id,
    )
    first = await new_batch(principal)
    file = await jumpstart.upload(
        principal, first, 0, b"A remembered garden.", MemoryStore()
    )
    async with transaction_scope():
        assert await filetext.read_file(principal, file.id, MemoryStore()) == "read"
        assert await filetext.spent_pages_today(principal) == 2000
    assert (
        await seed.fetchval(
            "SELECT bonus_pages FROM jumpstart_batches WHERE id=$1", first
        )
        == 1
    )
    second = await new_batch(principal)
    next_file = await jumpstart.upload(
        principal, second, 0, b"A remembered garden.", MemoryStore()
    )
    async with transaction_scope():
        with pytest.raises(filetext.AllowanceSpent):
            await filetext.read_file(principal, next_file.id, MemoryStore())
    await jumpstart.remove(principal, first, MemoryStore())
    assert (
        await seed.fetchval(
            "SELECT jumpstart_first_batch FROM persons WHERE id=$1", principal.person_id
        )
        == first
    )
    third = await new_batch(principal)
    last_file = await jumpstart.upload(
        principal, third, 0, b"A remembered garden.", MemoryStore()
    )
    async with transaction_scope():
        with pytest.raises(filetext.AllowanceSpent):
            await filetext.read_file(principal, last_file.id, MemoryStore())


async def test_full_default_batch_fits_the_bonus(world, enabled, seed, monkeypatch):
    """All fifty 200-page files finish with the ordinary daily budget exhausted."""
    principal = caller_for(world[0]).principal
    await seed.execute(
        "INSERT INTO reading_spend (id, person_id, day, reader, pages) VALUES (gen_random_uuid(), $1, CURRENT_DATE, 'plain', 2000)",
        principal.person_id,
    )
    batch = await new_batch(
        principal, [f"file-{item}.txt" for item in range(enabled.jumpstart.max_files)]
    )

    async def parts(data, kind):
        """Return the ordinary per-file maximum to isolate budget accounting."""
        return ["A source page."] * 200, 200

    monkeypatch.setattr(filetext.local, "read_parts", parts)
    for item in range(enabled.jumpstart.max_files):
        file = await jumpstart.upload(
            principal, batch, item, b"A remembered garden.", MemoryStore()
        )
        async with transaction_scope():
            assert await filetext.read_file(principal, file.id, MemoryStore()) == "read"
    assert (
        await seed.fetchval(
            "SELECT bonus_pages FROM jumpstart_batches WHERE id=$1", batch
        )
        == 10000
    )
    assert await seed.fetchval("SELECT count(*) FROM file_pages") == 10000
    async with transaction_scope():
        assert await filetext.spent_pages_today(principal) == 2000


async def test_whole_reader_resumes_with_bonus_and_daily_allowance(
    world, enabled, seed, monkeypatch
):
    """One bonus and one daily page leave the third part for a later day."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(
        principal, batch, 0, b"A remembered garden.", MemoryStore()
    )
    await seed.execute(
        "UPDATE jumpstart_batches SET bonus_pages=9999 WHERE id=$1", batch
    )
    monkeypatch.setattr(enabled.reading, "daily_pages", 1)

    async def parts(data, kind):
        """Return three logical pages to isolate combined allowance accounting."""
        return ["one", "two", "three"], 3

    monkeypatch.setattr(filetext.local, "read_parts", parts)
    async with transaction_scope():
        assert await filetext.read_file(principal, file.id, MemoryStore()) == "waiting"
        assert await filetext.spent_pages_today(principal) == 1
    assert await seed.fetchval("SELECT count(*) FROM file_pages") == 2
    assert (
        await seed.fetchval(
            "SELECT bonus_pages FROM jumpstart_batches WHERE id=$1", batch
        )
        == 10000
    )
    async with transaction_scope():
        with pytest.raises(filetext.AllowanceSpent):
            await filetext.read_file(principal, file.id, MemoryStore())
    await seed.execute(
        "UPDATE reading_spend SET day=day-1 WHERE person_id=$1", principal.person_id
    )
    async with transaction_scope():
        assert await filetext.read_file(principal, file.id, MemoryStore()) == "read"
        assert await filetext.spent_pages_today(principal) == 1
    rows = await seed.fetch("SELECT number, text FROM file_pages ORDER BY number")
    assert [(row["number"], row["text"]) for row in rows] == [
        (1, "one"),
        (2, "two"),
        (3, "three"),
    ]
    assert await seed.fetchval("SELECT SUM(pages) FROM reading_spend") == 2
    assert (
        await seed.fetchval(
            "SELECT bonus_pages FROM jumpstart_batches WHERE id=$1", batch
        )
        == 10000
    )


async def test_first_embedding_bypasses_daily_once(world, enabled, seed, monkeypatch):
    """The first pass gets separate spend; later changes and batches use the cap."""
    principal = caller_for(world[0]).principal
    fake = FakeEmbedder()
    monkeypatch.setattr(enabled.embedding, "daily_cap", 1)
    await seed.execute(
        "INSERT INTO embedding_spend (id, person_id, day, pieces) VALUES (gen_random_uuid(), $1, CURRENT_DATE, 1)",
        principal.person_id,
    )
    first = await new_batch(principal)
    file = await jumpstart.upload(
        principal, first, 0, b"A remembered garden.", MemoryStore()
    )
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
        assert await embedding.embed_file(principal, file.id, fake) == 1
        assert await embedding.spent_today(principal) == 1
        assert await embedding.embed_file(principal, file.id, fake) == 0
    assert (
        await seed.fetchval(
            "SELECT jumpstart_embedding_pieces FROM attachments WHERE id=$1", file.id
        )
        == 1
    )
    await seed.execute(
        "UPDATE attachments SET description='changed' WHERE id=$1", file.id
    )
    async with transaction_scope():
        with pytest.raises(embedding.CapReached):
            await embedding.embed_file(principal, file.id, fake)
    second = await new_batch(principal)
    next_file = await jumpstart.upload(
        principal, second, 0, b"A remembered garden.", MemoryStore()
    )
    async with transaction_scope():
        await filetext.read_file(principal, next_file.id, MemoryStore())
        with pytest.raises(embedding.CapReached):
            await embedding.embed_file(principal, next_file.id, fake)


async def test_first_embedding_keeps_501_piece_ceiling(
    world, enabled, seed, monkeypatch
):
    """The first-pass allowance cannot raise the existing file chunk ceiling."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(
        principal, batch, 0, b"A remembered garden.", MemoryStore()
    )
    await seed.execute("UPDATE attachments SET text_status='read' WHERE id=$1", file.id)
    await seed.execute(
        "INSERT INTO file_pages (id, attachment_id, number, text, reader) "
        "SELECT gen_random_uuid(), $1, n, repeat('garden ', 2800), 'plain' FROM generate_series(1, 200) AS n",
        file.id,
    )
    monkeypatch.setattr(enabled.embedding, "daily_cap", 0)
    fake = FakeEmbedder()
    async with transaction_scope():
        assert await embedding.embed_file(principal, file.id, fake) == 501
        assert await embedding.spent_today(principal) == 0
        assert await embedding.embed_file(principal, file.id, fake) == 0
    assert len(fake.sent) == 501
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM file_embeddings WHERE attachment_id=$1", file.id
        )
        == 501
    )
    assert (
        await seed.fetchval(
            "SELECT jumpstart_embedding_pieces FROM attachments WHERE id=$1", file.id
        )
        == 501
    )


async def test_failed_first_embedding_is_spent(world, enabled, seed, monkeypatch):
    """A service failure consumes the one initial attempt and cannot reset it."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(
        principal, batch, 0, b"A remembered garden.", MemoryStore()
    )
    fake = FakeEmbedder()

    async def fail(texts):
        """Fail locally without making a network request."""
        raise httpx.ConnectError("Local fixture failure")

    monkeypatch.setattr(fake, "embed", fail)
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
        with pytest.raises(embedding.ServiceFailed):
            await embedding.embed_file(principal, file.id, fake)
    assert await seed.fetchval(
        "SELECT jumpstart_embedding_spent FROM attachments WHERE id=$1", file.id
    )
    assert (
        await seed.fetchval(
            "SELECT jumpstart_embedding_pieces FROM attachments WHERE id=$1", file.id
        )
        == 1
    )
    monkeypatch.setattr(enabled.embedding, "daily_cap", 1)
    await seed.execute(
        "INSERT INTO embedding_spend (id, person_id, day, pieces) VALUES (gen_random_uuid(), $1, CURRENT_DATE, 1)",
        principal.person_id,
    )
    async with transaction_scope():
        with pytest.raises(embedding.CapReached):
            await embedding.embed_file(principal, file.id, FakeEmbedder())


async def test_only_one_concurrent_batch_claims_allowance(world, enabled, seed):
    """Concurrent first drops cannot both claim the one-time bonus."""
    principal = caller_for(world[0]).principal
    batches = [await new_batch(principal), await new_batch(principal)]
    files = await asyncio.gather(
        *(
            jumpstart.upload(
                principal, batch, 0, b"A remembered garden.", MemoryStore()
            )
            for batch in batches
        )
    )
    async with transaction_scope():
        await arm(principal)
        person = await Person.objects().where(Person.id == principal.person_id).first()
        assert person.jumpstart_first_batch in batches
        assert sorted(
            [await jumpstart.bonus_left(principal, file.id) for file in files]
        ) == [0, 10000]


async def test_remove_preserves_engrams_and_other_files(api, world, enabled, seed):
    """Removal needs confirmation and changes only the chosen batch's files and text."""
    principal = caller_for(world[0]).principal
    await save_as(
        caller_for(world[0]), "personal", "approved.md", "Keep this approved engram."
    )
    batches = [await new_batch(principal), await new_batch(principal)]
    for batch in batches:
        file = await jumpstart.upload(
            principal, batch, 0, b"A remembered garden.", MemoryStore()
        )
        async with transaction_scope():
            await filetext.read_file(principal, file.id, MemoryStore())
            await embedding.embed_file(principal, file.id, FakeEmbedder())
    before = await seed.fetchval("SELECT count(*) FROM engrams")
    _login(api, world[0])
    assert (
        await api.delete(f"/api/jumpstart/{batches[0]}", headers=CSRF)
    ).status_code == 400
    assert (
        await api.delete(
            f"/api/jumpstart/{batches[0]}",
            headers={**CSRF, "X-Reef-Confirm": str(batches[0])},
        )
    ).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 1
    assert await seed.fetchval("SELECT count(*) FROM file_pages") == 1
    assert await seed.fetchval("SELECT count(*) FROM file_embeddings") == 1
    assert await seed.fetchval("SELECT count(*) FROM engrams") == before
    assert len(MemoryStore.objects) == 1


async def test_removal_during_object_put_cleans_late_bytes(world, enabled, seed):
    """A completed removal wins over an in-flight object upload."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    entered, finish = asyncio.Event(), asyncio.Event()

    class PausedStore(MemoryStore):
        """Hold the object write while removal commits."""

        async def put(self, key, data, mime):
            """Signal the pending row, then write only after removal."""
            entered.set()
            await finish.wait()
            await super().put(key, data, mime)

    task = asyncio.create_task(
        jumpstart.upload(principal, batch, 0, b"A remembered garden.", PausedStore())
    )
    await asyncio.wait_for(entered.wait(), 5)
    await jumpstart.remove(principal, batch, MemoryStore())
    finish.set()
    with pytest.raises(AccessDenied):
        await asyncio.wait_for(task, 5)
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0
    assert await seed.fetchval("SELECT count(*) FROM file_pages") == 0
    assert MemoryStore.objects == {}
    assert await seed.fetchval("SELECT count(*) FROM jobs") == 0


async def test_other_person_cannot_list_upload_remove_or_read(
    api, world, enabled, seed
):
    """Batch identifiers, files and read text remain owner-private under RLS."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(
        principal, batch, 0, b"A remembered garden.", MemoryStore()
    )
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
    _login(api, world[1])
    assert (await api.get("/api/jumpstart")).json()["batches"] == []
    assert (
        await api.put(f"/api/jumpstart/{batch}/0", content=b"x", headers=CSRF)
    ).status_code == 404
    assert (
        await api.delete(
            f"/api/jumpstart/{batch}", headers={**CSRF, "X-Reef-Confirm": str(batch)}
        )
    ).status_code == 404
    assert (await api.get(f"/api/files/personal/{file.object_key}")).status_code == 404
    async with transaction_scope():
        await arm(caller_for(world[1]).principal)
        assert await JumpstartBatch.count() == 0
        assert await Attachment.count() == 0
        assert await FilePage.count() == 0
    assert (
        await seed.fetchval(
            "SELECT s.kind FROM attachments a JOIN spaces s ON s.id=a.space_id WHERE a.id=$1",
            file.id,
        )
        == "personal"
    )
