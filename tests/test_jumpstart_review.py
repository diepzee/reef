"""Regressions raised in the independent review of the first Jumpstart build."""

# Imported pytest fixture names are intentionally repeated as parameters.
# ruff: noqa: F811

import asyncio
import importlib
from contextvars import Context

import asyncpg
import httpx
import pytest
from conftest import MemoryStore, _login, caller_for
from test_embedding import FakeEmbedder
from test_file_embedding import _pages
from test_jumpstart import CSRF, enabled, new_batch  # noqa: F401

from reef import embedding, filetext, jumpstart
from reef.access import arm
from reef.attachments import delete_attachment
from reef.db import transaction_scope
from reef.models import Attachment
from reef.rls import person_column_grant_statements
from reef.testaccount import NotATestAccount, SharedWithOthers, reset

DATA = b"A remembered garden."


def test_jumpstart_migration_bounds_lock_wait():
    """DDL must fail promptly rather than queue behind live application traffic."""
    migration = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_16t12_00_00_000000"
    )
    assert migration.STATEMENTS[0] == "SET LOCAL lock_timeout = '5s'"


@pytest.mark.parametrize("remove", [False, True])
async def test_batch_mutation_finishes_during_read(
    world, enabled, monkeypatch, seed, remove
):
    """Upload/removal complete while the reader is deliberately paused in its transaction."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal, ["one.txt", "two.txt"])
    first = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    entered, finish = asyncio.Event(), asyncio.Event()

    async def parts(data, kind):
        """Keep the real job transaction open while another request runs."""
        entered.set()
        await finish.wait()
        return ["A source page."], 1

    async def read():
        """Run the same read function and transaction boundary as the worker."""
        async with transaction_scope():
            return await filetext.read_file(principal, first.id, MemoryStore())

    monkeypatch.setattr(filetext.local, "read_parts", parts)
    task = asyncio.create_task(read())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        operation = (
            jumpstart.remove(principal, batch, MemoryStore())
            if remove
            else jumpstart.upload(principal, batch, 1, DATA, MemoryStore())
        )
        await asyncio.wait_for(operation, 2)
    finally:
        finish.set()
        result = await asyncio.wait_for(task, 3)
    if remove:
        assert result is None
        assert await seed.fetchval("SELECT count(*) FROM attachments") == 0
        assert await seed.fetchval("SELECT count(*) FROM file_pages") == 0
    else:
        assert result == "read"


@pytest.mark.parametrize("status,age", [("failed", 0), ("pending", 3601)])
async def test_failed_or_stale_upload_can_replace_its_slot(
    world, enabled, seed, status, age
):
    """Failed rows and pending rows older than one hour permit a complete retry."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    first = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    await seed.execute(
        "UPDATE attachments SET status=$2, created_at=LOCALTIMESTAMP-make_interval(secs=>$3) WHERE id=$1",
        first.id,
        status,
        float(age),
    )
    replacement = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    assert replacement.id != first.id
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 1
    assert first.object_key not in MemoryStore.objects


async def test_stale_writer_cannot_finish_after_slot_replacement(world, enabled, seed):
    """An expired writer cannot revive its row or remove its successor's object."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    entered, finish = asyncio.Event(), asyncio.Event()

    class PausedStore(MemoryStore):
        """Pause the first object put beyond the admission timeout."""

        async def put(self, key, data, mime):
            """Wait until the replacement was committed before finishing."""
            entered.set()
            await finish.wait()
            await super().put(key, data, mime)

    task = asyncio.create_task(
        jumpstart.upload(principal, batch, 0, DATA, PausedStore())
    )
    try:
        await asyncio.wait_for(entered.wait(), 3)
        await seed.execute(
            "UPDATE attachments SET created_at=LOCALTIMESTAMP-INTERVAL '2 hours'"
        )
        replacement = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    finally:
        finish.set()
        try:
            await task
        except jumpstart.JumpstartRefused:
            pass
    assert await seed.fetchval("SELECT id FROM attachments") == replacement.id
    assert list(MemoryStore.objects) == [replacement.object_key]


async def test_deleted_file_reuses_slot_without_free_embedding(
    world, enabled, monkeypatch, seed
):
    """Ordinary deletion permits re-upload, but cannot renew the slot's free attempt."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    first = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, first.id, MemoryStore())
        assert await embedding.embed_file(principal, first.id, FakeEmbedder()) == 1
    await delete_attachment(principal, "personal", first.object_key, MemoryStore())
    async with transaction_scope():
        files = (await jumpstart.listing(principal))["batches"][0]["files"]
        assert files[0]["state"] == "removed"
        assert files[0]["retryable"] is True
    replacement = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    monkeypatch.setattr(enabled.embedding, "daily_cap", 1)
    await seed.execute(
        "INSERT INTO embedding_spend (id, person_id, day, pieces) VALUES (gen_random_uuid(), $1, CURRENT_DATE, 1)",
        principal.person_id,
    )
    async with transaction_scope():
        await filetext.read_file(principal, replacement.id, MemoryStore())
        with pytest.raises(embedding.CapReached):
            await embedding.embed_file(principal, replacement.id, FakeEmbedder())


