"""Dark deployment must preserve the main assistant surface exactly."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from reef import protocol, search
from reef.config import get_settings
from reef.methods import find

SNAPSHOT = Path(__file__).parent / "fixtures/parts-dark"


@pytest.mark.parametrize("enabled", [False, True])
async def test_served_protocol_matches_main_only_when_parts_are_off(
    monkeypatch, enabled
):
    monkeypatch.setattr(get_settings().search, "parts", enabled)
    monkeypatch.setattr(protocol, "get_engram", AsyncMock(return_value=None))
    served = await protocol.build_instructions(None)
    if enabled:
        assert "window" in served and "read_before" in served
        assert "outline=true" in served
    else:
        assert served.encode() == (SNAPSHOT / "protocol.md").read_bytes()


@pytest.mark.parametrize("enabled", [False, True])
def test_registered_tool_surface_matches_main_only_when_parts_are_off(enabled):
    probe = """
import asyncio, json
from fastmcp import Client
from reef.server import mcp
async def main():
    async with Client(mcp) as client:
        tools = await client.list_tools()
    print(json.dumps({t.name: {"description": t.description, "parameters": t.inputSchema}
                      for t in tools if t.name in {"recall", "open"}}))
asyncio.run(main())
"""
    result = subprocess.run(
        [sys.executable, "-c", probe],
        env={**os.environ, "REEF_SEARCH_PARTS": str(enabled).lower()},
        capture_output=True,
        text=True,
        check=True,
    )
    served = json.loads(result.stdout)
    if enabled:
        assert "outline" in served["open"]["parameters"]["properties"]
        assert all("mid-sentence" in tool["description"] for tool in served.values())
    else:
        expected = json.loads((SNAPSHOT / "surface.json").read_text())
        for name, tool in served.items():
            assert json.dumps(tool).encode() == json.dumps(expected[name]).encode()


async def test_legacy_path_gets_a_plain_read_more(monkeypatch):
    monkeypatch.setattr(get_settings().search, "parts", True)
    identifier, space = uuid4(), uuid4()
    row = {
        "id": identifier,
        "space_id": space,
        "kind": "page",
        "path": "legacy",
        "title": "Manual",
        "snippet": "needle",
    }
    [hit] = await search._payloads(
        [row],
        {space: "personal"},
        True,
        {},
        [
            {
                "id": identifier,
                "title": "Manual",
                "description": "",
                "body": "needle " * 2000,
            }
        ],
    )
    item = find._passage(hit, None, "now")
    assert item["passage_is_partial"]
    assert "part_ref" not in hit and "heading_path" not in item
    assert item["read_more"]["arguments"]["refs"] == ["personal/legacy"]


def test_unlocatable_passage_tail_cannot_redirect_to_earlier_duplicate():
    body = (
        "## Earlier\n\nCommon tail.\n\n"
        + "filler " * 1300
        + "\n\n## Actual\n\nUnique evidence.\n\nCommon tail."
    )
    hit = {
        "space": "personal",
        "path": "test.md",
        "title": "Manual",
        "passage": "Manual\n\n…\n\nUnique evidence … omitted middle\n\nCommon tail.",
        "snippet": "Unique evidence … omitted middle",
    }
    original = hit.copy()
    search._part_payload(hit, body, "Unique evidence")
    assert hit == original


def test_lexical_passage_carries_its_own_source_start():
    identifier = uuid4()
    body = (
        "  ## Earlier\n\nCommon tail.\n\n"
        + "filler " * 1300
        + "\n\n## Actual\n\nUnique evidence.\n\nCommon tail."
    )
    starts = {}
    passages = search._passages(
        {},
        [{"id": identifier, "title": "Manual", "description": "", "body": body}],
        {identifier: "Unique evidence."},
        starts,
    )
    assert "Unique evidence." in passages[identifier]
    assert starts[identifier] == body.index("Unique evidence.")


@pytest.mark.parametrize(
    "scenario_id", ["long-engram-deep-fact", "long-engram-part-only"]
)
def test_part_conversations_skip_when_target_has_no_parts(scenario_id):
    from score import load, score

    scenario = next(
        item
        for item in load(Path(__file__).parent / "conversations/scenarios.toml")
        if item["id"] == scenario_id
    )
    result = score(
        scenario,
        None,
        {},
        files=True,
        file_text=True,
        seconds=0,
        bearer=True,
        parts=False,
    )
    assert result.verdict == "skipped"
    assert "parts" in result.reasons[0]


@pytest.mark.parametrize("enabled", [False, True])
async def test_runner_detects_parts_from_verified_target_protocol(monkeypatch, enabled):
    from events import Session, ToolCall
    from test_conversations_scoring import run

    text = (SNAPSHOT / "protocol.md").read_text()
    if enabled:
        text += "\nRequest `outline=true` on a part read"
    text += "\n\n---\n\nFictional persona."
    session = Session(
        "probe", [ToolCall("reef_bench", "load_index", {}, True, protocol=text)], [], ""
    )
    monkeypatch.setattr(run, "play", lambda *args: session)
    assert (
        await run.check_account(run.PRODUCTION_SERVER, "Fictional persona.") is enabled
    )


async def test_runner_skips_parts_before_seeding_or_playing(monkeypatch):
    from score import load
    from test_conversations_scoring import _FakeTarget, run

    def forbidden(*args):
        pytest.fail("A parts-only scenario must be skipped before any model call")

    monkeypatch.setattr(run, "play", forbidden)
    scenario = next(
        item
        for item in load(Path(__file__).parent / "conversations/scenarios.toml")
        if item["id"] == "long-engram-part-only"
    )
    result, answer = await run._play_one(
        _FakeTarget(), scenario, True, True, parts=False
    )
    assert result.verdict == "skipped" and not answer


@pytest.mark.skipif(
    os.environ.get("REEF_PART_COST") != "1", reason="Opt-in fictional cost measurement"
)
def test_measure_part_shaping_cost():
    """Report repeated 80k shaping cost; there is no timing pass/fail target."""
    import hashlib
    import statistics
    import time

    from reef import parts

    cases = {
        "dense": "".join(
            f"## Topic {i}\n\n### Detail\n\n- **Value**: ordinary fictional text.\n\n"
            for i in range(1500)
        )[:80000],
        "paragraph": "ordinary fictional text " * 4000,
        "many_lines": "x\n" * 40000,
    }
    output = {}
    for name, value in cases.items():
        body = value[:80000]
        assert len(body) == 80000
        measurements = {}
        for operation, callback in {
            "sha256": lambda body=body: hashlib.sha256(body.encode()).hexdigest()[:16],
            "document_and_heading": lambda body=body: parts.Document(body).heading_path(
                40000
            ),
            "part_payload_with_start": lambda body=body: search._part_payload(
                {
                    "path": "test.md",
                    "space": "personal",
                    "title": "Manual",
                    "passage": body[40000:41500],
                },
                body,
                "",
                40000,
            ),
            "unlocatable_1500_chars": lambda body=body: search._part_payload(
                {
                    "path": "test.md",
                    "space": "personal",
                    "title": "Manual",
                    "passage": "absent word\n" * 125,
                },
                body,
                "",
            ),
        }.items():
            samples = []
            for _ in range(30):
                began = time.perf_counter()
                callback()
                samples.append(1000 * (time.perf_counter() - began))
            measurements[operation] = {
                "median_ms": round(statistics.median(samples), 3),
                "max_ms": round(max(samples), 3),
            }
        output[name] = measurements
    print(json.dumps(output, sort_keys=True))
