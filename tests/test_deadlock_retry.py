"""Retry whole transactions after real deadlocks and explain exhausted retries."""

import asyncio
from uuid import UUID

import asyncpg
import httpx
import pytest
from conftest import Graph, SpanCapture, _login

from reef import audit, worker
from reef.access import Principal, arm
from reef.db import DB, TransactionBusy, after_commit, retry_deadlock, transaction_scope
from reef.jobs import REFRESH_ACTIVATION, ClaimedJob, claim, enqueue
from reef.models import Person, Space
from reef.web import routes_api


async def test_real_deadlock_retries_the_whole_transaction(
    graph: Graph, seed: asyncpg.Connection, captured: SpanCapture
) -> None:
    """Opposite row-lock order aborts one attempt, then both changes commit.

    :param graph: the data builder
    :param seed: the policy-free verification connection
    :param captured: the offline Logfire exporter
    """
    person = await graph.person("locks@example.test", "Owner")
    spaces = [await graph.shared_space(name, person) for name in ("one", "two")]
    principal = Principal(person_id=person.id, email=person.email)
    locked = [asyncio.Event(), asyncio.Event()]
    attempts = [0, 0]
    committed: list[int] = []

    async def change(index: int) -> None:
        """Take both locks in the opposite order from the other task.

        :param index: which task and first space
        """

        async def run() -> None:
            """Write both rows in a fresh transaction, synchronizing first attempts."""
            attempts[index] += 1
            async with transaction_scope():
                await arm(principal)
                after_commit(lambda: committed.append(index))
                await Space.raw(
                    "UPDATE spaces SET version = version + 1 WHERE id = {}",
                    spaces[index].id,
                )
                if attempts[index] == 1:
                    locked[index].set()
                    await locked[1 - index].wait()
                await Space.raw(
                    "UPDATE spaces SET version = version + 1 WHERE id = {}",
                    spaces[1 - index].id,
                )

        await retry_deadlock(run)

    async with asyncio.timeout(15):
        await asyncio.gather(change(0), change(1))
    assert sorted(attempts) == [1, 2]
    assert sorted(committed) == [0, 1]
    warnings = [
        span
        for span in captured.spans
        if span.attributes.get("logfire.msg") == "Retrying transaction after deadlock"
    ]
    assert len(warnings) == 1
    assert warnings[0].attributes["logfire.level_num"] == 13
    assert not warnings[0].events
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM spaces WHERE id = ANY($1::uuid[]) AND version = 2",
            [space.id for space in spaces],
        )
        == 2
    )


@pytest.mark.parametrize("failures", [1, 2])
@pytest.mark.parametrize(
    ("action", "method", "path", "payload"),
    [
        ("invite", "POST", "/api/spaces/team/invites", {"email": "new@example.test"}),
        ("remove_member", "DELETE", "/api/spaces/team/members/bob@x.com", None),
        ("leave_space", "POST", "/api/spaces/team/leave", None),
        (
            "delete_account_rows",
            "POST",
            "/api/account/delete",
            {"acknowledge_shared": True, "confirmation": "DELETE"},
        ),
    ],
)
async def test_http_retries_and_explains_a_second_deadlock(
    api: httpx.AsyncClient,
    world: tuple[Person, Person, Space],
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    method: str,
    path: str,
    payload: dict | None,
    failures: int,
) -> None:
    """Each route rolls back its work and audits only the committed attempt.

    :param api: the HTTP client
    :param world: the owner, member and shared space
    :param monkeypatch: the patch fixture
    :param action: the operation to interrupt
    :param method: the HTTP verb
    :param path: the HTTP route
    :param payload: the request body
    :param failures: how many attempts deadlock
    """
    original = getattr(routes_api, action)
    transactions: list[object] = []
    recorded: list[str] = []

    def record(event: str, actor: UUID, **fields: object) -> None:
        """Capture committed audit events.

        :param event: the action name
        :param actor: the acting person
        :param fields: the action's identifiers
        """
        recorded.append(event)

    async def interrupted(*args: object, **kwargs: object) -> object:
        """Abort after the action's writes to exercise rollback.

        :param args: the action's positional arguments
        :param kwargs: the action's keyword arguments
        :returns: the action result when this attempt succeeds
        """
        transactions.append(DB.current_transaction.get())
        result = await original(*args, **kwargs)
        if len(transactions) <= failures:
            raise asyncpg.DeadlockDetectedError("forced deadlock")
        return result

    monkeypatch.setattr(routes_api, action, interrupted)
    monkeypatch.setattr(audit, "record", record)
    _login(api, world[0])
    response = await api.request(
        method, path, headers={"X-Reef-Csrf": "1"}, json=payload
    )
    assert len(transactions) == 2
    assert transactions[0] is not transactions[1]
    if failures == 1:
        assert response.status_code == 200
        assert recorded
        assert len(recorded) == len(set(recorded))
    else:
        assert response.status_code == 409
        assert response.json() == {
            "error": "busy",
            "detail": "Reef was busy with another action. Please try again.",
        }
        assert recorded == []
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize("failures", [1, 2])
async def test_usage_refresh_retries_hold_work_and_completion(
    graph: Graph,
    seed: asyncpg.Connection,
    monkeypatch: pytest.MonkeyPatch,
    failures: int,
) -> None:
    """Usage refresh retries immediately before falling back to the job queue.

    :param graph: the data builder
    :param seed: the verification connection
    :param monkeypatch: the patch fixture
    :param failures: how many attempts deadlock
    """
    person = await graph.person("usage@example.test", "Reader")
    space = await graph.personal_space(person)
    principal = Principal(person_id=person.id, email=person.email)
    async with transaction_scope():
        await enqueue(principal, REFRESH_ACTIVATION)
    job = await claim("retry-test")
    assert job is not None
    original = worker.HANDLERS[REFRESH_ACTIVATION]
    transactions: list[object] = []

    async def refresh(principal: Principal, job: ClaimedJob) -> None:
        """Interrupt the refresh after a transactional marker write.

        :param principal: the job's authenticated person
        :param job: the claimed refresh job
        """
        transactions.append(DB.current_transaction.get())
        await original(principal, job)
        await Space.raw(
            "UPDATE spaces SET version = version + 1 WHERE id = {}", space.id
        )
        if len(transactions) <= failures:
            raise asyncpg.DeadlockDetectedError("forced deadlock")

    monkeypatch.setitem(worker.HANDLERS, REFRESH_ACTIVATION, refresh)
    assert await worker.run_job(job, "retry-test") == (
        "done" if failures == 1 else "retry"
    )
    assert len(transactions) == 2
    assert transactions[0] is not transactions[1]
    assert await seed.fetchval(
        "SELECT version FROM spaces WHERE id = $1", space.id
    ) == (1 if failures == 1 else 0)
    row = await seed.fetchrow("SELECT status, error FROM jobs WHERE id = $1", job.id)
    assert dict(row) == (
        {"status": "done", "error": None}
        if failures == 1
        else {"status": "queued", "error": "TransactionBusy"}
    )


