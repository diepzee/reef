"""Failing-first regressions from the second independent review."""

import ast
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import caller_for, save_as

from reef import parts, sections, usage
from reef.config import SearchSettings, get_settings
from reef.methods import find
from reef.search import _part_payload, _payloads

pytestmark = pytest.mark.usefixtures("parts_enabled")


async def semantic(body, snippet="", anchor="a", title="Manual"):
    """Shape a selected semantic piece with an independently matched snippet.

    :param body: fictional source
    :param snippet: lexical evidence in the selected piece
    :param anchor: selected piece anchor
    :param title: engram title
    :returns: search hit and public recall item
    """
    identifier, space = uuid4(), uuid4()
    row = {
        "id": identifier,
        "space_id": space,
        "kind": "page",
        "path": "test.md",
        "title": title,
        "snippet": snippet,
    }
    [hit] = await _payloads(
        [row],
        {space: "personal"},
        True,
        {identifier: anchor},
        [
            {
                "id": identifier,
                "title": title,
                "description": "Description",
                "body": body,
            }
        ],
        query=snippet,
    )
    return hit, find._passage(hit, None, "now")


def test_assistant_text_explains_window_and_missing_evidence():
    """Each assistant entry point must explain what to do after an empty part."""
    root = Path(__file__).parents[1]
    tree = ast.parse((root / "src/reef/server.py").read_text())
    texts = [(root / "src/reef/protocol-parts.md").read_text()] + [
        ast.get_docstring(node)
        for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef)
        and node.name in {"_recall_parts", "_open_parts"}
    ]
    assert len(texts) == 3
    for text in texts:
        assert "window" in text and "mid-sentence" in text
        assert "read_before" in text and "read_after" in text and "null" in text
        assert "second part" in text


async def test_recall_keeps_only_small_heading_context():
    heading = "Heading " + "x" * 150
    body = "# Manual\n\n## " + heading + "\n\n" + "needle pressure " * 1000
    anchor = sections.split("Manual", "Description", body)[1].anchor
    _, hit = await semantic(body, "needle pressure", anchor)
    assert not {"body_version", "other_parts"} & hit.keys()
    assert hit["heading_path"] == [heading[:80]]


def test_outline_refs_are_copyable_even_after_changed_body():
    document = parts.Document("# Title\n\n## A\n\n" + "text " * 3000)
    result = document.read("personal/test.md", parts.Part("0" * 16, 0, 100))
    assert result["outline"]
    for item in result["outline"]:
        parsed = find._parse_ref(item["ref"])
        opened = document.read("personal/test.md", parsed.part)
        assert opened["body"]
        assert len(opened["body"]) <= 6000


@pytest.mark.parametrize("start", [510, 7003])
def test_table_context_is_literal_and_starts_at_a_row_boundary(start):
    body = "| Item | Value |\n| --- | --- |\n" + "".join(
        f"| item {i} | {i} |\n" for i in range(1000)
    )
    document = parts.Document(body)
    result = document.read(
        "personal/test.md", parts.Part(document.version, start, start + 2000)
    )
    assert result["body"] in body
    assert result["body"].startswith("| item ")
    assert result["table_header"] == "| Item | Value |\n| --- | --- |\n"
    assert len(result["body"]) + len(result["table_header"]) <= 6000


def test_header_not_attached_to_prose_after_table():
    table = "| " + "Column " * 6 + " |\n| " + "-" * 46 + " |\n| row |\n"
    body = table + "\n" + "prose paragraph.\n" * 1000
    start = len(table) + 480
    document = parts.Document(body)
    result = document.read(
        "personal/test.md", parts.Part(document.version, start, start + 1000)
    )
    assert "table_header" not in result
    assert not result["body"].startswith(table.splitlines()[0])


@pytest.mark.parametrize("size", [1400, 1850])
async def test_short_merged_section_match_is_not_cut_off(size):
    body = (
        "## A\n\n"
        + "x" * size
        + "\n\n## B\n\nThe cobalt setting is 37.\n\n## C\n\n"
        + "filler " * 1500
    )
    hit, item = await semantic(body, "The cobalt setting is 37.")
    assert "The cobalt setting is 37." in item["passage"]
    assert item["passage"].startswith("Manual\n")
    if size == 1850:
        assert "…" in item["passage"]
    document = parts.Document(body)
    result = document.read("personal/test.md", find._parse_ref(hit["part_ref"]).part)
    assert "The cobalt setting is 37." in result["body"]
    assert "filler" not in item["passage"]


def test_unlocatable_passage_is_not_replaced():
    hit = {
        "space": "personal",
        "path": "test.md",
        "title": "Manual",
        "passage": "Unlocatable selected passage",
        "snippet": "Unlocatable snippet",
    }
    original = hit.copy()
    _part_payload(hit, "unrelated " * 1000, "query")
    assert hit == original


async def test_semantic_passage_format_and_piece_boundary_are_preserved():
    body = (
        "## A\n\n"
        + "a" * 800
        + "\n\n## B\n\n"
        + "b" * 100
        + "\n\n## C\n\n"
        + "next section " * 1000
    )
    expected = next(
        piece.text
        for piece in sections.split("Manual", "Description", body)
        if piece.anchor == "a"
    )[:1500]
    _, item = await semantic(body)
    assert item["passage"] == expected
    assert "next section" not in item["passage"]