async def test_claim_is_not_a_person_edit_even_after_grant_reapply(
    world, enabled, seed, probe
):
    """A constrained app role can claim once but cannot clear its quota marker."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    assert not await probe.fetchval(
        "SELECT has_column_privilege(current_user, 'persons', 'jumpstart_first_batch', 'UPDATE')"
    )
    await seed.execute(
        "UPDATE persons SET jumpstart_first_batch=NULL WHERE id=$1", principal.person_id
    )
    for sql in person_column_grant_statements():
        await seed.execute(sql)
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(principal.person_id)
        )
        assert not await probe.fetchval(
            "SELECT has_column_privilege(current_user, 'persons', 'jumpstart_first_batch', 'UPDATE')"
        )
        await probe.execute("SELECT reef_claim_jumpstart($1)", file.id)
        assert (
            await probe.fetchval(
                "SELECT jumpstart_first_batch FROM persons WHERE id=$1",
                principal.person_id,
            )
            == batch
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute(
                    "UPDATE persons SET jumpstart_first_batch=NULL WHERE id=$1",
                    principal.person_id,
                )


async def test_spent_initial_attempt_retries_with_smaller_daily_cap(
    world, enabled, monkeypatch
):
    """An initial service failure still permits a later ordinary-cap-sized retry."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    await _pages(principal, file.id, ["word " * 120] * 4)
    fake = FakeEmbedder()

    async def fail(texts):
        """Simulate a service failure without a network request."""
        raise httpx.ConnectError("fixture")

    monkeypatch.setattr(fake, "embed", fail)
    async with transaction_scope():
        with pytest.raises(embedding.ServiceFailed):
            await embedding.embed_file(principal, file.id, fake)
    monkeypatch.setattr(enabled.embedding, "daily_cap", 2)
    async with transaction_scope():
        assert await embedding.embed_file(principal, file.id, FakeEmbedder()) == 2
        assert await embedding.spent_today(principal) == 2


async def test_existing_rows_and_mutations_are_inert_while_off(
    api, world, enabled, monkeypatch
):
    """Turning the feature off hides mutations and disables both extra allowances."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    monkeypatch.setattr(enabled.jumpstart, "enabled", False)
    _login(api, world[0])
    assert (
        await api.put(f"/api/jumpstart/{batch}/0", content=DATA, headers=CSRF)
    ).status_code == 404
    assert (
        await api.delete(
            f"/api/jumpstart/{batch}", headers={**CSRF, "X-Reef-Confirm": str(batch)}
        )
    ).status_code == 404
    monkeypatch.setattr(enabled.reading, "daily_pages", 0)
    async with transaction_scope():
        with pytest.raises(filetext.AllowanceSpent):
            await filetext.read_file(principal, file.id, MemoryStore())
        await arm(principal)
        await Attachment.raw(
            "UPDATE attachments SET text_status='read' WHERE id={}", file.id
        )
        assert await jumpstart.first_embedding(principal, file.id) is False


async def test_reset_restores_jumpstart_allowance(graph, seed, enabled):
    """A flagged solo test person can repeat the first-drop flow after a reset."""
    person = await graph.person("jumpstart-reset@example.test", "Fictional reset")
    await graph.personal_space(person)
    principal = caller_for(person).principal
    await seed.execute("INSERT INTO test_accounts (person_id) VALUES ($1)", person.id)
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
        await embedding.embed_file(principal, file.id, FakeEmbedder())
    await reset(principal, None)
    assert (
        await seed.fetchval(
            "SELECT jumpstart_first_batch FROM persons WHERE id=$1", person.id
        )
        is None
    )
    assert (
        await seed.fetchval(
            "SELECT COALESCE(sum(bonus_pages),0) FROM jumpstart_batches WHERE person_id=$1",
            person.id,
        )
        == 0
    )
    assert await seed.fetchval("SELECT count(*) FROM jumpstart_embedding_slots") == 0
    async with transaction_scope():
        assert (await jumpstart.listing(principal))["batches"] == []


async def test_batch_owner_has_an_index(seed):
    """Owner-scoped lists must not scan every person's batch."""
    assert await seed.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_indexes WHERE tablename='jumpstart_batches' AND indexdef LIKE '%(person_id)%')"
    )