@pytest.mark.parametrize("deadlock_first", [False, True])
async def test_other_errors_pass_through_unchanged(deadlock_first: bool) -> None:
    """An unrelated database error is neither retried nor translated.

    :param deadlock_first: whether the other error occurs on the retry
    """
    calls = 0
    error = asyncpg.UniqueViolationError("unrelated constraint")

    async def fail() -> None:
        """Raise the chosen database error."""
        nonlocal calls
        calls += 1
        if deadlock_first and calls == 1:
            raise asyncpg.DeadlockDetectedError("forced deadlock")
        raise error

    with pytest.raises(asyncpg.UniqueViolationError) as caught:
        await retry_deadlock(fail)
    assert caught.value is error
    assert calls == (2 if deadlock_first else 1)
    assert str(TransactionBusy()) == (
        "Reef was busy with another action. Please try again."
    )


@pytest.mark.parametrize("error_type", [ValueError, asyncpg.DeadlockDetectedError])
async def test_failed_callback_preserves_commit_and_runs_later_callbacks(
    graph: Graph,
    seed: asyncpg.Connection,
    captured: SpanCapture,
    error_type: type[Exception],
) -> None:
    """Callback errors cannot fail or retry an action that already committed.

    :param graph: the data builder
    :param seed: the policy-free verification connection
    :param captured: the offline Logfire exporter
    :param error_type: the error raised after commit
    """
    person = await graph.person("callbacks@example.test", "Owner")
    space = await graph.personal_space(person)
    principal = Principal(person_id=person.id, email=person.email)
    calls = 0
    completed: list[str] = []

    def fail() -> None:
        """Represent an audit callback whose message must remain private."""
        raise error_type("private callback detail")

    async def run() -> str:
        """Commit a change with a failing callback before a successful one.

        :returns: the committed action's result
        """
        nonlocal calls
        calls += 1
        async with transaction_scope():
            await arm(principal)
            await Space.raw(
                "UPDATE spaces SET version = version + 1 WHERE id = {}", space.id
            )
            after_commit(fail)
            after_commit(lambda: completed.append("later callback"))
        return "committed"

    assert await retry_deadlock(run) == "committed"
    assert calls == 1
    assert completed == ["later callback"]
    assert (
        await seed.fetchval("SELECT version FROM spaces WHERE id = $1", space.id) == 1
    )
    errors = [
        span
        for span in captured.spans
        if span.attributes.get("logfire.msg_template")
        == "After-commit callback failed ({error_type})"
    ]
    assert len(errors) == 1
    assert errors[0].attributes["logfire.msg"] == (
        f"After-commit callback failed ({error_type.__name__})"
    )
    assert errors[0].attributes["error_type"] == error_type.__name__
    assert errors[0].attributes["logfire.level_num"] == 17
    assert not errors[0].events
    assert "private callback detail" not in str(dict(errors[0].attributes))
