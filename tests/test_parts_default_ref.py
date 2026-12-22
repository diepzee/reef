"""The obvious recall ref reads the offered part, with a named whole escape."""

import json
import os
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from reef import parts, protocol, search
from reef.config import get_settings
from reef.methods import find


async def passage(body, snippet="needle", path="manual.md"):
    """Shape a fictional hit through search and the public recall boundary."""
    identifier, space = uuid4(), uuid4()
    [hit] = await search._payloads(
        [
            {
                "id": identifier,
                "space_id": space,
                "kind": "page",
                "path": path,
                "title": "Manual",
                "snippet": snippet,
            }
        ],
        {space: "personal"},
        True,
        {},
        [{"id": identifier, "title": "Manual", "description": "", "body": body}],
        query=snippet,
    )
    return find._passage(hit, None, "now")


async def test_copying_ref_reads_part_and_whole_ref_reads_whole(monkeypatch):
    monkeypatch.setattr(get_settings().search, "parts", True)
    body = "# Manual\n\n" + "needle text. " * 2000
    item = await passage(body)
    assert "#part=" in item["ref"]
    assert item["whole_ref"] == "personal/manual.md"
    assert "read_more" not in item

    async def source(*args, **kwargs):
        return {"kind": "engram", "body": body, "version": 1, "tags": []}

    monkeypatch.setattr(find, "_read_engram", source)
    opened = await find._open_one(None, item["ref"], None, None)
    assert len(opened["body"]) <= parts.BODY_CHARS
    assert opened["body"] in body and "needle" in opened["body"]
    assert "version" not in opened
    whole = await find._open_one(None, item["whole_ref"], None, None)
    assert whole["body"] == body and whole["version"] == 1


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("size", [6000, 6001])
async def test_default_ref_respects_switch_and_length(monkeypatch, enabled, size):
    monkeypatch.setattr(get_settings().search, "parts", enabled)
    item = await passage(("needle text. " * 600)[:size])
    bounded = enabled and size > 6000
    assert ("#part=" in item["ref"]) is bounded
    assert ("whole_ref" in item) is bounded
    assert ("read_more" in item) is not bounded
    if not bounded:
        assert item["ref"] == "personal/manual.md"
        assert item["read_more"] == {
            "tool": "open",
            "arguments": {"refs": [item["ref"]]},
        }


async def test_short_complete_passage_does_not_add_whole_ref(monkeypatch):
    monkeypatch.setattr(get_settings().search, "parts", True)
    item = await passage("needle text.")
    assert not item["passage_is_partial"]
    assert not {"read_more", "whole_ref"} & item.keys()


def test_off_partial_result_keeps_exact_serialized_shape(monkeypatch):
    monkeypatch.setattr(get_settings().search, "parts", False)
    hit = {
        "kind": "page",
        "space": "personal",
        "path": "manual.md",
        "title": "Manual",
        "passage": "A literal passage.",
        "engram_chars": 24000,
        "passage_is_partial": True,
    }
    expected = {
        "kind": "engram",
        "space": "personal",
        "engram": "manual.md",
        "title": "Manual",
        "passage": "A literal passage.",
        "author": None,
        "updated_at": "now",
        "ref": "personal/manual.md",
        "engram_chars": 24000,
        "passage_is_partial": True,
        "read_more": {"tool": "open", "arguments": {"refs": ["personal/manual.md"]}},
    }
    assert (
        json.dumps(find._passage(hit, None, "now")).encode()
        == json.dumps(expected).encode()
    )


async def test_parts_protocol_replaces_old_read_more_instruction(monkeypatch):
    monkeypatch.setattr(get_settings().search, "parts", True)
    monkeypatch.setattr(protocol, "get_engram", AsyncMock(return_value=None))
    text = await protocol.build_instructions(None)
    assert "whole_ref" in text
    assert "Use the supplied `read_more` open call" not in text


@pytest.mark.skipif(
    not os.environ.get("REEF_PART_REF_COST"), reason="Opt-in fictional measurement"
)
async def test_measure_fictional_character_cost(monkeypatch):
    from parts_fixtures import scenarios

    monkeypatch.setattr(protocol, "get_engram", AsyncMock(return_value=None))
    output = {}
    for enabled in (False, True):
        monkeypatch.setattr(get_settings().search, "parts", enabled)
        text = await protocol.build_instructions(None)
        lengths = []
        for scenario in scenarios():
            body = scenario["engrams"][0]["body"]
            item = await passage(body, scenario["evidence"][0]["text"])
            lengths.append(len(json.dumps([item], ensure_ascii=False)))
        output["on" if enabled else "off"] = {
            "protocol_chars": len(text),
            "load_index_protocol_json_chars": len(
                json.dumps({"operating_protocol": text}, ensure_ascii=False)
            ),
            "recall_result_chars": lengths,
            "recall_total_chars": sum(lengths),
        }
    Path(os.environ["REEF_PART_REF_COST"]).write_text(
        json.dumps(output, indent=2) + "\n"
    )
