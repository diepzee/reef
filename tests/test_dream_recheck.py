"""Recheck plain numeric labels and the revision-constraint lock boundary."""

import importlib
from unittest.mock import AsyncMock

import pytest
from dream_helpers import apply
from test_dreams import rewrite, setup_note, switches  # noqa: F401

from reef.db import transaction_scope
from reef.dreams import missing_facts
from reef.engrams import get_engram


@pytest.mark.parametrize(
    ("old", "new", "values"),
    [
        ("budget 500, cost 300", "budget 300, cost 500", {"500", "300"}),
        ("budget 500, kosten 300", "budget 300, kosten 500", {"500", "300"}),
        (
            "budget 500.50, cost 300.25",
            "budget 300.25, cost 500.50",
            {"500.50", "300.25"},
        ),
        (
            "budget 500,50, kosten 300,25",
            "budget 300,25, kosten 500,50",
            {"500,50", "300,25"},
        ),
    ],
)
def test_plain_numbers_keep_their_labels(old, new, values):
    """The review's plain-number examples fail without relying on a month name."""
    assert missing_facts(old, new) == values
    assert not missing_facts(old, old)


@pytest.mark.parametrize("cost", ["cost", "kosten"])
async def test_apply_refuses_swapped_plain_numbers(world, cost):
    """The structural gate rolls back the swap and preserves the earlier revision."""
    caller, note = await setup_note(world, f"budget 500, {cost} 300")
    result = await apply(caller.principal, [rewrite(note, f"budget 300, {cost} 500")])
    assert result["reason_code"] == "facts_lost"
    async with transaction_scope():
        current = await get_engram(caller.principal, "personal", note.path)
        assert current.version == note.version
        assert current.body == note.body


async def test_revision_constraint_validation_has_its_own_transaction(monkeypatch):
    """NOT VALID alone is insufficient if validation retains the earlier strong lock."""
    module = importlib.import_module(
        "reef.piccolo_migrations.reef_2026_12_04t10_00_00_000000"
    )
    execute = AsyncMock()
    monkeypatch.setattr(module, "run_ddl_atomically", execute)
    manager = await module.forwards()
    for callback in manager.raw:
        await callback()
    assert execute.await_count == 2
    install, validate = [call.args[0] for call in execute.await_args_list]
    added = [sql for sql in install if "ADD CONSTRAINT revisions_channel_known" in sql]
    assert len(added) == 1 and added[0].endswith("NOT VALID")
    assert not any("VALIDATE CONSTRAINT" in sql for sql in install)
    assert validate == [
        "SET LOCAL lock_timeout = '5s'",
        "ALTER TABLE revisions VALIDATE CONSTRAINT revisions_channel_known",
    ]
