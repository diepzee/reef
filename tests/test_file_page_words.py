"""Word search reads every word of a file's page, whatever tag it mentions.

Postgres's text parser leaves words out of a search vector after ``<script``
and ``<style``, and from a tag with a quote that never closes (RUG-91).
``tests/test_unread_text.py`` holds the evidence for an engram, input by
input. A page's vector is built from its text with a space behind every
``<``, so here every one of those inputs reads in full.
"""

import random

import pytest
from test_unread_text import CASES, KEPT, PIECES, principal_for, unread_text

from reef.access import Principal, arm
from reef.config import get_settings
from reef.models import Attachment, AttachmentStatus, Engram
from reef.search import PAGE_VECTOR, _vector, open_text, search_engrams

#: What a page holds that must stay findable, and a search that finds it.
TOKENS = [
    ("Mail naar jan.peeters@example.com voor de polis.", "jan.peeters@example.com"),
    ("Mail naar <jan.peeters@example.com> voor de polis.", "jan.peeters@example.com"),
    ("Zie https://example.com/polis/2026 voor meer.", "example.com/polis/2026"),
    ("Zie <https://example.com/polis/2026> voor meer.", "example.com/polis/2026"),
    ("Het bedrag is 1234.56 euro.", "1234.56"),
    ("De drempel is <1234.56 euro.", "1234.56"),
    ("Een waterdicht-geteste jas.", "waterdicht-geteste"),
    ("Een waterdicht-geteste jas.", "geteste"),
    ("Als alfa<beta dan stopt het.", "alfa"),
    ("Als alfa<beta dan stopt het.", "beta"),
    ("Als alfa < beta dan stopt het.", "beta"),
    ("Een List<Polis> per klant.", "polis"),
    ("Dossier RUG-35 loopt nog.", "RUG-35"),
    ("Dossier <RUG-35> loopt nog.", "RUG-35"),
    ("Een regel<br>en nog een regel.", "regel"),
    ('Zie <a href="https://example.com/x">de polis</a>.', '"de polis"'),
]


@pytest.fixture(autouse=True)
def reading(monkeypatch):
    """Switch reading on: these tests are about the text inside files.

    :param monkeypatch: pytest's monkeypatch fixture
    """
    monkeypatch.setattr(get_settings().reading, "enabled", True)


async def page(principal: Principal, space, text: str) -> None:
    """Store a ready file with one page.

    :param principal: who stores it
    :param space: the seeded space it goes in
    :param text: the page's text
    """
    await arm(principal)
    file = Attachment(
        space_id=space.id,
        object_key="files/brief.pdf",
        filename="brief.pdf",
        mime="application/pdf",
        byte_size=1,
        description="",
        status=AttachmentStatus.READY.value,
    )
    await file.save()
    await Attachment.raw(
        "INSERT INTO file_pages (id, attachment_id, number, text, reader) "
        "VALUES (gen_random_uuid(), {}, 1, {}, 'plain')",
        file.id,
        text,
    )


async def hits(principal: Principal, words: str) -> list[dict]:
    """Search by words alone.

    :param principal: who searches
    :param words: the search text
    :returns: the hits
    """
    return await search_engrams(principal, words, semantic=False)


@pytest.mark.parametrize(("piece", "ending", "outcome"), CASES)
async def test_a_page_is_found_by_the_word_after_every_input(
    tx, household, piece, ending, outcome
):
    """Each input of the evidence, stored as a page: every word is found.

    The engram with the same text loses ``achterwoord`` wherever the outcome
    is not ``KEPT``. The page is found by it, the snippet marks it, and the
    report counts the page as read in full.
    """
    me = principal_for(household["wouter"])
    text = f"voorwoord {piece} achterwoord{ending}"
    await page(me, household["w_personal"], text)
    for word in ("voorwoord", "achterwoord", "tussenwoord"):
        if word not in text:
            continue
        [hit] = await hits(me, word)
        assert (hit["kind"], hit["page"]) == ("file", 1)
        assert f"**{word}**" in hit["snippet"]
    assert (await unread_text.count(me))["file_pages"] == {"texts": 1} | KEPT


@pytest.mark.parametrize(
    "text",
    [
        "Zet het in een <script> tag. De zebraquilt ligt op zolder.",
        "De regels staan in <style lang='scss'>. De zebraquilt ligt op zolder.",
        'Een link <a href=" zonder einde. De zebraquilt ligt op zolder \\n',
    ],
    ids=["script", "style", "open quote"],
)
async def test_the_snippet_shows_the_page_as_written(tx, household, text):
    """The space the vector's text has behind a ``<`` is not in the snippet."""
    me = principal_for(household["wouter"])
    await page(me, household["w_personal"], text)
    [hit] = await hits(me, "zebraquilt")
    assert "**zebraquilt**" in hit["snippet"]
    assert hit["snippet"].replace("**", "") in text


@pytest.mark.parametrize(("text", "words"), TOKENS)
async def test_what_a_page_was_found_by_before_still_finds_it(
    tx, household, text, words
):
    """Addresses, links, numbers, joined words and a ``<`` between words."""
    me = principal_for(household["wouter"])
    await page(me, household["w_personal"], text)
    [hit] = await hits(me, words)
    assert hit["kind"] == "file"


async def test_a_real_tags_name_is_now_a_word(tx, household):
    """The price of reading no tag: its name and attributes are words too.

    They stand between the words around the tag, so a phrase across it no
    longer matches.
    """
    me = principal_for(household["wouter"])
    await page(
        me,
        household["w_personal"],
        'Een <img src="kaart.png"> van de stad. Het polis<br>nummer volgt.',
    )
    assert await hits(me, "img")
    assert await hits(me, "kaart.png")
    assert await hits(me, "polis nummer")
    assert not await hits(me, '"polis nummer"')


async def test_no_generated_text_loses_a_word(tx):
    """Generated texts full of tags, whole and broken, and both cases' triggers.

    Read with a space behind every ``<``, a text never trips either case, its
    last word is always in the vector, and so is every word that was in the
    vector of the text as written.

    Without ``~``, the one piece that makes a difference: straight behind a
    real tag, as in ``<br>~lijst``, Postgres read ``~lijst`` as one word, a
    file's name. It now reads ``lijst``, as it does behind anything else.
    """
    rng = random.Random(91)
    pieces = [piece for piece in PIECES if piece != "~"]
    texts = [
        "".join(rng.choice(pieces) for _ in range(rng.randint(1, 30)))
        + " achterwoord"
        + rng.choice(["", " \\n", " en nog \\"])
        for _ in range(4_000)
    ]
    rows = await Engram.raw(
        "SELECT flags.*, pages.found, pages.kept FROM ("
        f"SELECT number, text AS written, "
        f"({PAGE_VECTOR}) @@ 'achterwoord'::tsquery AS found, "
        f"tsvector_to_array({_vector('NULL', 'text')}) "
        f"<@ tsvector_to_array({PAGE_VECTOR}) AS kept "
        "FROM unnest({}::text[]) WITH ORDINALITY AS given(text, number)"
        ") AS pages "
        f"CROSS JOIN LATERAL (SELECT {open_text('pages.written')} AS text) AS texts "
        f"CROSS JOIN LATERAL ({unread_text.FLAGS_SQL}) AS flags "
        "ORDER BY pages.number",
        texts,
    )
    for text, row in zip(texts, rows, strict=True):
        assert not (row["stopped"] or row["skipped"] or row["skipped_last"]), text
        assert row["found"], text
        assert row["kept"], text
