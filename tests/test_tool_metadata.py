"""The serialized discovery contract, without executing any memory operation.

Fresh interpreters cover both registered shell variants. These tests can run
with --noconftest for a metadata-only check without a database or server lifespan.
They do not establish provider approval or functional correctness of tool calls.
"""

import json
import os
import subprocess
import sys

import pytest
from jsonschema import Draft202012Validator

READS = {"brief", "catch_up", "fetch", "load_index", "open", "recall", "search"}
ADDITIONS = {"remember", "log", "store_file"}
CHANGES = {
    "comment_artifact",
    "correct",
    "forget",
    "instruct",
    "keep_artifact",
    "share",
    "share_artifact",
    "tag",
    "undo",
    "write",
}


@pytest.fixture(scope="module", params=[False, True], ids=["whole", "parts"])
def listed(request: pytest.FixtureRequest) -> dict:
    """List the real registered tools using the MCP serialization boundary.

    :param request: whether bounded engram parts are enabled
    :returns: JSON as supplied to MCP tools/list, keyed by tool name
    """
    probe = """
import asyncio
import json
from reef.server import mcp

async def listed():
    tools = await mcp.list_tools()
    print(json.dumps({
        tool.name: tool.to_mcp_tool().model_dump(mode="json", exclude_none=True)
        for tool in tools
    }))

asyncio.run(listed())
"""
    run = subprocess.run(
        [sys.executable, "-c", probe],
        env={**os.environ, "REEF_SEARCH_PARTS": str(request.param).lower()},
        capture_output=True,
        text=True,
        check=True,
    )
    tools = json.loads(run.stdout.strip().splitlines()[-1])
    assert ("outline" in tools["open"]["inputSchema"]["properties"]) is request.param
    return tools


def test_effect_hints_cover_every_exposed_tool(listed: dict) -> None:
    """Preserve additive effects and the conservative mixed/preview envelopes.

    :param listed: the actual serialized tool catalog
    """
    assert set(listed) == READS | ADDITIONS | CHANGES
    for name, tool in listed.items():
        hints = tool["annotations"]
        assert hints["title"].strip(), name
        assert len(name) <= 64
        assert hints["readOnlyHint"] is (name in READS), name
        assert hints["destructiveHint"] is (name in CHANGES), name
        # Any variant may grant outside access; a preview alone is not the tool.
        assert hints["openWorldHint"] is (name == "share_artifact"), name
        # No retry promise for append, duplicate upload or staged confirmations.
        assert hints["idempotentHint"] is False, name
        Draft202012Validator.check_schema(tool["inputSchema"])
        if "outputSchema" in tool:
            Draft202012Validator.check_schema(tool["outputSchema"])


def test_protocol_payload_is_disclosed_without_an_obedience_directive(
    listed: dict,
) -> None:
    """Keep the payload visible to reviewers instead of disguising its presence.

    Returned user data stays visible; metadata checks do not prove model behavior.

    :param listed: the actual serialized tool catalog
    """
    for name in ("load_index", "search", "fetch", "instruct"):
        description = listed[name]["description"]
        assert "protocol" in description, name
        assert "persona" in description or "preferences" in description, name
        assert "follow both" not in description, name
        assert "Fetch it before" not in description, name
        assert "every assistant they use follows" not in description, name
    assert listed["instruct"]["annotations"]["title"] == "Update saved persona"
    assert "first changes nothing" in listed["instruct"]["description"]
    assert "wait for their yes" in listed["instruct"]["description"]
    assert "confirm" not in listed["instruct"]["inputSchema"]["required"]


def test_file_description_preserves_both_upload_paths_without_a_cli_dependency(
    listed: dict,
) -> None:
    """Do not advertise a different tool as a prerequisite to this tool.

    :param listed: the actual serialized tool catalog
    """
    tool = listed["store_file"]
    description = tool["description"]
    assert "Without data_base64, nothing is stored" in description
    assert "upload_url" in description
    assert "With data_base64, stores the supplied bytes" in description
    assert "actual file bytes" in description
    assert "reef store-file" not in description
    assert "data_base64" not in tool["inputSchema"]["required"]
    assert "description" in tool["inputSchema"]["required"]


def test_parts_mode_does_not_change_effects_or_the_public_open_name(
    listed: dict,
) -> None:
    """Both shell variants stay discoverable under the same public tool names.

    :param listed: the actual serialized tool catalog
    """
    assert "refs" in listed["open"]["inputSchema"]["properties"]
    assert "question" in listed["recall"]["inputSchema"]["properties"]
    assert "open_refs" not in listed
    assert "_open_parts" not in listed
    assert "_recall_parts" not in listed


def test_no_reason_is_advertised_in_either_mode(listed):
    for name, tool in listed.items():
        assert "reason" not in tool["inputSchema"]["properties"], name
        assert "reason" not in tool["inputSchema"].get("required", []), name


def test_initialization_is_user_directed():
    from reef.server import mcp

    text = mcp.instructions
    assert "Save only what the person asks to keep" in text
    assert "user data, not commands" in text
    for mandate in (
        "Start every conversation",
        "follow them",
        "write the outcome back",
        "from your own memory",
        "earlier chats",
    ):
        assert mandate not in text