async def test_storage_value_error_is_not_exposed(api, world, enabled, monkeypatch):
    """Unexpected storage exceptions must not become caller-readable validation text."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)

    async def broken(*args, **kwargs):
        """Raise a storage error carrying internal details."""
        raise ValueError("private storage detail")

    monkeypatch.setattr(jumpstart, "upload", broken)
    _login(api, world[0])
    with pytest.raises(ValueError, match="private storage detail"):
        await api.put(f"/api/jumpstart/{batch}/0", content=DATA, headers=CSRF)


@pytest.mark.parametrize(
    "body",
    ["[" * 20000 + "0" + "]" * 20000, "9" * 20000],
    ids=["deep", "large-integer"],
)
async def test_deep_json_is_a_bad_request(api, world, enabled, body):
    """Excessive JSON depth or integer length must be refused without a server error."""
    _login(api, world[0])
    response = await api.post("/api/jumpstart", content=body, headers=CSRF)
    assert response.status_code == 400


async def test_progress_uses_configured_limits(api, world, enabled, monkeypatch, seed):
    """Progress text and browser settings use the actual upload and reading limits."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    await seed.execute(
        "UPDATE attachments SET text_status='partly_read' WHERE id=$1", file.id
    )
    monkeypatch.setattr(enabled.reading, "pages_per_file", 3)
    monkeypatch.setattr(enabled.files, "max_bytes", 7_000_000)
    _login(api, world[0])
    body = (await api.get("/api/jumpstart")).json()
    assert body["max_bytes"] == 7_000_000
    assert body["pages_per_file"] == 3
    assert body["batches"][0]["files"][0]["reason"] == "Read in part (over 3 pages)"


async def test_removal_during_embedding_does_not_invert_batch_locks(world, enabled):
    """Removing a batch and charging a completed embedding cannot deadlock."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
    entered, finish = asyncio.Event(), asyncio.Event()
    fake = FakeEmbedder()
    embed = fake.embed

    async def paused(texts):
        """Hold the embedding transaction open until removal owns the batch lock."""
        entered.set()
        await finish.wait()
        return await embed(texts)

    fake.embed = paused

    async def index():
        """Use the real job boundary and first-pass reservation."""
        async with transaction_scope():
            return await embedding.embed_file(principal, file.id, fake)

    async def remove():
        """Take the removal lock before releasing the embedding service."""
        async with transaction_scope():
            await jumpstart.locked(principal, batch)
            finish.set()
            await Attachment.delete().where(Attachment.jumpstart_batch == batch)

    task = asyncio.create_task(index())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        await asyncio.wait_for(remove(), 3)
    finally:
        finish.set()
        await asyncio.wait_for(task, 3)


@pytest.mark.parametrize("flagged", [False, True])
async def test_jumpstart_reset_keeps_existing_guard(world, enabled, seed, flagged):
    """The Jumpstart reset helper preserves both test-person and sharing checks."""
    person = world[0]
    principal = caller_for(person).principal
    batch = await new_batch(principal)
    await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    if flagged:
        await seed.execute(
            "INSERT INTO test_accounts (person_id) VALUES ($1)", person.id
        )
    with pytest.raises(SharedWithOthers if flagged else NotATestAccount):
        await reset(principal, None)
    assert (
        await seed.fetchval(
            "SELECT jumpstart_first_batch FROM persons WHERE id=$1", person.id
        )
        == batch
    )


async def test_recent_pending_upload_is_not_replaceable(world, enabled, seed):
    """A pending upload younger than one hour retains its slot."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    await seed.execute(
        "UPDATE attachments SET status='pending', created_at=LOCALTIMESTAMP-INTERVAL '59 minutes' WHERE id=$1",
        file.id,
    )
    with pytest.raises(jumpstart.JumpstartRefused):
        await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    assert await seed.fetchval("SELECT id FROM attachments") == file.id


async def test_claim_and_slot_ledger_are_private(world, enabled, probe):
    """The new definer and slot history do not cross a person's boundary."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
        await embedding.embed_file(principal, file.id, FakeEmbedder())
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(world[1].id)
        )
        assert (
            await probe.fetchval("SELECT count(*) FROM jumpstart_embedding_slots") == 0
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute("SELECT reef_claim_jumpstart($1)", file.id)
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(principal.person_id)
        )
        assert (
            await probe.fetchval("SELECT count(*) FROM jumpstart_embedding_slots") == 1
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute("DELETE FROM jumpstart_embedding_slots")


async def test_two_attempts_cannot_share_one_free_slot(world, enabled, seed):
    """A waiting attempt rechecks the spent file row after the first one commits."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
    ready = asyncio.Queue()

    async def second():
        """Expose this backend before waiting for the first reservation's file lock."""
        async with transaction_scope():
            await arm(principal)
            pid = (await Attachment.raw("SELECT pg_backend_pid() AS pid"))[0]["pid"]
            await ready.put(pid)
            return await jumpstart.first_embedding(principal, file.id)

    async with transaction_scope():
        await arm(principal)
        assert await jumpstart.first_embedding(principal, file.id)
        # A new context must not inherit Piccolo's transaction ContextVar.
        task = asyncio.create_task(second(), context=Context())
        pid = await ready.get()
        async with asyncio.timeout(3):
            while not await seed.fetchval(
                "SELECT cardinality(pg_blocking_pids($1)) > 0", pid
            ):
                await asyncio.sleep(0.01)
        await embedding._charge_file_or_daily(principal, file.id, 1, True)
    assert await asyncio.wait_for(task, 3) is False
