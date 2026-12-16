"""Regressions from the second independent review of Jumpstart."""

# Imported pytest fixtures are repeated as test parameters.
# ruff: noqa: F811
import asyncio
import importlib
import os
import time
from pathlib import Path

import pytest
from conftest import MemoryStore, caller_for
from test_embedding import FakeEmbedder
from test_file_embedding import _pages
from test_jumpstart import enabled, new_batch  # noqa: F401

from reef import embedding, filetext, jumpstart
from reef.access import arm
from reef.attachments import delete_attachment
from reef.db import transaction_scope

DATA = b"A remembered garden."


@pytest.mark.parametrize("batch_removal", [True, False])
async def test_removal_finishes_before_embedding_service_returns(
    world, enabled, seed, batch_removal
):
    """Both removal paths finish while the real embedding call remains paused."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
    entered, finish = asyncio.Event(), asyncio.Event()
    fake = FakeEmbedder()
    original = fake.embed

    async def paused(texts):
        """Keep the service call open until deletion has completed."""
        entered.set()
        await finish.wait()
        return await original(texts)

    fake.embed = paused

    async def index():
        """Use the worker's transaction boundary."""
        async with transaction_scope():
            return await embedding.embed_file(principal, file.id, fake)

    task = asyncio.create_task(index())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        removal = (
            jumpstart.remove(principal, batch, MemoryStore())
            if batch_removal
            else delete_attachment(
                principal, "personal", file.object_key, MemoryStore()
            )
        )
        await asyncio.wait_for(removal, 2)
        assert not finish.is_set()
    finally:
        finish.set()
        result = await asyncio.wait_for(task, 3)
    assert result == 0
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0
    assert await seed.fetchval("SELECT count(*) FROM file_embeddings") == 0
    assert await seed.fetchval("SELECT count(*) FROM jumpstart_embedding_slots") == 1


@pytest.mark.parametrize("timezone", ["America/Los_Angeles", "Asia/Tokyo"])
async def test_fresh_pending_upload_uses_database_clock(world, enabled, seed, timezone):
    """A real upload's unmodified creation time is fresh in non-UTC process zones."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    previous = os.environ.get("TZ")
    try:
        os.environ["TZ"] = timezone
        time.tzset()
        file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
        await seed.execute(
            "UPDATE attachments SET status='pending' WHERE id=$1", file.id
        )
        # Do not rewrite created_at: this must exercise the actual upload clock.
        async with transaction_scope():
            with pytest.raises(jumpstart.JumpstartRefused):
                await jumpstart.prepare(principal, batch, 0)
        delta = await seed.fetchval(
            "SELECT abs(extract(epoch FROM LOCALTIMESTAMP-created_at)) FROM attachments WHERE id=$1",
            file.id,
        )
        assert delta < 60
    finally:
        if previous is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = previous
        time.tzset()


async def test_smaller_daily_cap_keeps_all_initial_vectors(
    world, enabled, monkeypatch, seed
):
    """A later ordinary-cap attempt preserves the free pass's unchanged vectors."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    await _pages(principal, file.id, ["word " * 120] * 4)
    async with transaction_scope():
        assert await embedding.embed_file(principal, file.id, FakeEmbedder()) == 5
    before = await seed.fetch(
        "SELECT id, content_hash FROM file_embeddings ORDER BY id"
    )
    monkeypatch.setattr(enabled.embedding, "daily_cap", 2)
    async with transaction_scope():
        assert await embedding.embed_file(principal, file.id, FakeEmbedder()) == 0
    assert (
        await seed.fetch("SELECT id, content_hash FROM file_embeddings ORDER BY id")
        == before
    )


def test_jumpstart_has_one_fresh_install_migration():
    """The undeployed feature installs directly without backfill or temporary grants."""
    package = Path("src/reef/piccolo_migrations")
    assert not (package / "reef_2026_12_16t13_00_00_000000.py").exists()
    migration = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_16t12_00_00_000000"
    )
    assert migration.STATEMENTS[0] == "SET LOCAL lock_timeout = '5s'"
    assert not any(
        "DISABLE ROW LEVEL SECURITY" in sql or sql.startswith(("UPDATE ", "INSERT "))
        for sql in migration.STATEMENTS
    )
    assert not any(
        "GRANT UPDATE (jumpstart_first_batch) ON persons TO reef_app" in sql
        for sql in migration.STATEMENTS
    )


async def test_cancelled_completion_removes_pending_row_and_bytes(
    world, enabled, monkeypatch, seed
):
    """Cancellation rolls back readiness, removes the pending upload and propagates."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    entered = asyncio.Event()

    async def pause(*args):
        """Pause inside the completion transaction, after ready and claim writes."""
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(filetext, "queue_reading", pause)
    task = asyncio.create_task(
        jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    )
    await asyncio.wait_for(entered.wait(), 3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0
    assert MemoryStore.objects == {}
    assert (
        await seed.fetchval(
            "SELECT jumpstart_first_batch FROM persons WHERE id=$1", principal.person_id
        )
        is None
    )


async def test_cancelled_embedding_keeps_its_committed_reservation(
    world, enabled, seed
):
    """Cancelling the worker cannot refund a pass already reserved before the call."""
    principal = caller_for(world[0]).principal
    batch = await new_batch(principal)
    file = await jumpstart.upload(principal, batch, 0, DATA, MemoryStore())
    async with transaction_scope():
        await filetext.read_file(principal, file.id, MemoryStore())
    entered = asyncio.Event()
    fake = FakeEmbedder()

    async def pause(texts):
        """Hold the external call after its reservation has committed."""
        entered.set()
        await asyncio.Event().wait()

    fake.embed = pause

    async def index():
        """Keep the normal worker transaction around the cancelled call."""
        async with transaction_scope():
            await embedding.embed_file(principal, file.id, fake)

    task = asyncio.create_task(index())
    await asyncio.wait_for(entered.wait(), 3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await seed.fetchval("SELECT count(*) FROM jumpstart_embedding_slots") == 1
    async with transaction_scope():
        await arm(principal)
        assert await jumpstart.first_embedding(principal, file.id) is False
