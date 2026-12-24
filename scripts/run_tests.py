"""Run pytest with one session lock on the database the suite rebuilds.

Every worktree using the same ``REEF_TEST_DATABASE_URL`` must wait for the
previous suite. Postgres advisory locks belong to the database, so another
TMPDIR, checkout, connection alias or login cannot create a separate lock.
Different databases do not contend; CI's own database remains independent.

A dedicated connection holds the lock for the whole run. Pytest runs in this
process, on the main thread: SIGKILL closes the connection and releases the
lock without leaving a test child running. A background event loop watches
that connection; losing it stops the process rather than continuing unlocked.
An unreachable database refuses to start tests after a five-second connection
timeout. Only the error class is printed, never connection credentials.

This is advisory: bare pytest and worktrees with the old file-lock runner do
not honour it. Those worktrees must update before running alongside this one.
"""

import asyncio
import os
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import Future
from contextlib import contextmanager, suppress

import asyncpg

from reef.config import get_settings

#: "REEFTEST": one session-level key, scoped by Postgres to the database.
LOCK_KEY = 0x5245454654455354
CONNECT_TIMEOUT = 5


class LockUnavailable(Exception):
    """The test database could not be locked; the message is an error class."""


def connection_lost(connection: asyncpg.Connection) -> None:
    """Stop the entire suite when its database lock is no longer held.

    :param connection: the unexpectedly closed lock connection
    """
    print("Lost the test database lock; stopping tests.", file=sys.stderr, flush=True)
    os._exit(1)


async def hold_lock(ready: Future[None]) -> None:
    """Keep a dedicated connection alive until the main thread cancels this task.

    :param ready: signals acquisition or a safe connection error
    """
    connection = None
    try:
        connection = await asyncpg.connect(
            get_settings().database.test_url, timeout=CONNECT_TIMEOUT
        )
        started = time.monotonic()
        if not await connection.fetchval("SELECT pg_try_advisory_lock($1)", LOCK_KEY):
            print(
                "Another worktree is running the suite against this test database; "
                "waiting for it to finish.",
                file=sys.stderr,
                flush=True,
            )
            await connection.execute("SELECT pg_advisory_lock($1)", LOCK_KEY)
            print(
                f"Waited {time.monotonic() - started:.0f}s; starting.",
                file=sys.stderr,
                flush=True,
            )
        connection.add_termination_listener(connection_lost)
        ready.set_result(None)
        await asyncio.Future()
    except Exception as error:  # noqa: BLE001 - never print a connection string
        if not ready.done():
            ready.set_exception(LockUnavailable(type(error).__name__))
    finally:
        if connection is not None:
            connection.remove_termination_listener(connection_lost)
            await connection.close(timeout=CONNECT_TIMEOUT)


def serve(loop: asyncio.AbstractEventLoop, task: asyncio.Task) -> None:
    """Run the lock connection's event loop without moving pytest off its thread.

    :param loop: the dedicated event loop
    :param task: the task that owns the connection
    """
    try:
        loop.run_until_complete(task)
    except asyncio.CancelledError:
        pass
    finally:
        loop.close()


@contextmanager
def database_lock() -> Iterator[None]:
    """Wait for the database and release its session lock when pytest finishes.

    :yields: after the database lock is held
    :raises LockUnavailable: the connection or acquisition failed
    """
    ready: Future[None] = Future()
    loop = asyncio.new_event_loop()
    task = loop.create_task(hold_lock(ready))
    thread = threading.Thread(target=serve, args=(loop, task), daemon=True)
    thread.start()
    try:
        ready.result()
        yield
    finally:
        # Acquisition may already have failed and closed its event loop.
        with suppress(RuntimeError):
            loop.call_soon_threadsafe(task.cancel)
        thread.join()


def main() -> int:
    """Run pytest in this process only while its database lock is held.

    :returns: pytest's exit code, or failure without starting tests
    """
    try:
        with database_lock():
            import pytest

            return int(pytest.main(sys.argv[1:]))
    except LockUnavailable as error:
        print(
            f"Cannot lock the test database ({error}); tests were not started.",
            file=sys.stderr,
            flush=True,
        )
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
