"""Codex 0.180 wrapper handling and served-schema capability discovery.

The fixture projects the recorded local Fleetboard conversation onto the
fields the reader consumes: 0.180's tool_call/exec wrapper and its separate
MCP call. IDs are shortened and the result reduced to made-up fixture data.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from events import parse_events
from score import score

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location(
    "conversations_run_180", ROOT / "scripts/conversations/run.py"
)
assert SPEC and SPEC.loader
run = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = run
SPEC.loader.exec_module(run)
FIXTURE = ROOT / "tests/conversations/sample-events-180.jsonl"


def verdict(session):
    """Score only tool provenance, independently of any scenario's wording."""
    scenario = {
        "id": "fixture",
        "tools_required": [],
        "tools_forbidden": [],
        "facts": [],
        "engrams": [],
        "after": [],
    }
    return score(
        scenario, session, {}, files=False, file_text=False, seconds=1, bearer=False
    ).verdict


def test_recorded_exec_wrapper_keeps_nested_reef_call():
    session = parse_events(FIXTURE.read_text().splitlines())
    assert session.other_tools == []
    assert [call.tool for call in session.tool_calls] == ["load_index"]
    assert session.tool_calls[0].ok
    assert "18 January 2027" in session.answer
    assert verdict(session) == "pass"


@pytest.mark.parametrize(
    "item",
    [
        {"type": "tool_call", "tool": "shell"},
        {"type": "tool_call", "tool": "web_search"},
        {"type": "tool_call", "tool": "other"},
        {"type": "tool_call", "tool": "EXEC"},
        {"type": "tool_call", "tool": "functions.exec"},
        {"type": "tool_call"},
        {"type": "command_execution", "tool": "exec"},
        {"type": "web_search", "tool": "exec"},
        {"type": "file_change", "tool": "exec"},
        {"type": "mcp_tool_call", "server": "other", "tool": "exec"},
    ],
)
def test_exec_wrapper_does_not_hide_other_tools(item):
    lines = FIXTURE.read_text().splitlines()
    lines.insert(
        -1, json.dumps({"type": "item.completed", "item": {"id": "extra", **item}})
    )
    session = parse_events(lines)
    assert session.other_tools
    assert verdict(session) == "invalid"


@pytest.mark.parametrize("enabled", [False, True])
async def test_parts_discovery_reads_real_served_schema(monkeypatch, enabled):
    """A fresh stdio server tests the actual feature-gated open signature."""
    monkeypatch.setenv("REEF_SEARCH_PARTS", str(enabled).lower())
    assert await run.server_has_parts(run.local_server("fixture-secret")) is enabled


async def test_verified_account_uses_capabilities_not_protocol_prose(monkeypatch):
    session = parse_events(FIXTURE.read_text().splitlines())
    monkeypatch.setattr(run, "play", lambda *args: session)
    discover = AsyncMock(return_value=True)
    monkeypatch.setattr(run, "server_has_parts", discover)
    server = run.local_server("fixture-secret")
    assert await run.check_account(server, "Lode Vanhecke")
    discover.assert_awaited_once_with(server)
    discover.reset_mock()
    with pytest.raises(run.AccountCheckFailed):
        await run.check_account(server, "Somebody else")
    discover.assert_not_awaited()


@pytest.mark.parametrize(
    "outline, expected",
    [(None, False), ({"type": "string"}, False), ({"type": "boolean"}, True)],
)
async def test_remote_schema_not_local_switch(monkeypatch, outline, expected):
    monkeypatch.setenv("REEF_SEARCH_PARTS", str(not expected).lower())
    monkeypatch.setattr(run, "cli_token", lambda: "fixture-access")
    properties = {} if outline is None else {"outline": outline}
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.list_tools.return_value = [
        SimpleNamespace(name="open", inputSchema={"properties": properties})
    ]
    seen = []

    def connect(endpoint, **kwargs):
        seen.append((endpoint, kwargs))
        return client

    monkeypatch.setattr(run, "Client", connect)
    assert await run.server_has_parts(run.PRODUCTION_SERVER) is expected
    assert seen == [(run.PRODUCTION_URL, {"auth": "fixture-access"})]


async def test_capability_failure_stops_instead_of_skipping(monkeypatch):
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.list_tools.side_effect = RuntimeError("private transport details")
    monkeypatch.setattr(run, "Client", lambda *args, **kwargs: client)
    with pytest.raises(run.RunError, match="tool capabilities") as error:
        await run.server_has_parts(run.local_server("fixture-secret"))
    assert "private transport details" not in str(error.value)
