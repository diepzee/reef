"""The suite lock follows the database, not the worktree or temp directory."""

import asyncio
import os
import signal
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import asyncpg
import pytest
from conftest import seed_dsn

from reef.config import get_settings

RUNNER = Path(__file__).parents[1] / "scripts" / "run_tests.py"
SHIM = '''import os
import sys
import time
from pathlib import Path


def main(args):
    """Stand in for pytest without touching a schema."""
    Path(os.environ["RUNNER_STARTED"]).write_text(str(os.getpid()))
    if args == ["hold"]:
        while True:
            time.sleep(1)
    return int(args[0]) if args else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
'''


def database_url(url: str, name: str) -> str:
    """Point a test connection at a disposable database.

    :param url: a configured test connection
    :param name: the test-owned database name
    :returns: the same connection settings with a different database
    """
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path="/" + name))


@pytest.fixture
async def databases():
    """Create two empty databases solely for testing the runner lock.

    :yields: two ordinary test-role connection strings
    """
    names = ["reef_runner_lock_" + uuid4().hex for _ in range(2)]
    admin = await asyncpg.connect(seed_dsn())
    created = []
    try:
        for name in names:
            await admin.execute(f'CREATE DATABASE "{name}" OWNER reef')
            created.append(name)
        yield [database_url(get_settings().database.test_url, name) for name in names]
    finally:
        for name in created:
            await admin.execute(f'DROP DATABASE "{name}"')
        await admin.close()


@pytest.fixture
async def runners(tmp_path):
    """Start real runner processes with a harmless pytest stand-in.

    :param tmp_path: a directory unique to this test
    :yields: a function that starts one runner and its marker
    """
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "pytest.py").write_text(SHIM)
    processes = []

    async def start(url, mode="0", *, ci=False):
        """Give each runner its own temp directory and return its process/marker.

        :param url: the disposable database to lock
        :param mode: stand-in arguments, either hold or an exit code
        :param ci: whether to set the CI environment flag
        :returns: the process and the marker written when pytest starts
        """
        slot = tmp_path / str(len(processes))
        slot.mkdir()
        marker = slot / "started"
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(RUNNER),
            mode,
            env={
                **os.environ,
                "REEF_TEST_DATABASE_URL": url,
                "TMPDIR": str(slot),
                "PYTHONPATH": str(shim),
                "RUNNER_STARTED": str(marker),
                **({"CI": "true"} if ci else {}),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        processes.append(process)
        return process, marker

    try:
        yield start
    finally:
        for process in processes:
            if process.returncode is None:
                process.kill()
        # The old runner used a child: collect only stand-ins this test owns.
        for marker in tmp_path.glob("*/started"):
            pid = int(marker.read_text())
            if pid not in {p.pid for p in processes}:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        for process in processes:
            await process.wait()


async def started(marker):
    """Wait a bounded time for a runner to enter the test process.

    :param marker: the stand-in's start marker
    """
    async with asyncio.timeout(10):
        while not marker.exists():
            await asyncio.sleep(0.02)


async def test_different_tmpdirs_wait_and_sigkill_releases(databases, runners):
    """The second shell waits, then starts after SIGKILL of the first suite."""
    first, one = await runners(databases[0], "hold")
    await started(one)
    second, two = await runners(databases[0], "7")
    waiting = await asyncio.wait_for(second.stderr.readline(), 10)
    assert b"waiting for it to finish" in waiting
    assert not two.exists()
    assert int(one.read_text()) == first.pid
    first.kill()
    assert await first.wait() == -signal.SIGKILL
    stdout, stderr = await asyncio.wait_for(second.communicate(), 10)
    assert second.returncode == 7
    assert two.exists() and int(two.read_text()) == second.pid
    assert b"Waited " in stderr and b"s; starting." in stderr
    assert not stdout


async def test_different_databases_do_not_wait_and_ci_keeps_exit_code(
    databases, runners
):
    """Separate databases, including CI's own database, do not contend."""
    first, one = await runners(databases[0], "hold")
    await started(one)
    second, two = await runners(databases[1], "4", ci=True)
    _, stderr = await asyncio.wait_for(second.communicate(), 10)
    assert second.returncode == 4 and two.exists()
    assert b"waiting" not in stderr
    assert first.returncode is None


async def test_unreachable_postgres_refuses_to_start(runners):
    """A failed connection exits safely instead of running tests without a lock."""
    process, marker = await runners(
        "postgresql://unused:SECRET@127.0.0.1:1/reef_unreachable"
    )
    _, stderr = await asyncio.wait_for(process.communicate(), 10)
    assert process.returncode == 1 and not marker.exists()
    assert b"Cannot lock the test database" in stderr
    assert b"SECRET" not in stderr and b"postgresql://" not in stderr


async def test_lost_database_connection_stops_the_running_suite(databases, runners):
    """The runner cannot continue after its lock connection disappears."""
    process, marker = await runners(databases[0], "hold")
    await started(marker)
    admin = await asyncpg.connect(seed_dsn())
    try:
        name = urlsplit(databases[0]).path.lstrip("/")
        pid = await admin.fetchval(
            "SELECT pid FROM pg_stat_activity WHERE datname=$1", name
        )
        assert pid is not None
        assert await admin.fetchval("SELECT pg_terminate_backend($1)", pid)
        _, stderr = await asyncio.wait_for(process.communicate(), 10)
        assert process.returncode == 1
        assert b"Lost the test database lock; stopping tests." in stderr
    finally:
        await admin.close()


async def test_interrupting_a_waiter_closes_its_connection(databases, runners):
    """Ctrl-C while waiting exits promptly without releasing the other suite's lock."""
    first, marker = await runners(databases[0], "hold")
    await started(marker)
    second, skipped = await runners(databases[0])
    assert b"waiting" in await asyncio.wait_for(second.stderr.readline(), 10)
    second.send_signal(signal.SIGINT)
    _, stderr = await asyncio.wait_for(second.communicate(), 10)
    assert second.returncode == 130 and not skipped.exists()
    assert b"Traceback" not in stderr
    third, next_marker = await runners(databases[0])
    assert b"waiting" in await asyncio.wait_for(third.stderr.readline(), 10)
    assert not next_marker.exists()
    first.kill()
    await first.wait()
    await asyncio.wait_for(third.communicate(), 10)
    assert third.returncode == 0 and next_marker.exists()


async def test_unresponsive_postgres_has_a_connection_deadline(runners):
    """A listening socket that never answers cannot hold startup forever."""

    async def silent(reader, writer):
        """Accept only this test's connection and send no PostgreSQL handshake.

        :param reader: the incoming socket stream
        :param writer: the outgoing socket stream
        """
        try:
            await reader.read()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        process, marker = await runners(
            f"postgresql://unused@127.0.0.1:{port}/reef_timeout"
        )
        _, stderr = await asyncio.wait_for(process.communicate(), 8)
    assert process.returncode == 1 and not marker.exists()
    assert b"TimeoutError" in stderr
