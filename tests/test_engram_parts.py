"""Literal part reads: frozen coordinates, bounded coverage and access rules."""

from datetime import UTC, datetime

import pytest
from conftest import caller_for, save_as
from test_recall_completeness import shaped

from reef import parts
from reef.db import transaction_scope
from reef.methods import find


def read(document: parts.Document, ref: str) -> dict:
    """Read a pure part ref.

    :param document: source text
    :param ref: copyable ref
    :returns: part payload
    """
    parsed = find._parse_ref(ref)
    assert parsed and parsed.part
    return document.read("personal/test.md", parsed.part)


@pytest.mark.parametrize(
    "body",
    [
        "Een Nederlandse zin met België, café en ideeën.\n\n" * 600,
        "a" * 30000,
        "| Naam | Waarde |\n| --- | --- |\n" + "| koffie | 43 |\n" * 1500,
        "```python\n" + "# not a heading\nprint('café')\n" * 900 + "```\n",
        "\n".join(f"## Hoofdstuk {i}" for i in range(1500)),
        "---\nname: België\n---\n\n" + "- een lijst\n  - een kind\n\n" * 800,
    ],
)
async def test_passage_is_literal_inside_bounded_part(body):
    """Every supported source shape keeps its passage inside the open budget."""
    _, hit = await shaped(body)
    document = parts.Document(body)
    opened = read(document, hit["read_more"]["arguments"]["refs"][0])
    assert hit["passage"] in opened["body"]
    assert len(opened["body"]) <= parts.BODY_CHARS
    assert hit["blocks"][0] >= opened["blocks"][0]
    assert hit["blocks"][1] <= opened["blocks"][1]
    assert opened["body"] == body[slice(*opened["body_range"])]


def test_frozen_markdown_block_numbers():
    """Tables and fences stay whole; nested items, headings and prose get IDs."""
    blocks = [
        "---\nkey: value\n---\n\n",
        "# Titel\n\n",
        "Een alinea.\n\n",
        "- eerste\n",
        "  - kind\n",
        "- tweede\n\n",
        "| a | b |\n| - | - |\n| 1 | 2 |\n\n",
        "````\n```\n# code\n````\n\n",
        "Laatste.\n",
    ]
    document = parts.Document("".join(blocks))
    assert [
        document.body[start:end]
        for start, end in zip(
            document.starts, document.starts[1:] + [len(document.body)]
        )
    ] == blocks
    assert document.heading_path(len(document.body)) == ["Titel"]
    assert document.outline("personal/test.md")[0]["blocks"] == [2, 9]
    assert document.starts == parts.Document(document.body).starts


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_line_endings_and_unicode_are_preserved(newline):
    """Source offsets refer to original Unicode characters and line endings."""
    body = newline.join(
        ["# Café", "", "☕ België\vkept together", "", "## Tweede", "", "Klaar."]
    )
    document = parts.Document(body)
    assert document.starts == [
        0,
        body.index("☕"),
        body.index("##"),
        body.index("Klaar"),
    ]
    assert (
        read(document, document.ref("personal/test.md", 0, len(body)))["body"] == body
    )


def test_navigation_reconstructs_body_without_gaps_or_extra_overlap():
    """Walking both ways from the middle covers every character exactly once."""
    body = "# Hoofdstuk\n\n" + "Nederlandse tekst.\n\n" * 5000
    document = parts.Document(body)
    first = read(document, document.ref("personal/test.md", 32123, 36623))
    chain = [first]
    while chain[0]["read_before"]:
        chain.insert(0, read(document, chain[0]["read_before"]))
    while chain[-1]["read_after"]:
        chain.append(read(document, chain[-1]["read_after"]))
    cores = []
    cursor = 0
    for item in chain:
        start, end = item["range"]
        assert start == cursor
        cursor = end
        assert len(item["body"]) <= parts.BODY_CHARS
        assert item["context_chars"] == {
            "before": min(start, 500),
            "after": min(len(body) - end, 500),
        }
        offset = item["context_chars"]["before"]
        cores.append(item["body"][offset : offset + end - start])
    assert "".join(cores) == body


@pytest.mark.parametrize(
    "new",
    [
        "# Intro\n\nUnchanged paragraph.\n\nChanged elsewhere.",
        "# Intro\n\nChanged paragraph.\n\nTail.",
        "# Intro\n\nTail.",
        "# Intro\n\nTail.\n\nUnchanged paragraph.",
        "# Intro\n\nUnchanged paragraph.\n\nUnchanged paragraph.",
    ],
)
async def test_old_ref_refuses_every_body_change(household, new):
    """Unchanged, changed, deleted, moved and duplicated ranges never drift."""
    caller = caller_for(household["wouter"])
    body = "# Intro\n\nUnchanged paragraph.\n\nTail."
    await save_as(caller, "personal", "test.md", body)
    moment = datetime.now(UTC).isoformat()
    document = parts.Document(body)
    ref = document.ref("personal/test.md", 9, 29)
    await save_as(caller, "personal", "test.md", new)
    [changed] = await find.open(caller, "Read part", [ref])
    assert changed["error"] == "engram_changed"
    assert "body" not in changed
    assert changed["body_version"] == parts.Document(new).version
    assert changed["outline"]
    [past] = await find.open(caller, "Read old part", [ref], as_of=moment)
    assert "error" not in past
    assert past["body"] == body
    assert past["as_of"] == moment


