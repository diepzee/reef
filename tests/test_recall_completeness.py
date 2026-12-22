"""Recall completeness, exact open references and unchanged file payloads."""

from pathlib import Path
from uuid import uuid4

import pytest

from reef.methods import find
from reef.search import _payloads

pytestmark = pytest.mark.usefixtures("parts_enabled")


def fixture_body(size=40000):
    """Build fictional sections unrelated to evaluation questions.

    :param size: body length
    :returns: body with many sections
    """
    return "\n\n".join(
        f"## Route {i}\n\n" + f"Route {i} costs {i + 11} euro. " * 70 for i in range(30)
    )[:size]


async def shaped(body, passages=True):
    """Run the shared payload code and the recall presentation boundary.

    :param body: fictional source body
    :param passages: whether the caller asks for a passage
    :returns: shared payload and public recall item when applicable
    """
    identifier, space_id = uuid4(), uuid4()
    row = {
        "id": identifier,
        "space_id": space_id,
        "kind": "page",
        "path": "routes.md",
        "title": "Routes",
        "snippet": body[:100],
    }
    texts = [{"id": identifier, "title": "Routes", "description": "", "body": body}]
    hits = await _payloads([row], {space_id: "gezin"}, passages, {}, texts)
    return hits[0], find._passage(hits[0], None, "2026-12-13") if passages else None


@pytest.mark.parametrize("size", [5999, 6000, 6001, 20000, 40000])
async def test_long_payload_marks_omitted_text_and_exact_open(size):
    """The normal path retains one bounded passage and its own open reference."""
    hit, item = await shaped(fixture_body(size))
    assert item["engram_chars"] == size
    assert item["passage_is_partial"] is True
    assert len(item["passage"]) <= 1500
    assert ("part_ref" in hit) == (size > 6000)
    target = hit["part_ref"] if size > 6000 else item["ref"]
    assert ("#part=" in target) == (size > 6000)
    if size > 6000:
        assert item["ref"] == target
        assert item["whole_ref"] == "gezin/routes.md"
        assert "read_more" not in item
    else:
        assert item["read_more"] == {"tool": "open", "arguments": {"refs": [target]}}
        assert item["ref"] == "gezin/routes.md"
    assert "read_more" not in hit  # tool instruction belongs at recall's boundary


@pytest.mark.parametrize("body", ["The fee is 37 euro.", "", "  "])
async def test_complete_payload_explicitly_false_without_open(body):
    """Empty and fully supplied bodies do not ask the assistant to open again."""
    _, item = await shaped(body)
    assert item["engram_chars"] == len(body)
    assert item["passage_is_partial"] is False
    assert "read_more" not in item


async def test_non_passage_search_and_brief_keep_existing_fields():
    """Search and brief use the default non-passage shared payload path."""
    hit, _ = await shaped(fixture_body(), passages=False)
    assert set(hit) == {"kind", "space", "path", "title", "snippet"}


@pytest.mark.parametrize("reading", [False, True])
async def test_file_shape_has_no_engram_completeness(monkeypatch, reading):
    """File pages and refs stay pinned; folder is intentional added metadata."""
    from reef.config import get_settings

    monkeypatch.setattr(get_settings().reading, "enabled", reading)
    identifier, space_id = uuid4(), uuid4()
    row = {
        "id": identifier,
        "space_id": space_id,
        "kind": "file",
        "key": "manual",
        "filename": "Manual",
        "page": 2,
        "snippet": "Page text",
    }
    hits = await _payloads([row], {space_id: "gezin"}, True, {}, [])
    item = find._passage(hits[0], None, "2026-12-13")
    assert item == {
        "kind": "file",
        "space": "gezin",
        "engram": None,
        "folder": None,
        "title": "Manual",
        "passage": "Page text",
        "author": None,
        "updated_at": "2026-12-13",
        "ref": "gezin/file/manual" + ("#page=2" if reading else ""),
        **({"page": 2} if reading else {}),
    }


def test_tool_and_protocol_explain_partial_results():
    """Both assistant entry points explicitly connect omitted text to opening."""
    import ast

    root = Path(__file__).parents[1]
    tree = ast.parse((root / "src/reef/server.py").read_text())
    tool = next(
        ast.get_docstring(node)
        for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "recall"
    )
    protocol = (root / "src/reef/protocol.md").read_text()
    for text in (tool, protocol):
        for field in ("engram_chars", "passage_is_partial", "read_more"):
            assert field in text
        assert "saying a detail is missing" in text
        assert "complete list or comparison" in text
        assert "Missing text does not mean missing facts" in text


async def test_open_hints_respect_space_and_reader(monkeypatch):
    """Passages and open hints never escape the searched readable space."""
    import dream_headroom
    from test_embedding import FakeEmbedder

    from reef import embedding
    from reef.config import get_settings
    from reef.db import transaction_scope
    from reef.engrams import save_engram
    from reef.methods import Caller
    from reef.methods.find import recall

    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().embedding, "url", "http://fake")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    owner, _ = await dream_headroom.new_memory()
    other, _ = await dream_headroom.new_memory()
    async with transaction_scope():
        await save_engram(
            owner,
            "personal",
            "routes.md",
            fixture_body(40000),
            title="Personal routes",
            message="fixture",
        )
        await save_engram(
            owner,
            "gezin",
            "routes.md",
            fixture_body(20000)
            .replace("Route", "Journey")
            .replace("costs", "takes")
            .replace("euro", "minutes"),
            title="Shared journeys",
            message="fixture",
        )
        await save_engram(
            other,
            "personal",
            "routes.md",
            "NEVER_VISIBLE_TO_OWNER\n" + fixture_body(6000),
            title="Other routes",
            message="fixture",
        )
    await dream_headroom.embed_memory(owner)
    await dream_headroom.embed_memory(other)
    hits = await recall(
        Caller(owner, "system", "recall-test"),
        "Read routes",
        "Route costs",
        space="gezin",
    )
    assert hits
    assert all(hit["space"] == "gezin" for hit in hits)
    assert "NEVER_VISIBLE_TO_OWNER" not in str(hits)
    from reef.methods.find import open as open_engram

    for hit in hits:
        target = hit["ref"]
        assert target.startswith(hit["whole_ref"] + "#part=")
        opened = await open_engram(
            Caller(owner, "system", "recall-test"),
            "Read remainder",
            refs=[target],
        )
        assert opened[0]["ref"] == target
        assert hit["passage"].split("\n\n", 1)[1] in opened[0]["body"]
        assert "NEVER_VISIBLE_TO_OWNER" not in str(opened)
