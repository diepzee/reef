"""Shared foreground admission, independent of content transactions and storage."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import UUID

from reef.access import Principal
from reef.config import get_settings
from reef.db import DB

logger = logging.getLogger(__name__)


class WorkloadLimited(Exception):
    """A budget will become available later; never automatically replay writes."""

    def __init__(self, retry_after: int):
        self.retry_after = max(1, retry_after)
        super().__init__(
            f"Reef is busy or your work allowance is used. Try again in {self.retry_after} seconds."
        )


class WorkloadUnavailable(Exception):
    """Accounting could not authorize work, so it must not start."""


@dataclass
class Operation:
    """One counted operation, shared by nested method/upload adapters."""

    principal: Principal
    id: UUID | None
    kind: str = "work"
    reserved: int | None = None
    finished: bool = False
    closing: bool = False
    owner: asyncio.Task | None = None
    users: dict[asyncio.Task, int] = field(default_factory=dict)
    connection: object = None


_current: ContextVar[Operation | None] = ContextVar("reef_workload", default=None)


def policy() -> dict:
    """Return only numeric server-owned limits, never identity or request input."""
    return get_settings().workload.model_dump(exclude={"enabled"})


async def _query(principal: Principal, query: str, *args, connection=None):
    """Commit accounting independently, even when content work later rolls back."""
    owned = connection is None
    pool = DB.pool
    try:
        async with asyncio.timeout(5):
            if owned:
                connection = (
                    await pool.acquire()
                    if pool is not None
                    else await DB.get_new_connection()
                )
            async with connection.transaction():
                await connection.execute("SET LOCAL statement_timeout='4s'")
                await connection.execute(
                    "SELECT set_config('app.person_id',$1,true)",
                    str(principal.person_id),
                )
                value = await connection.fetchval(query, *args)
                return json.loads(value) if isinstance(value, str) else value
    except Exception as error:  # noqa: BLE001
        logger.warning("workload accounting unavailable (%s)", type(error).__name__)
        raise WorkloadUnavailable(
            "Reef cannot check its work allowance. Try again shortly."
        ) from None
    finally:
        if owned and connection is not None:
            if pool is not None:
                await pool.release(connection)
            else:
                await connection.close()


def _check(result: dict) -> None:
    if result.get("retry_after"):
        raise WorkloadLimited(result["retry_after"])


def current() -> Operation | None:
    """Find the operation in local or FastMCP's originating HTTP scope."""
    # Stateful MCP sessions inherit initialize's ContextVars. Each RPC's
    # originating HTTP scope is authoritative, including a closed operation.
    try:
        from fastmcp.server.dependencies import get_http_request

        scope = get_http_request().scope
        if "reef_workload" in scope:
            return scope["reef_workload"]
    except RuntimeError:
        pass
    return _current.get()


@asynccontextmanager
async def operation(
    principal: Principal, *, kind: str = "work"
) -> AsyncIterator[Operation]:
    """Admit once, cancel by deadline, and release the lease on every exit."""
    existing = current()
    if existing is not None:
        if (
            existing.principal.person_id != principal.person_id
            or existing.finished
            or existing.closing
            or existing.kind != kind
        ):
            raise WorkloadUnavailable("The work session ended. Try again.")
        task = asyncio.current_task()
        borrowed = task is not existing.owner
        if borrowed:
            existing.users[task] = existing.users.get(task, 0) + 1
        try:
            yield existing
        finally:
            if borrowed:
                count = existing.users[task] - 1
                if count:
                    existing.users[task] = count
                else:
                    del existing.users[task]
        return
    if not get_settings().workload.enabled:
        yield Operation(principal, None)
        return
    # Hold a dedicated session lock while work can still run. Expired leases
    # cannot overlap a blocked event loop or cancellation-resistant library.
    connection = None
    try:
        async with asyncio.timeout(5):
            connection = await DB.get_new_connection()
        result = await _query(
            principal,
            "SELECT reef_workload_acquire($1::jsonb,$2)",
            json.dumps(policy()),
            kind,
            connection=connection,
        )
        _check(result)
    except BaseException as error:
        if connection is not None:
            await connection.close()
        if isinstance(error, Exception) and not isinstance(
            error, (WorkloadLimited, WorkloadUnavailable)
        ):
            raise WorkloadUnavailable(
                "Reef cannot check its work allowance. Try again shortly."
            ) from None
        raise
    op = Operation(
        principal,
        UUID(result["id"]) if result.get("limited") else None,
        kind,
        connection=connection,
        owner=asyncio.current_task(),
    )
    token = _current.set(op)
    try:
        if op.id is None:
            yield op
        else:
            try:
                async with asyncio.timeout(get_settings().workload.seconds):
                    yield op
            except TimeoutError:
                raise WorkloadUnavailable(
                    "This action took too long. Check its result before trying again."
                ) from None
    finally:
        op.closing = True
        _current.reset(token)

        async def release():
            # MCP dispatches tools in tasks outside the POST task. A dropped
            # stream must cancel and drain those users before releasing DB
            # admission; a ContextVar alone cannot establish that lifetime.
            tasks = list(op.users)
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            op.finished = True
            if op.id is not None:
                try:
                    await _query(
                        principal,
                        "SELECT reef_workload_finish($1)",
                        op.id,
                        connection=connection,
                    )
                except WorkloadUnavailable:
                    # No content details; a crash/unavailable DB expires the lease.
                    pass
            await connection.close()

        await asyncio.shield(release())


async def upload(principal: Principal, maximum: int) -> None:
    """Reserve raw bytes/upload concurrency before parsing or storage.

    Known-size finalization can reduce a conservative multipart reservation.
    Ambiguous errors retain that reservation: consumed ingress is not free.
    """
    op = current()
    if op is None or op.id is None:
        if get_settings().workload.enabled and op is None:
            raise WorkloadUnavailable("Upload requires a work session.")
        return
    if op.principal.person_id != principal.person_id or op.finished or op.closing:
        raise WorkloadUnavailable("The work session ended. Try again.")
    if op.reserved == maximum:
        return
    result = await _query(
        principal,
        "SELECT reef_workload_upload($1,$2,$3::jsonb)",
        op.id,
        maximum,
        json.dumps(policy()),
        connection=op.connection,
    )
    _check(result)
    op.reserved = maximum


async def purge() -> None:
    """Hourly worker cleanup also removes counters when no public user returns."""
    from reef.db import transaction_scope
    from reef.models import Space

    async with transaction_scope():
        await Space.raw("SELECT reef_workload_purge()")


async def run_thread(function, *args, **kwargs):
    """Drain foreground blocking work before its operation can release admission."""
    op = current()
    if op is None or op.id is None:
        return await asyncio.to_thread(function, *args, **kwargs)
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Cancelling to_thread only detaches its waiter. Do not let replacement
        # work start while the original thread still runs.
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:  # noqa: BLE001 — preserve the caller cancellation.
                break
        if not task.cancelled():
            task.exception()
        raise
