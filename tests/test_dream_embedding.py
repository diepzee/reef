"""The embedding worker runs the late gate only after all vectors are current."""

from uuid import UUID

import pytest
from conftest import caller_for, save_as
from dream_helpers import apply
from test_dreams import rewrite, setup_note
from test_embedding import FakeEmbedder

from reef import embedding, worker
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.models import Dream


@pytest.fixture
def service(monkeypatch):
    """Enable checked dreams and replace the existing embedding service locally."""
    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().dream, "enabled", True)
    monkeypatch.setattr(get_settings().embedding, "url", "http://test.invalid")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(get_settings().embedding, "delay_seconds", 0)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    return fake


async def test_worker_checks_after_embedding(world, service):
    """A separate check job runs after the embedding job commits."""
    caller, note = await setup_note(world)
    result = await apply(caller.principal, [rewrite(note)])
    await worker.drain("dream-test")
    async with transaction_scope():
        await arm(caller.principal)
        dream = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        assert dream.status == "checked"
        assert dream.late_checked_at is not None


async def test_hook_waits_for_every_changed_engram(world, service):
    """One completed vector cannot stand in for all of a dream's new content."""
    from reef.dreams import after_embedding

    caller = caller_for(world[0])
    first = await save_as(caller, "personal", "first.md", "First 12.")
    second = await save_as(caller, "personal", "second.md", "Second 34.")
    result = await apply(
        caller.principal,
        [rewrite(first, "First 12. Updated."), rewrite(second, "Second 34. Updated.")],
    )
    async with transaction_scope():
        await embedding.embed_engram(caller.principal, first.id, service)
        await after_embedding(caller.principal, first.id, service.model_id)
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).status == "applied"
        await embedding.embed_engram(caller.principal, second.id, service)
        await after_embedding(caller.principal, second.id, service.model_id)
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).status == "applied"
    await worker.drain("late-check-test")
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await Dream.objects().get(Dream.id == UUID(result["dream"]))
        ).status == "checked"
