"""Database engine and the transaction scope that RLS depends on.

Piccolo queries are ambient: a table is bound to an engine, and a query
carries no session object. That changes the shape of this project's safety
argument compared to the SQLAlchemy original, in one way that matters and
one that does not.

**Does not matter:** there is no session to thread through call signatures,
so the "one accessor, no raw queries" convention loses its most visible
enforcement point. That convention was never the real boundary -- RLS is.

**Does matter, and improves things:** because the principal is bound with
``set_config(..., is_local=true)`` inside a transaction, a query issued
*outside* :func:`transaction_scope` runs on an unarmed connection, and an
unarmed connection reads ``app.person_id`` as empty. ``reef.rls``'s policies
fold that to NULL, so the query returns **no rows**. Forgetting to arm
therefore fails closed -- the failure mode is a missing answer, never a
leaked one.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar

import logfire
from asyncpg import CheckViolationError, DeadlockDetectedError
from piccolo.engine.postgres import PostgresEngine

from reef.config import get_settings

DB = PostgresEngine(config={"dsn": get_settings().dsn})

_commit_callbacks: ContextVar[list[Callable[[], None]] | None] = ContextVar(
    "reef_commit_callbacks", default=None
)


class StorageLimitExceeded(Exception):
    """The space owner's allowance cannot accommodate this addition."""

    def __init__(self) -> None:
        super().__init__(
            "The account that owns this space has no room for this addition. "
            "Free some storage, then try again. Existing content is still available."
        )


class TransactionBusy(Exception):
    """Two transaction attempts deadlocked; the caller can try again."""

    def __init__(self) -> None:
        """Keep the retry advice free of database details."""
        super().__init__("Reef was busy with another action. Please try again.")


async def retry_deadlock[T](operation: Callable[[], Awaitable[T]]) -> T:
    """Retry a complete transaction once, only for SQLSTATE 40P01.

    The operation must open and close its own transaction on each call, so
    rollback finishes before the retry starts. Keep external side effects
    outside it or defer them until commit.

    :param operation: the complete transaction to attempt
    :returns: the committed operation's result
    :raises TransactionBusy: if the retry also deadlocks
    """
    try:
        return await operation()
    except DeadlockDetectedError:
        logfire.warning("Retrying transaction after deadlock")
    try:
        return await operation()
    except DeadlockDetectedError:
        raise TransactionBusy from None


def after_commit(callback: Callable[[], None]) -> None:
    """Run a callback only after the enclosing transaction scope commits.

    :param callback: the action to defer
    :raises RuntimeError: if no transaction scope owns the current transaction
    """
    callbacks = _commit_callbacks.get()
    if callbacks is None:
        raise RuntimeError("after_commit requires an enclosing transaction_scope")
    callbacks.append(callback)


@asynccontextmanager
async def transaction_scope() -> AsyncIterator[None]:
    """Open a transaction pinned to one pooled connection.

    Every content query for a request must run inside this scope: it is what
    guarantees the ``set_config`` that arms RLS and the queries it protects
    share a connection. Piccolo commits on clean exit and rolls back if the
    body raises. Deferred audit entries run after that commit; nested scopes
    share the outer queue and never flush it early. A failed callback is
    logged without changing the committed result or skipping later callbacks.

    :returns: an async context manager over the transaction
    """
    if DB.current_transaction.get() is not None:
        try:
            async with DB.transaction():
                yield
        except CheckViolationError as error:
            if error.constraint_name == "reef_storage_limit":
                raise StorageLimitExceeded from None
            raise
        return

    callbacks: list[Callable[[], None]] = []
    token = _commit_callbacks.set(callbacks)
    try:
        async with DB.transaction() as transaction:
            yield
    except CheckViolationError as error:
        if error.constraint_name == "reef_storage_limit":
            raise StorageLimitExceeded from None
        raise
    finally:
        _commit_callbacks.reset(token)
    # Piccolo also permits an explicit rollback followed by a clean exit.
    if transaction._committed:
        for callback in callbacks:
            try:
                callback()
            except Exception as error:  # noqa: BLE001
                # The commit is final; neither the action nor its remaining
                # callbacks may fail because an audit entry could not be sent.
                logfire.error(
                    "After-commit callback failed ({error_type})",
                    error_type=type(error).__name__,
                )


async def run_ddl_atomically(statements: list[str]) -> None:
    """Execute DDL on one connection, inside one transaction.

    Every statement or none. ``PostgresEngine._run_in_new_connection`` opens
    and closes a fresh connection per statement, so a sequence run through it
    commits piecemeal -- and a failure part-way through a policy migration
    can leave a table with row security *enabled* and no policy on it, which
    denies every row to everyone. On a branch that auto-deploys, that is an
    outage that persists until an operator repairs it by hand.

    PostgreSQL supports transactional DDL, so the whole set rolls back
    cleanly on any error.

    :param statements: SQL to execute in order
    """
    connection = await DB.get_new_connection()
    try:
        async with connection.transaction():
            for statement in statements:
                await connection.execute(statement)
    finally:
        await connection.close()
