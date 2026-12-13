"""What word search does not read of a text, and the report that counts it.

Postgres's text parser leaves words out of a search vector in two cases
(RUG-91). The table in this file is the evidence: for each input, whether
the words after it are found, as Postgres reads the text today. A fix would
turn every ``SKIPPED``, ``BLOCK`` and ``STOPPED`` row into ``KEPT``. A file's
page has that fix: ``tests/test_file_page_words.py`` holds every row to it.

- **Skipped.** ``<script`` or ``<style``, followed by a space or a ``>``,
  switches the parser to ignoring: it reads no word until ``</script`` or
  ``</style``, or until the end of the text when neither comes. Postgres
  means this for HTML; a note that only mentions the tag loses what follows.
- **Stopped.** Inside a tag, a quote that never closes, in a text whose last
  two characters are a backslash and one more: the parser stops, and nothing
  from the start of that tag on is read.

Every other broken tag is harmless: the parser falls back and reads the
characters as ordinary text, the ticket's own ``<?xml'`` included.
"""

import json
import random
import sys
from pathlib import Path

import pytest
from conftest import caller_for, save_as

from reef.access import Principal, arm
from reef.engrams import save_engram
from reef.models import Attachment, AttachmentStatus, Engram
from reef.search import search_engrams

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import unread_text

#: The words after the input are found.
KEPT = {"unread": 0, "to_the_end": 0, "stopped": 0, "skipped": 0}
#: No word is read from the input to the end of the text.
SKIPPED = {"unread": 1, "to_the_end": 1, "stopped": 0, "skipped": 1}
#: The words inside the block are not read; the words after it are.
BLOCK = {"unread": 1, "to_the_end": 0, "stopped": 0, "skipped": 1}
#: The parser stops: nothing from the tag to the end of the text is read.
STOPPED = {"unread": 1, "to_the_end": 1, "stopped": 1, "skipped": 0}

#: An input, how the text ends after the word that follows it, and what
#: Postgres does. The body is ``voorwoord <input> achterwoord<ending>``.
CASES = [
    # Tags that never end: read as ordinary text.
    ("<?xml'", "", KEPT),
    ("<?xml version='1.0", "", KEPT),
    ("<?php echo 'x", "", KEPT),
    ("<!--", "", KEPT),
    ("<!-- open -- still", "", KEPT),
    ("<!DOCTYPE html", "", KEPT),
    ("<![CDATA[", "", KEPT),
    ('<a href="', "", KEPT),
    ("<a href='x", "", KEPT),
    ('<div class="x" id=\'', "", KEPT),
    ("<a ", "", KEPT),
    ("<", "", KEPT),
    ("<b", "", KEPT),
    ("<br", "", KEPT),
    ("<>", "", KEPT),
    # What notes hold that only looks like a tag.
    ("<<EOF", "", KEPT),
    ("cat <<'EOF'", "", KEPT),
    ("a<b", "", KEPT),
    ("a < b", "", KEPT),
    ("if (a<b && c>d)", "", KEPT),
    ("x <- 1", "", KEPT),
    ("List<String>", "", KEPT),
    ("Map<String, List<Integer>>", "", KEPT),
    ("fn foo<'a>(x: &'a str)", "", KEPT),
    ("<name@example.com>", "", KEPT),
    ("<https://example.com/a?b=c>", "", KEPT),
    ("<Component prop={'x'} other=\"", "", KEPT),
    ("<div style={{color: 'red'}}", "", KEPT),
    ('```html\n<div class="a">\n```', "", KEPT),
    ('```xml\n<?xml version="1.0"?>\n```', "", KEPT),
    # Real tags: the tag is left out, the words around it are read.
    ("<br>", "", KEPT),
    ('<a href="x">link</a>', "", KEPT),
    ("<p>it's</p>", "", KEPT),
    # Close to script and style, and harmless.
    ("<scripts>", "", KEPT),
    ("<scripting", "", KEPT),
    ("<styled.div>", "", KEPT),
    ("<StyleSheet>", "", KEPT),
    ("<script-x>", "", KEPT),
    ("<script/>", "", KEPT),
    ("<script'", "", KEPT),
    ("< script>", "", KEPT),
    ("&lt;script&gt;", "", KEPT),
    ("</script>", "", KEPT),
    # A backslash that does not stop the parser.
    ("en", " \\n", KEPT),
    ('<a href="', " \\", KEPT),
    ('<a href="', " C:\\Users\\x en verder.", KEPT),
    ("a < b '", " \\n", KEPT),
    ('<a href="C:\\x">', " \\n", KEPT),
    # Script and style: nothing is read up to the end of the text.
    ("<script>", "", SKIPPED),
    ("<script", "", SKIPPED),
    ("<SCRIPT>", "", SKIPPED),
    ("<script setup>", "", SKIPPED),
    ('<Script src="x" />', "", SKIPPED),
    ('<script "', "", SKIPPED),
    ("<style>", "", SKIPPED),
    ("<style", "", SKIPPED),
    ("<style lang='scss'>", "", SKIPPED),
    ("`<script>`", "", SKIPPED),
    ("Array<Script>", "", SKIPPED),
    ("<script> tussenwoord </scripts>", "", SKIPPED),
    # Script and style that end: only the block is not read.
    ("<script> let tussenwoord = 1 </script>", "", BLOCK),
    ("<style> .tussenwoord {} </style>", "", BLOCK),
    ("<script> tussenwoord </style>", "", BLOCK),
    ("```html\n<script>\nlet tussenwoord = 1;\n</script>\n```", "", BLOCK),
    # An open quote in a tag, and a text that ends in a backslash and one
    # more character: the parser stops.
    ('<a href="', " \\n", STOPPED),
    ("<a '", " x\\y", STOPPED),
    ("<?xml '", " \\\\", STOPPED),
    ('<!DOCTYPE "', " \\.", STOPPED),
    ("<<EOF '", " \\n", STOPPED),
    ("```\n<div class='", " \\n", STOPPED),
]