async def test_default_off_restores_main_open_and_recall(household, monkeypatch):
    assert SearchSettings().parts is False
    monkeypatch.setattr(get_settings().search, "parts", False)
    body = "## A\n\n" + "abc " * 2000
    hit, item = await semantic(body)
    assert not {"part_ref", "heading_path", "body_version", "other_parts"} & hit.keys()
    assert item["read_more"]["arguments"]["refs"] == [item["ref"]]
    caller = caller_for(household["wouter"])
    await save_as(caller, "personal", "test.md", body)
    ref = parts.Document(body).ref("personal/test.md", 0, 1000)
    assert (await find.open(caller, "", [ref]))[0]["error"] == "not_found"


async def test_walk_usage_weights_sum_to_one_and_skips_links(household, monkeypatch):
    caller = caller_for(household["wouter"])
    body = "x" * 12000
    await save_as(caller, "personal", "test.md", body)
    weights = []

    async def record(*args, weight=None):
        weights.append(weight)

    async def no_links(*args):
        pytest.fail("Part reads must not query links")

    monkeypatch.setattr(usage, "record", record)
    monkeypatch.setattr(find, "links_of", no_links)
    document = parts.Document(body)
    refs = [
        document.ref("personal/test.md", start, min(start + 5000, len(body)))
        for start in range(0, len(body), 5000)
    ]
    result = await find.open(caller, "", refs)
    assert all(item.get("body") for item in result)
    assert weights == pytest.approx([5000 / 12000, 5000 / 12000, 2000 / 12000])
    assert sum(weights) == pytest.approx(1)


def test_no_inline_parse_and_bounded_parse_after_digest_mismatch(monkeypatch):
    lengths = []
    original = parts._MARKDOWN.block.parse

    def block(source, *args):
        lengths.append(len(source))
        return original(source, *args)

    def inline(*args):
        pytest.fail("Inline parsing is unnecessary")

    monkeypatch.setattr(parts._MARKDOWN.block, "parse", block)
    monkeypatch.setattr(parts._MARKDOWN.inline, "parse", inline)
    document = parts.Document("## Heading\n\n" + "[link](url) " * 10000)
    result = document.read("personal/test.md", parts.Part("0" * 16, 0, 100))
    assert result["error"] == "engram_changed"
    assert lengths and max(lengths) <= 16384


@pytest.mark.parametrize(
    "preamble", ["tags:\n  - example\n", "summary: >\n  Folded text\n  continued\n"]
)
def test_structured_front_matter_is_not_a_heading(preamble):
    document = parts.Document("---\n" + preamble + "---\n\n## Real\n\nBody")
    assert document.heading_path(len(document.body)) == ["Real"]
    assert len(document.headings) == 1


def test_front_matter_does_not_hide_a_real_heading():
    document = parts.Document("---\nkey: value\n\n## Visible\n\n---\nBody")
    assert document.heading_path(len(document.body)) == ["Visible"]


async def test_payload_acceptance_rejects_not_found(household, monkeypatch):
    from test_parts_review import test_part_has_no_edit_token_or_unused_fields

    async def missing(*args, **kwargs):
        return [{"error": "not_found"}]

    monkeypatch.setattr(find, "open", missing)
    with pytest.raises(AssertionError):
        await test_part_has_no_edit_token_or_unused_fields(household, False)


async def test_deep_fact_has_subject_and_is_absent_from_recall(household, monkeypatch):
    """The autonomous-open fixture states the subject and truly requires opening."""
    body = (
        Path(__file__).parent / "conversations/fixtures/long-engram-deep-fact.md"
    ).read_text()
    evidence = "Voor het opnieuw afspelen van de afgebroken oefenrit geldt een bovengrens van 47 minuten."
    assert evidence in body
    caller = caller_for(household["wouter"])
    monkeypatch.setattr(get_settings().embedding, "url", "")
    monkeypatch.setattr(get_settings().rerank, "enabled", False)
    await save_as(caller, "personal", "deep.md", body)
    hits = await find.recall(
        caller,
        "Read replay limit",
        "Hoeveel minuten mag de replay van een onderbroken Fleetboard-proefrit maximaal duren volgens mijn draaiboek?",
    )
    assert hits
    assert all("47" not in hit["passage"] for hit in hits)


async def test_fractional_weights_are_persisted_without_schema_change(household):
    """The existing real-valued usage column stores a complete walk as one use."""
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.models import AccessKind, EngramAccess

    caller = caller_for(household["wouter"])
    body = "x" * 12000
    await save_as(caller, "personal", "weighted.md", body)
    document = parts.Document(body)
    for start in range(0, len(body), 5000):
        [result] = await find.open(
            caller,
            "Read part",
            [document.ref("personal/weighted.md", start, min(start + 5000, len(body)))],
        )
        assert result["body"]
        assert "_engram_id" not in result
    async with transaction_scope():
        await arm(caller.principal)
        rows = await EngramAccess.select(EngramAccess.weight).where(
            EngramAccess.person_id == caller.principal.person_id,
            EngramAccess.via == AccessKind.READ.value,
        )
    assert len(rows) == 3
    assert sum(row["weight"] for row in rows) == pytest.approx(1)


async def test_historical_outline_refs_open_the_same_historical_body(household):
    """Ready outline refs retain their meaning when the caller keeps as_of."""
    caller = caller_for(household["wouter"])
    body = "## Historical\n\n" + "old source " * 1000
    await save_as(caller, "personal", "history.md", body)
    moment = datetime.now(UTC).isoformat()
    await save_as(caller, "personal", "history.md", "## Current\n\nNew source.")
    ref = parts.Document(body).ref("personal/history.md", 0, 1000)
    [result] = await find.open(caller, "Old outline", [ref], as_of=moment, outline=True)
    assert result["body"] and result["outline"]
    [opened] = await find.open(
        caller,
        "Copy historical outline ref",
        [result["outline"][0]["ref"]],
        as_of=moment,
    )
    assert opened["body"] in body
    assert "version" not in opened
