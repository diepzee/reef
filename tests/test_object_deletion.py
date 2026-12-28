"""Post-commit byte deletion retries without exposing file identities."""

import asyncio
import logging
from collections import Counter
from unittest.mock import AsyncMock

import pytest
from conftest import _login
from test_attachments import FakeStore, principal_for

from reef import attachments


class FailingStore(FakeStore):
    """Keep disposable bytes and fail selected deletes a fixed number of times."""

    def __init__(self, failures):
        super().__init__()
        self.failures = failures
        self.calls = []
        self.attempts = Counter()

    async def delete(self, key):
        """Include private file details in every part of a chained exception."""
        self.calls.append(key)
        self.attempts[key] += 1
        if self.attempts[key] <= self.failures.get(key, 0):
            try:
                raise ValueError(f"private-cause: {key}")
            except ValueError as cause:
                error = OSError(f"private-message: {key} confidential-filename.pdf")
                error.add_note(f"private-note: {key}")
                raise error from cause
        await super().delete(key)


@pytest.fixture
def pauses(monkeypatch):
    """Record backoff without waiting."""
    sleep = AsyncMock()
    monkeypatch.setattr(attachments.asyncio, "sleep", sleep)
    return sleep


def assert_safe_logs(caplog, keys):
    """Check both rendered logs and records, including traceback fields."""
    records = [r for r in caplog.records if r.name == attachments.__name__]
    assert len(records) == 1
    record = records[0]
    assert record.levelno == logging.ERROR
    assert "3 attempts (OSError)" in record.getMessage()
    assert record.exc_info is None
    assert record.exc_text is None
    assert record.stack_info is None
    for private in [
        *keys,
        "confidential-filename.pdf",
        "private-message",
        "private-cause",
        "private-note",
        "Traceback",
    ]:
        assert private not in caplog.text
        assert private not in repr(record.__dict__)


@pytest.mark.parametrize("failures", [0, 1, 2, 10])
async def test_bulk_delete_retries_each_key_and_continues(failures, pauses, caplog):
    keys = ["attachments/private-first", "attachments/private-next"]
    store = FailingStore(dict.fromkeys(keys, failures))
    store.objects = dict.fromkeys(keys, b"disposable bytes")

    await attachments.erase_objects(keys, store)

    attempts = min(failures + 1, 3)
    # Each file's thumbnail is erased after it, whether or not one was made.
    assert store.calls == [
        call for key in keys for call in [key] * attempts + [attachments.key_of(key)]
    ]
    assert [c.args[0] for c in pauses.await_args_list] == [0.5, 1.0][: attempts - 1] * 2
    assert set(store.objects) == (set(keys) if failures >= 3 else set())
    if failures >= 3:
        # One safe terminal error per exhausted key, never one per attempt.
        assert len(caplog.records) == 2
        for record in caplog.records:
            assert record.exc_info is None
            assert record.exc_text is None
            assert record.stack_info is None
            assert "3 attempts (OSError)" in record.getMessage()
        for private in [*keys, "confidential-filename.pdf", "private-", "Traceback"]:
            assert private not in caplog.text
            assert private not in repr([r.__dict__ for r in caplog.records])
    else:
        assert not caplog.records


async def test_bulk_delete_continues_after_an_exhausted_key(pauses, caplog):
    keys = ["attachments/private-first", "attachments/private-next"]
    store = FailingStore({keys[0]: 10})
    store.objects = dict.fromkeys(keys, b"disposable bytes")

    await attachments.erase_objects(keys, store)

    thumbnails = [attachments.key_of(key) for key in keys]
    assert store.calls == [keys[0]] * 3 + [thumbnails[0], keys[1], thumbnails[1]]
    assert set(store.objects) == {keys[0]}
    assert_safe_logs(caplog, keys)


async def test_empty_bulk_delete_does_not_construct_storage(monkeypatch):
    def unexpected_store():
        pytest.fail("empty deletion must not construct an S3 client")

    monkeypatch.setattr(attachments, "S3ObjectStore", unexpected_store)
    await attachments.erase_objects([])


@pytest.mark.parametrize("cancel_during", ["delete", "backoff"])
async def test_bulk_delete_propagates_cancellation(cancel_during, pauses, caplog):
    store = FailingStore({"first": 10})
    if cancel_during == "delete":
        store.delete = AsyncMock(side_effect=asyncio.CancelledError)
    else:
        pauses.side_effect = asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await attachments.erase_objects(["first", "next"], store)

    if cancel_during == "delete":
        store.delete.assert_awaited_once_with("first")
        pauses.assert_not_awaited()
    else:
        assert store.calls == ["first"]
        pauses.assert_awaited_once_with(0.5)
    assert not caplog.records


@pytest.mark.parametrize("flow", ["space", "account", "single"])
@pytest.mark.parametrize("failures", [2, 10])
async def test_deletion_flows_commit_before_retrying_bytes(
    flow, failures, api, graph, seed, monkeypatch, pauses, caplog
):
    """Use real HTTP routes/transactions and an independent connection at delete."""
    person = await graph.person("deletion@example.test", "Disposable")
    personal = await graph.personal_space(person)
    space = await graph.shared_space("disposable", person)
    target = personal if flow != "space" else space
    alias = "personal" if flow != "space" else "disposable"
    observations = []

    class ObservedStore(FailingStore):
        async def delete(self, key):
            observations.append(
                (
                    await seed.fetchval(
                        "SELECT count(*) FROM attachments WHERE object_key = $1", key
                    ),
                    await seed.fetchval(
                        "SELECT count(*) FROM spaces WHERE id = $1", target.id
                    ),
                    await seed.fetchval(
                        "SELECT count(*) FROM persons WHERE id = $1", person.id
                    ),
                )
            )
            await super().delete(key)

    store = ObservedStore({})
    monkeypatch.setattr(attachments, "S3ObjectStore", lambda: store)
    files = [
        await attachments.add_attachment(
            principal_for(person),
            alias,
            b"disposable bytes",
            "application/octet-stream",
            filename="confidential-filename.pdf",
            description="Disposable deletion fixture",
            store=store,
        )
        for _ in range(1 if flow == "single" else 2)
    ]
    keys = [file.object_key for file in files]
    store.failures[keys[0]] = failures
    _login(api, person)
    caplog.clear()

    if flow == "single":
        assert await attachments.delete_attachment(
            principal_for(person), alias, keys[0], store
        )
    else:
        response = await api.request(
            "DELETE" if flow == "space" else "POST",
            "/api/spaces/disposable" if flow == "space" else "/api/account/delete",
            headers={"X-Reef-Csrf": "1"},
            json={"confirmation": "disposable"}
            if flow == "space"
            else {"confirmation": "DELETE", "acknowledge_shared": True},
        )
        assert response.status_code == 200
        assert response.json()["deleted"] is True
        assert all(key not in response.text for key in keys)

    assert store.attempts[keys[0]] == 3
    assert all(store.attempts[key] == 1 for key in keys[1:])
    assert observations == [(0, int(flow == "single"), int(flow != "account"))] * len(
        store.calls
    )
    assert set(store.objects) == ({keys[0]} if failures >= 3 else set())
    if failures >= 3:
        assert_safe_logs(caplog, keys)
    else:
        assert not [r for r in caplog.records if r.name == attachments.__name__]
