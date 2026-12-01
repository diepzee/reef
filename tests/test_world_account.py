"""Production-world loading stays confined to an approved test account."""

from pathlib import Path

import pytest
import world
import world_account
import world_schema
from conftest import MemoryStore
from test_testaccount_reset import _save, _store_file, _test_person, principal_for

from reef.config import get_settings
from reef.testaccount import NotATestAccount, SharedWithOthers


@pytest.fixture
def export():
    """Build the small public example through the real export path."""
    root = Path(__file__).resolve().parents[1] / "eval/world/examples"
    return world.export_world(world_schema.load_world(root))[0]


@pytest.fixture(autouse=True)
def services(monkeypatch):
    """Enable job enqueueing without calling a real embedding service."""
    settings = get_settings()
    monkeypatch.setattr(settings.embedding, "url", "http://unused.invalid")
    monkeypatch.setattr(settings.reading, "enabled", True)


async def test_real_and_shared_accounts_are_refused(household, seed, export):
    """Neither an unflagged person nor a shared test person can be wiped."""
    person = household["wouter"]
    principal = principal_for(person)
    await _save(principal, "personal", "keep.md", "Keep this")
    for refusal in (NotATestAccount, SharedWithOthers):
        with pytest.raises(refusal):
            await world_account.load(
                principal,
                export,
                MemoryStore(),
                replace=True,
                expected={"engrams": 1, "files": 0},
            )
        assert await world_account.counts(principal) == {"engrams": 1, "files": 0}
        if refusal is NotATestAccount:
            await seed.execute(
                "INSERT INTO test_accounts(person_id) VALUES($1)", person.id
            )


@pytest.mark.parametrize("replace,expected", [(False, 1), (True, 0)])
async def test_replacement_requires_reviewed_counts(
    graph, seed, export, replace, expected
):
    """Missing replacement consent or changed counts leaves data and jobs intact."""
    person, _ = await _test_person(graph, seed)
    principal = principal_for(person)
    await _save(principal, "personal", "keep.md", "Keep this")
    jobs = await seed.fetchval("SELECT count(*) FROM jobs")
    with pytest.raises(world_account.Refused):
        await world_account.load(
            principal,
            export,
            MemoryStore(),
            replace=replace,
            expected={"engrams": expected, "files": 0},
        )
    assert await world_account.counts(principal) == {"engrams": 1, "files": 0}
    assert await seed.fetchval("SELECT count(*) FROM jobs") == jobs
    assert await seed.fetchval("SELECT reset_at FROM test_accounts") is None


async def test_replacement_uploads_files_and_queues_all_vectors(graph, seed, export):
    """The whole world, its bytes and indexing jobs replace only the selected data."""
    person, _ = await _test_person(graph, seed)
    principal = principal_for(person)
    other = await graph.person("other@example.test", "Other")
    await graph.personal_space(other)
    await _save(principal_for(other), "personal", "keep.md", "Keep this")
    store = MemoryStore()
    await _save(principal, "personal", "old.md", "Old test data")
    await _store_file(principal, "personal", store)
    old_key = await seed.fetchval("SELECT object_key FROM attachments")
    result = await world_account.load(
        principal,
        export,
        store,
        replace=True,
        expected={"engrams": 1, "files": 1},
    )
    assert result == {"engrams": 4, "files": 1}
    assert await world_account.counts(principal_for(other)) == {
        "engrams": 1,
        "files": 0,
    }
    assert old_key not in store.objects
    for key, item in world_account.file_items(export):
        assert await store.get(key) == item["text"].encode()
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM jobs WHERE person_id=$1 AND status='queued'",
            person.id,
        )
        == 5
    )
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM jobs WHERE person_id=$1 AND run_after>LOCALTIMESTAMP",
            person.id,
        )
        == 0
    )


async def test_upload_failure_rolls_back_the_replacement(graph, seed, export):
    """An object-store failure restores the old rows and leaves old bytes intact."""
    person, _ = await _test_person(graph, seed)
    principal = principal_for(person)
    await _save(principal, "personal", "old.md", "Old test data")
    await _store_file(principal, "personal", MemoryStore())
    old_key = await seed.fetchval("SELECT object_key FROM attachments")

    class BrokenStore(MemoryStore):
        """An object store that fails only on new uploads."""

        async def put(self, key: str, data: bytes, mime: str) -> None:
            """Raise before storing anything."""
            raise OSError("upload failed")

    with pytest.raises(OSError):
        await world_account.load(
            principal,
            export,
            BrokenStore(),
            replace=True,
            expected={"engrams": 1, "files": 1},
        )
    assert await world_account.counts(principal) == {"engrams": 1, "files": 1}
    assert await MemoryStore().get(old_key) == b"bytes"
    assert await seed.fetchval("SELECT reset_at FROM test_accounts") is None


async def test_target_selection_refuses_zero_or_multiple_accounts(graph, seed):
    """An unattended command never guesses which account is the test target."""
    with pytest.raises(world_account.Refused):
        await world_account.select_account(seed)
    first, _ = await _test_person(graph, seed)
    assert (await world_account.select_account(seed)).person_id == first.id
    await _test_person(graph, seed, email="second@example.test")
    with pytest.raises(world_account.Refused):
        await world_account.select_account(seed)


async def test_inspection_detects_cross_account_file_keys(graph, seed, export):
    """A file key belonging elsewhere is counted before any upload can overwrite it."""
    first, _ = await _test_person(graph, seed)
    other = await graph.person("other@example.test", "Other")
    await graph.personal_space(other)
    await _store_file(principal_for(other), "personal", MemoryStore())
    key = await seed.fetchval("SELECT object_key FROM attachments")
    counts = await world_account.inspect_account(seed, principal_for(first), [key])
    assert counts == {
        "foreign_spaces": 0,
        "other_members": 0,
        "foreign_file_keys": 1,
        "running_jobs": 0,
    }
