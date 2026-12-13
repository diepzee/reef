"""Count the texts of one person that word search does not read in full.

Prints one JSON object of numbers. It never prints a title, a body, a
filename, a description, a page's text or an address. Read-only. Run it as
that person, in ``reef-app``, so it uses the app's own database role and
sees what the person may read::

    railway ssh -s reef-app -- uv run --frozen --no-dev \\
      python scripts/unread_text.py --email PERSON

Postgres's text parser leaves words out of the search vector in two cases
(RUG-91, ``tests/test_unread_text.py`` holds the evidence):

- **Skipped.** After ``<script`` or ``<style``, followed by a space or a
  ``>``, it reads no word until ``</script`` or ``</style``, or until the
  end of the text when neither comes.
- **Stopped.** Inside a tag, a quote that never closes, in a text that ends
  with a backslash and one more character: it stops at the start of that tag.

For every text a search vector is built from, the report gives:

- ``texts``: how many there are;
- ``unread``: how many have words that are not in the vector;
- ``to_the_end``: how many of those are unread up to the end of the text;
- ``stopped`` and ``skipped``: how many of ``unread`` each case accounts for.
  One text can count in both.

A text is measured as it is indexed: its first
:data:`reef.search.INDEXED_CHARS` characters. Only a text that holds a ``<``
is parsed, because both cases start at one.

A file's page is indexed with a space behind every ``<``, which leaves
neither case a place to start (``reef.search.open_text``). A page is measured
that way only when its stored vector is the one that text gives. So pages
count 0 unread once migration ``2026-12-13T15:00:00`` has run, and a page
whose vector was built the old way still counts as it did.
"""

import argparse
import asyncio
import json
import sys

from reef.access import Principal, arm
from reef.db import transaction_scope
from reef.identity import person_by_email
from reef.models import Engram
from reef.search import INDEXED_CHARS, PAGE_VECTOR, open_text

#: The parser's token type for what stands between words.
_BLANK = 12

#: Token types that repeat the tokens after them: a whole URL and a whole
#: hyphenated word. They are left out when the read length is added up.
_WHOLE = (5, 15, 16, 17)

#: A page's text as its stored vector was built from it: with a space behind
#: every ``<`` when the vector is the one that text gives, as written when it
#: is not. The second is a page from before ``2026-12-13T15:00:00``.
_PAGE_TEXT = (
    f"CASE WHEN search_vector = ({PAGE_VECTOR}) "
    f"THEN {open_text(f'left(text, {INDEXED_CHARS})')} "
    f"ELSE left(text, {INDEXED_CHARS}) END"
)

#: Every text a search vector is built from, per kind, in the order of
#: ``reef.search.search_statements``: the table, the column, and the text as
#: it is indexed.
_SOURCES = (
    ("engram_titles", "engrams", "title", f"left(title, {INDEXED_CHARS})"),
    ("engrams", "engrams", "body", f"left(body, {INDEXED_CHARS})"),
    ("file_names", "attachments", "filename", f"left(filename, {INDEXED_CHARS})"),
    (
        "file_descriptions",
        "attachments",
        "description",
        f"left(description, {INDEXED_CHARS})",
    ),
    ("file_pages", "file_pages", "text", _PAGE_TEXT),
)

_COUNTS = ("texts", "unread", "to_the_end", "stopped", "skipped")

#: What the parser does with one text, ``texts.text``, as three flags.
#:
#: ``stopped``: the tokens add up to less than the text. ``skipped``: a token
#: between words holds an ASCII letter or digit, which the parser allows only
#: while it skips. ``skipped_last``: the last token with a letter or digit
#: was skipped, so nothing is read from there to the end.
FLAGS_SQL = f"""
            SELECT
                coalesce(sum(char_length(token))
                    FILTER (WHERE tokid NOT IN {_WHOLE}), 0)
                    < char_length(texts.text) AS stopped,
                coalesce(bool_or(tokid = {_BLANK} AND token ~ '[A-Za-z0-9]'),
                    false) AS skipped,
                coalesce((array_agg(tokid ORDER BY place DESC)
                    FILTER (WHERE token ~ '[A-Za-z0-9]'))[1] = {_BLANK},
                    false) AS skipped_last
            FROM ts_parse('default', texts.text)
                WITH ORDINALITY AS parsed(tokid, token, place)
"""

#: Every text, with its kind. A text without ``<`` is replaced by the empty
#: text, so the parser runs only where a case can start.
_TEXTS_SQL = " UNION ALL ".join(
    f"SELECT '{kind}' AS kind, CASE WHEN strpos({column}, '<') > 0 "
    f"THEN {indexed} ELSE '' END AS text FROM {table}"
    for kind, table, column, indexed in _SOURCES
)

#: One read-only statement that returns numbers only: a row of counts per
#: kind of text.
COUNT_SQL = f"""
    WITH texts AS (
        {_TEXTS_SQL}
    ),
    read AS (
        SELECT texts.kind, flags.stopped, flags.skipped, flags.skipped_last
        FROM texts
        CROSS JOIN LATERAL ({FLAGS_SQL}) AS flags
    )
    SELECT kind,
        count(*) AS texts,
        count(*) FILTER (WHERE stopped OR skipped) AS unread,
        count(*) FILTER (WHERE stopped OR skipped_last) AS to_the_end,
        count(*) FILTER (WHERE stopped) AS stopped,
        count(*) FILTER (WHERE skipped) AS skipped
    FROM read
    GROUP BY kind
"""


async def count(principal: Principal) -> dict[str, dict[str, int]]:
    """Count the person's texts, and those word search does not read in full.

    :param principal: the person
    :returns: per kind of text, a count for each name in ``_COUNTS``
    """
    await arm(principal)
    rows = {row["kind"]: row for row in await Engram.raw(COUNT_SQL)}
    return {
        kind: {name: rows[kind][name] if kind in rows else 0 for name in _COUNTS}
        for kind, *_ in _SOURCES
    }


async def run(argv: list[str]) -> str:
    """Make the report the command line asks for.

    :param argv: the command-line arguments
    :returns: the report, as one line of JSON
    :raises SystemExit: for a bad argument or an address no person has
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True, help="the person to report on")
    args = parser.parse_args(argv)
    identity = await person_by_email(args.email)
    if identity is None:
        sys.exit("no person has that address")
    principal = Principal(person_id=identity.person_id, email=identity.email)
    async with transaction_scope():
        return json.dumps(await count(principal))


if __name__ == "__main__":
    print(asyncio.run(run(sys.argv[1:])))
