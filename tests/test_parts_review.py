"""Regressions from the independent part-read review."""

import json
import re
import threading
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import caller_for, save_as

from reef import parts
from reef.methods import find
from reef.search import _payloads

pytestmark = pytest.mark.usefixtures("parts_enabled")


async def test_completeness_contract_rejects_missing_part_refs(monkeypatch):
    """The acceptance test must fail if long hits silently revert to whole refs."""
    from test_recall_completeness import (
        test_long_payload_marks_omitted_text_and_exact_open,
    )

    from reef import search

    monkeypatch.setattr(search, "_part_payload", lambda *_: None)
    with pytest.raises(AssertionError):
        await test_long_payload_marks_omitted_text_and_exact_open(20000)


def test_deep_fact_scenario_requires_an_autonomous_part_read():
    """The deep-fact case cannot pass solely on recall or an explicit open request."""
    scenarios = tomllib.loads(
        (Path(__file__).parent / "conversations/scenarios.toml").read_text()
    )["scenario"]
    scenario = next(item for item in scenarios if item["id"] == "long-engram-deep-fact")
    assert "open" in scenario["tools_required"]
    assert any(item.get("part_first") for item in scenario["tools_on_refs"])
    assert "open" not in " ".join(scenario["messages"]).casefold()


def test_compact_part_and_opt_in_capped_outline():
    """Dense heading trees must not dominate every part read."""
    body = "".join(f"## Chapter {i}\n" + "### Detail\nText.\n" * 4 for i in range(80))
    document = parts.Document(body)
    ref = document.ref("personal/test.md", 0, 1000)
    assert re.fullmatch(r"personal/test.md#part=1:[a-f0-9]{16}:0-1000", ref)
    part = parts.parse(ref.split("#")[1])
    result = document.read("personal/test.md", part)
    assert (
        not {"outline", "range", "body_range", "context_chars", "whole_ref", "blocks"}
        & result.keys()
    )
    outlined = document.read("personal/test.md", part, outline=True)
    assert len(outlined["outline"]) <= 32
    assert len(json.dumps(outlined["outline"])) <= 4096
    assert all(item["level"] == 2 and "ref" in item for item in outlined["outline"])


@pytest.mark.parametrize("repeated", [False, True])
async def test_selected_piece_retains_its_own_start(repeated):
    """Merged labels and duplicate tails cannot redirect a semantic hit."""
    tail = "Repeated short tail. " * 5
    prefix = (
        "## Before\n\n" + "Before text. " * 100 + "B\n\n" + tail + "\n\n"
        if repeated
        else ""
    )
    body = prefix + "## A\n\n" + "Matched subject in A. " * 40 + "\n\n## B\n\n" + tail
    body += "\n\n## Later\n\n" + "Filler paragraph. " * 1000
    identifier, space = uuid4(), uuid4()
    row = {
        "id": identifier,
        "space_id": space,
        "kind": "page",
        "path": "test.md",
        "title": "Test",
        "snippet": "Matched subject",
    }
    [hit] = await _payloads(
        [row],
        {space: "personal"},
        True,
        {identifier: "a"},
        [{"id": identifier, "title": "Test", "description": "", "body": body}],
    )
    assert "Matched subject in A." in hit["passage"]
    assert hit["passage"].startswith("Test\n")
    assert hit["heading_path"] == ["A"]
    public = find._passage(hit, None, "now")
    assert public["heading_path"] == ["A"]


@pytest.mark.parametrize("historical", [False, True])
async def test_part_has_no_edit_token_or_unused_fields(household, historical):
    """Only a whole current read supplies write's version token."""
    caller = caller_for(household["wouter"])
    body = "Text. " * 1500
    await save_as(caller, "personal", "test.md", body)
    ref = parts.Document(body).ref("personal/test.md", 0, 1000)
    [result] = await find.open(
        caller, "", [ref], as_of=datetime.now(UTC).isoformat() if historical else None
    )
    assert result.get("body")
    assert (
        not {
            "version",
            "links",
            "linked_from",
            "tags",
            "blocks",
            "range",
            "body_range",
            "context_chars",
            "whole_ref",
            "outline",
        }
        & result.keys()
    )


async def test_open_parses_once_off_event_loop_and_caps_parts(household, monkeypatch):
    """Repeated refs share one parse, with bounded per-call work."""
    caller = caller_for(household["wouter"])
    body = "Text. " * 1500
    await save_as(caller, "personal", "test.md", body)
    ref = parts.Document(body).ref("personal/test.md", 0, 1000)
    original = parts.Document.__init__
    threads = []

    def tracked(self, source):
        threads.append(threading.get_ident())
        original(self, source)

    monkeypatch.setattr(parts.Document, "__init__", tracked)
    result = await find.open(caller, "", [ref] * 9)
    assert len(threads) == 1
    assert threads[0] != threading.get_ident()
    assert len([item for item in result if "body" in item]) == 8
    assert result[-1]["error"] == "too_many_parts"


@pytest.mark.parametrize("prose", ["Ordinary prose.", ""])
def test_horizontal_rules_do_not_hide_headings(prose):
    """A thematic break is not front matter just because another follows."""
    body = f"---\n\n## Visible\n\n{prose}\n\n---\n\nMore prose."
    assert parts.Document(body).heading_path(body.index("More")) == ["Visible"]


def test_nearby_line_start_and_table_header_are_preserved():
    """A nearby line boundary and a compact table header fit in context."""
    prefix = "Intro.\n" * 1000
    table = "| Item | Value |\n| --- | --- |\n" + "| coffee | 37 |\n" * 800
    document = parts.Document(prefix + table)
    start = len(prefix) + 6000
    left, right = document.around(start, start + 500)
    assert left == 0 or document.body[left - 1] == "\n"
    result = document.read(
        "personal/test.md",
        parts.parse(document.ref("personal/test.md", left, right).split("#")[1]),
    )
    assert result["table_header"] == "| Item | Value |\n| --- | --- |\n"
    assert result["body"] in document.body
    assert document.body[start : start + 500] in result["body"]
    assert len(result["body"]) <= parts.BODY_CHARS


def test_heading_only_semantic_piece_keeps_its_source_start():
    """A later piece made solely of headings still points into its own text."""
    from reef import sections

    body = "\n".join(f"## Heading {i:04d}" for i in range(1500))
    piece = sections.split("Headings", "", body)[-1]
    assert piece.source_start > 10000
    assert (
        piece.body.splitlines()[0]
        in body[piece.source_start : piece.source_start + 100]
    )