async def test_plain_open_payload_is_exactly_unchanged(household):
    """Plain reads retain every field, including historical version omission."""
    caller = caller_for(household["wouter"])
    await save_as(caller, "personal", "test.md", "test body " * 1000)
    moment = datetime.now(UTC)
    async with transaction_scope():
        expected = await find._read_engram(caller.principal, "personal", "test.md")
        past = await find._read_past(
            caller.principal, "personal", "test.md", moment, moment.isoformat()
        )
    assert set(expected) == {
        "kind",
        "space",
        "engram",
        "title",
        "tags",
        "body",
        "version",
        "updated_at",
        "links",
        "linked_from",
    }
    assert set(past) == {
        "kind",
        "space",
        "engram",
        "title",
        "tags",
        "body",
        "updated_at",
        "as_of",
    }
    assert await find.open(caller, "", ["personal/test.md"]) == [
        {"ref": "personal/test.md", **expected}
    ]
    assert await find.open(
        caller, "", ["personal/test.md"], as_of=moment.isoformat()
    ) == [{"ref": "personal/test.md", **past}]


async def test_part_access_shared_spaces_and_missing(household):
    """Part refs go through the existing whole-engram authorization path."""
    caller = caller_for(household["wouter"])
    partner = caller_for(household["partner"])
    body = "private paragraph"
    await save_as(partner, "personal", "test.md", body)
    await save_as(partner, "household", "test.md", body)
    document = parts.Document(body)
    private = document.ref("personal/test.md", 0, len(body))
    shared = document.ref("household/test.md", 0, len(body))
    assert (await find.open(caller, "", [private]))[0]["error"] == "not_found"
    assert (await find.open(caller, "", [shared]))[0]["body"] == body
    assert (await find.open(partner, "", [private]))[0]["body"] == body


@pytest.mark.parametrize(
    "suffix",
    [
        "",
        "1:bad:1.0-1.10",
        "2:" + "a" * 64 + ":1.0-1.10",
        "1:" + "a" * 64 + ":" + "9" * 5000,
    ],
)
async def test_malformed_refs_are_clear(household, suffix):
    """Malformed input, including enormous integers, cannot raise a traceback."""
    caller = caller_for(household["wouter"])
    [result] = await find.open(caller, "", ["personal/test.md#part=" + suffix])
    assert result["error"] == "invalid_part"


@pytest.mark.parametrize(
    "coordinates", ["99.0-99.1", "1.10-1.5", "1.0-1.9000", "1.0-1.6000", "1.0-1.0"]
)
def test_invalid_ranges(coordinates):
    """Bounds are checked within blocks and against the fixed core budget."""
    document = parts.Document("a" * 30000)
    ref = f"personal/test.md#part=1:{document.version}:{coordinates}"
    assert read(document, ref)["error"] == "invalid_part"


def test_other_matches_are_refs_only_and_exclude_primary_core():
    """The lexical rule is explicit and never ships additional passages."""
    document = parts.Document("## Gardening\n\nWinter pressure setting.\n\n" * 2000)
    matches = document.matching("personal/test.md", "winter pressure", 0, 5000)
    assert len(matches) == 3
    for item in matches:
        assert set(item) == {"ref", "heading_path"}
        assert read(document, item["ref"])["range"][0] >= 5000
    assert not document.matching("personal/test.md", "waar zijn mijn", 0, 5000)


async def test_short_engram_payload_adds_nothing():
    """Short partial engrams retain the RUG-149 whole-open contract."""
    _, item = await shaped("text " * 1000)
    assert item["read_more"]["arguments"]["refs"] == [item["ref"]]
    assert not {"blocks", "body_version", "other_parts"} & item.keys()


def test_leading_whitespace_belongs_to_first_block():
    """Leading blank lines must not invent a whitespace-only block."""
    document = parts.Document("\n\n# Heading\n\nParagraph.\n")
    assert document.starts == [0, document.body.index("Paragraph")]


def test_deep_passage_in_one_oversized_block_keeps_exact_offset():
    """The selected text can be deep inside a block, beyond the first part."""
    from reef.search import _part_payload

    body = "x" * 15000 + "The target value is 37 euro. " + "y" * 15000
    hit = {
        "space": "personal",
        "path": "test.md",
        "passage": "Synthetic title\n\n…\n\nThe target value is 37 euro.",
        "snippet": "The target value is 37 euro.",
    }
    _part_payload(hit, body, "target value")
    opened = read(parts.Document(body), hit["part_ref"])
    assert hit["passage"].startswith("The target value is 37 euro.")
    assert hit["passage"] in opened["body"]
    assert opened["range"][0] > 10000
    assert opened["blocks"] == [1, 1]
    assert len(opened["body"]) <= parts.BODY_CHARS


@pytest.mark.parametrize("size", [100, 10000])
async def test_open_part_adds_no_database_statement(household, monkeypatch, size):
    """Part shaping uses exactly the SQL of the existing whole read."""
    from reef.db import DB

    caller = caller_for(household["wouter"])
    body = "a" * size
    await save_as(caller, "personal", "test.md", body)
    recorded = []
    original = DB.run_querystring

    async def record(engine, querystring, in_pool=True):
        sql, _ = querystring.compile_string(engine_type=DB.engine_type)
        recorded.append(sql)
        return await original(querystring, in_pool=in_pool)

    monkeypatch.setattr(type(DB), "run_querystring", record)
    await find.open(caller, "", ["personal/test.md"])
    whole = recorded.copy()
    recorded.clear()
    await find.open(
        caller, "", [parts.Document(body).ref("personal/test.md", 0, min(size, 5000))]
    )
    assert recorded == whole