def principal_for(person) -> Principal:
    """Return the principal of a fixture person.

    :param person: a person from the ``household`` fixture
    :returns: the principal
    """
    return Principal(person_id=person.id, email=person.email)


async def found(principal: Principal, word: str) -> bool:
    """Say whether word search finds a word in the person's one engram.

    :param principal: who searches
    :param word: the word
    :returns: True when the search has a hit
    """
    return bool(await search_engrams(principal, word, semantic=False))


@pytest.mark.parametrize(("piece", "ending", "outcome"), CASES)
async def test_what_postgres_reads_after_an_input(
    tx, household, piece, ending, outcome
):
    """Each input, stored as an engram, searched by words and counted.

    The search says what a person finds; the report must count exactly the
    texts in which a word is not found, and none of the others.
    """
    me = principal_for(household["wouter"])
    body = f"voorwoord {piece} achterwoord{ending}"
    await save_engram(me, "personal", "n.md", body, message="x", title="Titel")
    assert await found(me, "voorwoord")
    assert await found(me, "achterwoord") is (outcome["to_the_end"] == 0)
    if "tussenwoord" in piece:
        assert not await found(me, "tussenwoord")
    report = await unread_text.count(me)
    assert report["engrams"] == {"texts": 1} | outcome
    assert report["engram_titles"] == {"texts": 1} | KEPT


async def test_the_report_counts_every_text_a_vector_is_built_from(tx, household):
    """Titles, file names and descriptions are counted like bodies.

    A page is counted too, and is read in full: its vector is built from the
    text with no tag in it, see ``tests/test_file_page_words.py``.
    """
    me = principal_for(household["wouter"])
    await save_engram(
        me, "personal", "a.md", "Gewone tekst.", message="x", title="De <script> tag"
    )
    await save_engram(me, "personal", "b.md", "Een <br> regel.", message="x", title="B")
    await arm(me)
    file = Attachment(
        space_id=household["w_personal"].id,
        object_key="k",
        filename="over <style> regels.pdf",
        mime="application/pdf",
        byte_size=1,
        description='Een <a href=" polis \\n',
        status=AttachmentStatus.READY.value,
    )
    await file.save()
    for number, text in enumerate(("Pagina <script> een.", "Pagina twee."), start=1):
        await Attachment.raw(
            "INSERT INTO file_pages (id, attachment_id, number, text, reader) "
            "VALUES (gen_random_uuid(), {}, {}, {}, 'tesseract')",
            file.id,
            number,
            text,
        )
    assert await unread_text.count(me) == {
        "engram_titles": {"texts": 2} | SKIPPED,
        "engrams": {"texts": 2} | KEPT,
        "file_names": {"texts": 1} | SKIPPED,
        "file_descriptions": {"texts": 1} | STOPPED,
        "file_pages": {"texts": 2} | KEPT,
    }


