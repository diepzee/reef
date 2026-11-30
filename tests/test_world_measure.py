"""The world matrix isolates settings and refuses fallback measurements."""

import json
import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
import world_account
import world_measure

from reef.config import get_settings


@pytest.mark.parametrize("warn", [False, True])
async def test_matrix_restores_settings_and_stops_on_warnings(
    monkeypatch, capsys, warn
):
    """Each setting stands alone; a warning makes its numbers unusable."""
    settings = get_settings()
    before = (
        settings.search.priming,
        settings.search.spreading,
        settings.search.priming_lift,
        settings.search.spreading_lift,
        settings.reading.enabled,
    )
    questions = [{"session": [{"text": "private input"}]}]
    seen = []

    class Connection:
        """A connection stand-in for the read-only target selection."""

        @asynccontextmanager
        async def transaction(self, *, readonly):
            """Require a read-only selector transaction."""
            assert readonly
            yield

        async def close(self):
            """Release no real connection."""

    async def connect(*args):
        """Return a connection without touching a database."""
        return Connection()

    async def select(*args):
        """Return an opaque test principal."""
        return object()

    async def inspect(*args):
        """Report an isolated account."""
        return {"other_members": 0}

    async def status(*args):
        """Report a completely indexed world."""
        return {
            "ready": True,
            "embedding_enabled": True,
            "failed_jobs": 0,
            "engrams": 250,
            "files": 18,
        }

    async def pool():
        """Leave the test suite's real pool alone."""

    async def measure(principal, received):
        """Observe settings and optionally raise a content-bearing warning."""
        assert received is questions
        seen.append(
            (
                settings.search.priming,
                settings.search.spreading,
                settings.search.priming_lift,
                settings.search.spreading_lift,
            )
        )
        assert settings.reading.enabled
        if warn:
            logging.getLogger("reef.search").warning("private input")
        return {"asked": 1}

    monkeypatch.setattr(world_measure.asyncpg, "connect", connect)
    monkeypatch.setattr(world_account, "select_account", select)
    monkeypatch.setattr(world_account, "inspect_account", inspect)
    monkeypatch.setattr(world_account, "status", status)
    monkeypatch.setattr(
        world_measure,
        "DB",
        SimpleNamespace(start_connection_pool=pool, close_connection_pool=pool),
    )
    monkeypatch.setattr(world_measure.measure_recall, "measure", measure)
    if warn:
        with pytest.raises(world_account.Refused):
            await world_measure.run(questions, 2)
        assert len(seen) == 1
    else:
        await world_measure.run(questions, 2)
        assert len(seen) == 15  # warm-up and two rounds of seven settings
        assert seen[0] == seen[1] == seen[8] == (False, False, 0, 0)
        assert seen[2:8] == seen[9:15][::-1]
        assert all(not (priming and spreading) for priming, spreading, _, _ in seen)
    assert before == (
        settings.search.priming,
        settings.search.spreading,
        settings.search.priming_lift,
        settings.search.spreading_lift,
        settings.reading.enabled,
    )
    output = capsys.readouterr().out
    assert "private input" not in output
    rows = [json.loads(line) for line in output.splitlines()]
    assert rows[0]["warnings"] == int(warn)