async def test_the_report_counts_only_what_the_person_may_read(tx, household):
    """Another person's private engram is not in the count."""
    me = principal_for(household["wouter"])
    partner = principal_for(household["partner"])
    await save_engram(partner, "personal", "n.md", "a <script> b", message="x")
    await save_engram(me, "personal", "n.md", "a <br> b", message="x")
    assert (await unread_text.count(me))["engrams"] == {"texts": 1} | KEPT
    assert (await unread_text.count(partner))["engrams"] == {"texts": 1} | SKIPPED


async def test_the_report_prints_numbers_only(household):
    """The output is counts per kind: no word of a text, and no address."""
    me = caller_for(household["wouter"])
    await save_as(me, "personal", "n.md", "ZEBRAQUILT <script> achterwoord")
    out = await unread_text.run(["--email", household["wouter"].email])
    report = json.loads(out)
    assert report["engrams"] == {"texts": 1} | SKIPPED
    assert set(report) == {kind for kind, *_ in unread_text._SOURCES}
    assert all(
        type(number) is int for counts in report.values() for number in counts.values()
    )
    assert "ZEBRAQUILT" not in out
    assert "achterwoord" not in out
    assert household["wouter"].email not in out


async def test_the_report_refuses_an_address_nobody_has(household):
    with pytest.raises(SystemExit):
        await unread_text.run(["--email", "nobody@example.test"])


#: What generated texts are made of: what tags are made of, what breaks one,
#: and both cases' triggers.
PIECES = [
    *"<<<<>>>>//!!??--==\"\"'' \n\t\u00a0abZx19.:_#&%~@éß日+;$[],(*|",
    *["\\"] * 3,
    *[" woord ", " een-twee ", " 3.14 ", "don't", "it's"],
    *["<br>", "</td>", '<a href="x">', '<a href="', "<a '", "<!--", "-->", "<?xml"],
    *["http://a.be/", "x@y.be", "&amp;", "List<String>", "<<EOF"],
    *["<script>", "<script ", "<style>", "<Style x='", "</script>", "</style>"],
]

#: The same pieces without a backslash and without script or style: neither
#: case can start.
HARMLESS = [
    piece
    for piece in PIECES
    if piece != "\\" and "script" not in piece and "tyle" not in piece
]


async def flags(texts: list[str]) -> list[dict]:
    """Ask the report's flags, and Postgres's own vector, for each text.

    :param texts: the texts
    :returns: per text ``stopped``, ``skipped``, ``skipped_last``, and
        ``found``: whether ``achterwoord`` is in the text's search vector
    """
    return await Engram.raw(
        "SELECT flags.*, "
        "to_tsvector('simple', texts.text) @@ 'achterwoord'::tsquery AS found "
        "FROM unnest({}::text[]) WITH ORDINALITY AS texts(text, number) "
        f"CROSS JOIN LATERAL ({unread_text.FLAGS_SQL}) AS flags "
        "ORDER BY texts.number",
        texts,
    )


@pytest.mark.parametrize("ending", ["", " \\n", " en nog \\"])
async def test_unread_to_the_end_is_exactly_a_last_word_not_found(tx, ending):
    """Generated texts: the report's flags against Postgres's own vector.

    Every text ends in a word that stands in no tag. The report calls a text
    unread to the end exactly when that word is not in the vector, and every
    text it flags holds a ``<``, which is what lets it skip the others.
    """
    rng = random.Random(91)
    texts = [
        "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 30)))
        + " achterwoord"
        + ending
        for _ in range(4_000)
    ]
    rows = await flags(texts)
    lost = 0
    for text, row in zip(texts, rows, strict=True):
        assert (row["stopped"] or row["skipped_last"]) is not row["found"], text
        if row["stopped"] or row["skipped"]:
            assert "<" in text
        lost += not row["found"]
    assert lost > 100


async def test_a_text_without_a_trigger_is_never_counted(tx):
    """Generated texts full of broken tags, without either case's trigger."""
    rng = random.Random(91)
    texts = [
        "".join(rng.choice(HARMLESS) for _ in range(rng.randint(1, 40)))
        + rng.choice(["", " achterwoord"])
        for _ in range(4_000)
    ]
    for text, row in zip(texts, await flags(texts), strict=True):
        assert not (row["stopped"] or row["skipped"] or row["skipped_last"]), text
        assert row["found"] is text.endswith("achterwoord"), text
