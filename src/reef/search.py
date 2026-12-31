"""Search across the caller's engrams and files, under RLS.

Two rankings, merged. Postgres full-text search finds engrams and files by
their words. Where the deployment has an embedding service, the stored
vectors find engrams by their meaning, and the two rankings are fused. See
:func:`search_engrams`. Without a service, or when it does not answer, matches
come from words alone. An optional stage lifts those matches using session
results and readable links.

With reading switched on (``REEF_FILE_TEXT``), a file is also found by the
words on its pages and by the meaning of its chunks (see
:mod:`reef.filechunks`), and a file hit names the page it was found on. With
it off and both ranking switches off, every statement is the one search ran
before files had text, apart from the per-account preference read.

Every query runs in the same armed transaction as every other read, so the
row-level policies scope it — a search can only ever rank content the
caller could have read anyway, and a forgotten filter returns nothing
rather than somebody else's memories.

The searchable text of a row is stored, not recomputed. Each table carries
a generated ``search_vector`` column, declared by :func:`search_statements`.
Before that, every search parsed every visible body, which was nearly all
of what a search cost.

There is deliberately **no GIN index** on that column. Postgres will not use
one here: a condition from the query may only become an index condition on a
row-secured table if its operator is marked leakproof, and the text match
operator ``@@`` is not. Measured on Postgres 18, the same query uses the
index as a superuser and falls back to a sequential scan as the app role.
The index would cost every write and serve no read. Marking the operator
leakproof needs superuser and weakens the guarantee that a query touches
only rows its caller may read, so it is not done.

Two text search configurations are indexed side by side, English and Dutch,
because reef's engrams are written in both and an engram does not say which.
Stemming is per language: ``contracten`` reaches ``contract`` only through
the Dutch stemmer. A query is parsed under both configurations and the two
are ORed, so either reading of a word can match.
"""

import logging
import re
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from uuid import UUID

from reef import (
    embedding,
    filechunks,
    lifting,
    links,
    parts,
    searchlog,
    sections,
    usage,
    workload,
)
from reef import rerank as reranking
from reef.access import Principal, alias_map, arm, resolve_space
from reef.codes import codes
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.gather_provenance import STALE_NOTICE, markings, read_request
from reef.gather_provenance import exists as gather_exists
from reef.indexfields import summary
from reef.library import display_name
from reef.links import replacements
from reef.memory_settings import MemorySettings, for_search
from reef.models import AttachmentStatus, Engram
from reef.tags import TAG_FILTER, TAGGED, read_query

log = logging.getLogger(__name__)

#: Text search configurations indexed for every row, in this order. Adding
#: one changes the stored column's expression, which a migration has to do.
SEARCH_CONFIGS = ("english", "dutch")

#: How much of a body or description is indexed. Equal to the default engram
#: ceiling (``REEF_ENGRAM_MAX_CHARS``), so an engram is indexed whole. It exists for
#: file descriptions, which have no ceiling: Postgres refuses a ``tsvector``
#: past one megabyte, and without a bound one enormous description would
#: fail its own upload. Measured at this length, the worst realistic text --
#: nothing but unique words -- stays under that limit in both
#: configurations together. Text made only of unique words in four-byte
#: scripts can still exceed it, and such a write is refused by the database.
INDEXED_CHARS = 200_000

#: Snippets bold their matches as Markdown, the format every reader here
#: speaks: two of this character on each side. A snippet is found in its
#: engram with every one of them set aside, see :func:`_plain` and
#: :func:`_seeker`, so a mark and the body's own emphasis read alike.
_MARK = "*"
_HEADLINE_OPTIONS = (
    f"StartSel={_MARK * 2}, StopSel={_MARK * 2}, MaxWords=25, MinWords=8"
)

#: How much of an engram's best piece a hit carries as its passage, in
#: characters. See ``passages`` in :func:`search_engrams`.
PASSAGE_CHARS = 1_500


def open_text(text: str) -> str:
    """Return the SQL expression for ``text`` in which no tag can start.

    Postgres's text parser treats ``<script`` and ``<style`` as the start of
    an HTML element and reads no word until its end, and it stops at a tag
    with a quote that never closes (RUG-91; ``tests/test_unread_text.py``
    holds the evidence). Both start at a ``<`` with a tag's first character
    right behind it. A space behind every ``<`` leaves the parser nothing to
    take for a tag, so it reads every word. The price: the name and the
    attributes of a real tag are read as words too.

    A space is added and no ``<`` is taken away, so a snippet cut from this
    text is brought back to the text as written by :func:`_page_headline`.

    :param text: SQL expression for the text
    :returns: a text expression
    """
    return f"replace({text}, '<', '< ')"


def _vector(heading: str, content: str, tags: bool = True) -> str:
    """Return the SQL expression for a row's search vector.

    Headings count as headline hits (weight A), content as supporting text
    (weight B), once per configuration in :data:`SEARCH_CONFIGS`. Every
    function in it is immutable, which a generated column requires.

    :param heading: SQL expression for the short identifying text
    :param content: SQL expression for the long text
    :param tags: False reads the content with no tag in it, see
        :func:`open_text`, so every word of it is in the vector
    :returns: a ``tsvector`` expression
    """
    body = f"left(coalesce({content}, ''), {INDEXED_CHARS})"
    if not tags:
        body = open_text(body)
    return " || ".join(
        f"setweight(to_tsvector('{config}', coalesce({heading}, '')), 'A') || "
        f"setweight(to_tsvector('{config}', {body}), 'B')"
        for config in SEARCH_CONFIGS
    )


#: The search vector of a file's page, as ``file_pages.search_vector`` stores
#: it: every word of the page's text, whatever tag the text mentions.
PAGE_VECTOR = _vector("NULL", "text", tags=False)


def search_statements() -> list[str]:
    """Return DDL for the stored search vectors.

    Piccolo has no syntax for a generated column, so this is raw DDL in the
    same way ``reef.rls.constraint_statements`` is. The tables' Piccolo
    definitions deliberately do not declare ``search_vector``: Piccolo names
    its columns explicitly in every statement, so an undeclared column is
    never written, and Postgres would refuse a write to a generated column
    anyway.

    Titles and filenames are the heading; bodies and descriptions the
    content. A file's page has no heading of its own, so its text is all
    content (weight B): a word in a page counts as a word in a body, not as
    one in a title. A page is read with no tag in it, see :data:`PAGE_VECTOR`;
    an engram and a file's own row are not. Changing an expression takes a
    new migration, as ``2026-12-13T15:00:00`` did for pages -- ``IF NOT
    EXISTS`` here will not notice.

    :returns: SQL statements to execute in order
    """
    statements = []
    for table, vector in (
        ("engrams", _vector("title", "body")),
        ("attachments", _vector("filename", "description")),
        ("file_pages", PAGE_VECTOR),
    ):
        statements.append(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS search_vector "
            f"tsvector GENERATED ALWAYS AS ({vector}) STORED"
        )
    return statements


def _headline(text: str) -> str:
    """Return the SQL expression for a snippet of ``text``.

    The snippet is cut under the English configuration unless only the Dutch
    reading of the query matches the text, because ``ts_headline`` highlights
    by stem and an English stemmer leaves a Dutch match unmarked.

    :param text: SQL expression for the text to excerpt
    :returns: a text expression
    """
    excerpt = f"left({text}, {INDEXED_CHARS})"
    return (
        f"CASE WHEN to_tsvector('english', {excerpt}) @@ query.english_any "
        f"OR NOT to_tsvector('dutch', {excerpt}) @@ query.dutch_any "
        f"THEN ts_headline('english', {text}, query.english_any, '{_HEADLINE_OPTIONS}') "
        f"ELSE ts_headline('dutch', {text}, query.dutch_any, '{_HEADLINE_OPTIONS}') END"
    )


def _page_headline(text: str) -> str:
    """Return the SQL expression for a snippet of a file's page.

    The snippet is cut from the text the page's vector was built from, see
    :func:`open_text`, so the word a page was found by is a word the snippet
    can mark. The space added behind each ``<`` is then taken out again, and
    the snippet shows the page as written.

    :param text: SQL expression for the page's text
    :returns: a text expression
    """
    return f"replace({_headline(open_text(text))}, '< ', '<')"


def words_of(table: str) -> str:
    """Return what a search by words reads of a row: its text, then its tags.

    Joining the two copies the row's whole vector, which for 5,000 engrams took
    three times as long as the rest of the search. So it is done only where it can
    change the answer: a tag holds a word of the query, or the query rules a word
    out, which may be the tag's. Needs :data:`reef.tags.TAGGED` and ``query``.

    :param table: the table with the row's own ``search_vector``
    :returns: a ``tsvector`` expression
    """
    return (
        "CASE WHEN query.excludes "
        "OR tagged.tag_words @@ (query.english_any || query.dutch_any) "
        f"THEN {table}.search_vector || tagged.tag_words "
        f"ELSE {table}.search_vector END"
    )


_ENGRAM_WORDS = f"({words_of('engrams')})"
_FILE_WORDS = f"({words_of('attachments')})"
_ENGRAM_TAGS = TAGGED.format(table="engrams")
_FILE_TAGS = TAGGED.format(table="attachments")

#: How ``ts_rank`` weighs an engram's length: 1 divides the rank by one plus
#: the logarithm of the length. Without it a long engram outranks a short one
#: merely for repeating a common word. Chosen by measurement on the
#: benchmark in ``scripts/eval``: 0 found the right engram in the first five
#: results for 50% of questions, 1 for 53%. Dividing by the length itself
#: (2) dropped to 22%, and ``ts_rank_cd`` to 34%.
_RANK_NORMALIZATION = 1

#: The query, parsed once under each configuration, in two readings.
#:
#: ``english`` and ``dutch`` are the query as written: every word must be
#: there. ``english_any`` and ``dutch_any`` are the same query with its
#: words as alternatives, so an engram holding some of them still matches.
#: Search matches on the loose reading and ranks engrams that satisfy the
#: strict one first. Before this a single absent word ruled an engram out,
#: which is how a question in ordinary words found nothing.
#:
#: The loose reading is made by swapping the operator in the parsed query's
#: text. That is safe because the text holds lexemes, which contain no
#: spaces, so `` & `` can only be the operator. Quoted phrases keep their
#: ``<->`` and stay phrases. A query with an exclusion is left strict:
#: ``a | !b`` would match nearly every engram.
_QUERY_SQL = """
    WITH strict AS (
        SELECT
            websearch_to_tsquery('english', {}) AS english,
            websearch_to_tsquery('dutch', {}) AS dutch
    ),
    query AS (
        SELECT
            english,
            dutch,
            CASE WHEN english::text LIKE '%!%' THEN english
                ELSE replace(english::text, ' & ', ' | ')::tsquery
            END AS english_any,
            CASE WHEN dutch::text LIKE '%!%' THEN dutch
                ELSE replace(dutch::text, ' & ', ' | ')::tsquery
            END AS dutch_any,
            english::text LIKE '%!%' OR dutch::text LIKE '%!%' AS excludes
        FROM strict
    ),
"""


def _hits_sql(page: str, files: str, per_kind: bool = False) -> str:
    """Return the ``hits`` relation: every row that matches by words, ranked.

    Rank first, excerpt second. ``ts_headline`` re-parses the whole text, so
    it runs only for the rows that survive the limit, not for every match.

    :param page: what follows an engram's ``at`` column: nothing, or the
        ``page`` column a file hit carries
    :param files: the branch that finds files
    :param per_kind: False cuts engrams and files together, at one limit.
        True cuts each branch on its own, in the same order, so the relation
        holds up to the limit of engrams and up to the limit of files: files
        that rank higher can no longer push every engram out. The relation
        then takes the limit twice, first for engrams, then for files.
    :returns: the relation, with ``{engram_filter}`` and ``{file_filter}``
        left to fill in
    """
    engrams = f"""        SELECT 'page' AS kind, engrams.id, engrams.space_id,
            {_ENGRAM_WORDS} @@ (query.english || query.dutch) AS every_word,
            ts_rank({_ENGRAM_WORDS}, query.english_any || query.dutch_any,
                {_RANK_NORMALIZATION}) AS rank,
            updated_at AS at{page}
        FROM engrams {_ENGRAM_TAGS} CROSS JOIN query
        WHERE {_ENGRAM_WORDS} @@ (query.english_any || query.dutch_any){{engram_filter}}"""
    order = "ORDER BY every_word DESC, rank DESC, at DESC"
    if per_kind:
        return f"""
    hits AS (
        (
{engrams}
        {order}
        LIMIT {{{{}}}}
        )
        UNION ALL
        (
{files}
        {order}
        LIMIT {{{{}}}}
        )
    )
"""
    return f"""
    hits AS (
{engrams}
        UNION ALL
{files}
        {order}
        LIMIT {{{{}}}}
    )
"""


#: Files by their filename and description, as before files had text.
_FILE_HITS = f"""        SELECT 'file' AS kind, attachments.id, attachments.space_id,
            {_FILE_WORDS} @@ (query.english || query.dutch) AS every_word,
            ts_rank({_FILE_WORDS}, query.english_any || query.dutch_any,
                {_RANK_NORMALIZATION}) AS rank,
            created_at AS at
        FROM attachments {_FILE_TAGS} CROSS JOIN query
        WHERE {_FILE_WORDS} @@ (query.english_any || query.dutch_any)
          AND status = {{{{}}}}{{file_filter}}"""

#: One file's best match by words: its own row (filename and description,
#: no page) or one of its pages, whichever holds every word of the query,
#: then ranks higher. On a tie the file's own row wins, then the first page.
#: Needs ``attachments``, ``tagged`` and ``query`` in scope. Both the keyword ranking and
#: the rows the fusion chose use it, so both name the same page.
_FILE_MATCH_SQL = f"""
            SELECT {_FILE_WORDS} @@ (query.english || query.dutch)
                    AS every_word,
                ts_rank({_FILE_WORDS},
                    query.english_any || query.dutch_any, {_RANK_NORMALIZATION}) AS rank,
                NULL::int AS page
            WHERE {_FILE_WORDS} @@ (query.english_any || query.dutch_any)
            UNION ALL
            SELECT file_pages.search_vector @@ (query.english || query.dutch),
                ts_rank(file_pages.search_vector,
                    query.english_any || query.dutch_any, {_RANK_NORMALIZATION}),
                file_pages.number
            FROM file_pages
            WHERE file_pages.attachment_id = attachments.id
              AND file_pages.search_vector @@ (query.english_any || query.dutch_any)
            ORDER BY every_word DESC, rank DESC, page NULLS FIRST
            LIMIT 1
        """

#: Files by their filename, description or any page, each once, by its best
#: match. A page is weight B, like a body, so it ranks below a filename.
_FILE_PAGE_HITS = f"""        SELECT 'file' AS kind, attachments.id, attachments.space_id,
            best.every_word, best.rank, created_at AS at, best.page
        FROM attachments {_FILE_TAGS}
        CROSS JOIN query
        CROSS JOIN LATERAL ({_FILE_MATCH_SQL}) best
        WHERE status = {{{{}}}}{{file_filter}}"""

_HITS_SQL = _hits_sql("", _FILE_HITS)

#: As :data:`_HITS_SQL`, with the words on a file's pages. Each row carries
#: ``page``: the page a file was found on, or None. Engrams and files are cut
#: each on their own, so it takes the limit twice; see :func:`_hits_params`.
_PAGE_HITS_SQL = _hits_sql(", NULL::int AS page", _FILE_PAGE_HITS, per_kind=True)


def _hits_params(query: str, space_ids: list, limit: int, per_kind: bool) -> list:
    """Return the values of :data:`_QUERY_SQL` followed by a ``hits`` relation.

    :param query: the search text, given to both readings of the query
    :param space_ids: the one space to stay inside, or an empty list
    :param limit: how many hits the relation keeps; with ``per_kind`` how
        many of each kind
    :param per_kind: whether the relation is :data:`_PAGE_HITS_SQL`, which
        takes the limit once for engrams and once for files
    :returns: the values, in the order of the statement's placeholders
    """
    engram_limit = [limit] if per_kind else []
    return [
        query,
        query,
        *space_ids,
        *engram_limit,
        AttachmentStatus.READY.value,
        *space_ids,
        limit,
    ]


def _results_sql(order: str, pages: bool = False) -> str:
    """Return the statement that turns chosen hits into result rows.

    :param order: the ``ORDER BY`` expression, over the ``hits`` relation
    :param pages: whether ``hits`` carries a ``page``. A file hit then names
        that page, and its snippet comes from that page's text. A page that is
        gone since, or has no text, gives none, and the description is used.
    :returns: the final ``SELECT`` of a search
    """
    page = shown = join = ""
    if pages:
        page = "\n        shown.number AS page,"
        shown = (
            "\n            WHEN shown.number IS NOT NULL"
            f"\n            THEN {_page_headline('shown.text')}"
        )
        join = (
            "\n    LEFT JOIN file_pages shown ON shown.attachment_id = attachments.id"
            "\n        AND shown.number = hits.page AND shown.text <> ''"
        )
    return f"""
    SELECT
        hits.kind,
        hits.id,
        COALESCE(engrams.space_id, attachments.space_id) AS space_id,
        engrams.path,
        engrams.title,
        attachments.object_key AS key,
        attachments.filename,{page}
        CASE WHEN hits.kind = 'page'
            THEN {_headline("engrams.body")}{shown}
            ELSE {_headline("attachments.description")}
        END AS snippet
    FROM hits
    CROSS JOIN query
    LEFT JOIN engrams ON hits.kind = 'page' AND engrams.id = hits.id
    LEFT JOIN attachments ON hits.kind = 'file' AND attachments.id = hits.id{join}
    WHERE engrams.id IS NOT NULL OR attachments.id IS NOT NULL
    ORDER BY {order}
"""


_KEYWORD_ORDER = "hits.every_word DESC, hits.rank DESC, hits.at DESC"

_RESULTS_SQL = _results_sql(_KEYWORD_ORDER)

_PAGE_RESULTS_SQL = _results_sql(_KEYWORD_ORDER, pages=True)

#: The keyword ranking alone, for the fusion: which rows, in which order,
#: and whether a row is ``sure``. See :func:`fuse` for what that is worth.
#: The first parameter says whether the query is short.
#:
#: - An engram that is not embedded yet is sure: it has no vector to be judged
#:   by, and will have one soon.
#: - In a short query, an engram that holds every word is sure, and so is a
#:   file. Somebody who types a name wants the engram or file that has it.
#: - In a whole question a file is not sure. Nearly every file shares some
#:   word with a question, and credit for a meaning nobody measured let
#:   files crowd out the engrams that answer it. Measured on 19 November 2026
#:   on real engrams and files, 40 questions: with that credit 82.5% found
#:   a right engram in the first five, without it 95.0%.
_SURE = """({} AND (hits.every_word OR hits.kind = 'file'))
        OR (hits.kind = 'page' AND NOT EXISTS (
            SELECT 1 FROM engram_embeddings e
            WHERE e.engram_id = hits.id AND e.model_id = {} AND e.dims = {}
        )) AS sure"""

_RANKING_SQL = f"""
    SELECT hits.kind, hits.id,
        {_SURE}
    FROM hits ORDER BY {_KEYWORD_ORDER}
"""

#: As :data:`_RANKING_SQL`, with ``holds_code``: whether the engram, or the
#: file by its own row or a page, holds a code typed in the question. The
#: last two parameters are the codes joined by ``or``, parsed as the search
#: vectors were built, in English and in Dutch. Postgres reads ``RUG-35`` as
#: the phrase ``rug`` then ``-35``, so ``RUG 35`` written elsewhere matches
#: too. Only the rows in ``hits`` are tested. See :mod:`reef.codes`.
_RANKING_CODES_SQL = f"""
    SELECT hits.kind, hits.id,
        {_SURE},
        CASE WHEN hits.kind = 'page' THEN EXISTS (
            SELECT 1 FROM engrams c JOIN items ON items.id = c.id
            WHERE c.id = hits.id
              AND (c.search_vector || items.search_vector) @@ typed.codes
        ) ELSE EXISTS (
            SELECT 1 FROM attachments c JOIN items ON items.id = c.id
            WHERE c.id = hits.id
              AND (c.search_vector || items.search_vector) @@ typed.codes
        ) OR EXISTS (
            SELECT 1 FROM file_pages c
            WHERE c.attachment_id = hits.id AND c.search_vector @@ typed.codes
        ) END AS holds_code
    FROM hits, (
        SELECT websearch_to_tsquery('english', {{}})
            || websearch_to_tsquery('dutch', {{}}) AS codes
    ) typed
    ORDER BY {_KEYWORD_ORDER}
"""

#: The rows the fusion chose, in its order. They pass through the same
#: joins as a keyword hit, so row security decides once more what is shown.
_CHOSEN_SQL = """
    hits AS (
        SELECT chosen.kind, chosen.id, chosen.ord
        FROM unnest({}::text[], {}::uuid[]) WITH ORDINALITY
            AS chosen(kind, id, ord)
    )
"""

_CHOSEN_RESULTS_SQL = _results_sql("hits.ord")

#: As :data:`_CHOSEN_SQL`, with a page for each row: the page the passage
#: comes from. The third array gives the page of a file's closest chunk, and
#: the fourth says whether the file has one. A file with a closest chunk is
#: shown at that chunk's page, which is None for the whole-file chunk; only a
#: file without one is looked for by words, and shown at its best page.
_CHOSEN_PAGES_SQL = f"""
    hits AS (
        SELECT chosen.kind, chosen.id, chosen.ord,
            CASE WHEN chosen.closest THEN chosen.page ELSE best.page END AS page
        FROM unnest({{}}::text[], {{}}::uuid[], {{}}::int[], {{}}::boolean[])
            WITH ORDINALITY AS chosen(kind, id, page, closest, ord)
        CROSS JOIN query
        LEFT JOIN attachments ON chosen.kind = 'file' AND NOT chosen.closest
            AND attachments.id = chosen.id
        LEFT {_FILE_TAGS}
        LEFT JOIN LATERAL ({_FILE_MATCH_SQL}) best ON true
    )
"""

_CHOSEN_PAGE_RESULTS_SQL = _results_sql("hits.ord", pages=True)

#: What has the tags of a search that holds nothing else, newest first. Takes
#: the space and the tags, the status, those values again, the limit.
_TAGGED_SQL = f"""
    SELECT found.kind, found.id FROM (
        SELECT 'page' AS kind, engrams.id, updated_at AS at
        FROM engrams {_ENGRAM_TAGS} WHERE true{{engram_filter}}
        UNION ALL
        SELECT 'file', attachments.id, created_at
        FROM attachments {_FILE_TAGS} WHERE status = {{{{}}}}{{file_filter}}
    ) found
    ORDER BY found.at DESC, found.id
    LIMIT {{{{}}}}
"""

#: The keyword ranking alone, for a search that has no ranking by meaning
#: but will be read again by the reranker.
_KEYWORD_RANKING_SQL = f"SELECT hits.kind, hits.id FROM hits ORDER BY {_KEYWORD_ORDER}"

#: Each candidate engram's pieces closest to the query, best first. The
#: window is computed over rows that passed ``WHERE``, so ``<=>`` never
#: meets a vector of another length.
_PASSAGES_SQL = """
    SELECT ranked.engram_id, ranked.section_anchor
    FROM (
        SELECT e.engram_id, e.section_anchor,
            row_number() OVER (
                PARTITION BY e.engram_id ORDER BY e.embedding <=> {}::vector
            ) AS n
        FROM engram_embeddings e
        JOIN engrams ON engrams.id = e.engram_id
        WHERE e.engram_id = ANY({}::uuid[]) AND e.model_id = {} AND e.dims = {}
    ) ranked
    WHERE ranked.n <= {}
    ORDER BY ranked.engram_id, ranked.n
"""

#: The text of candidate engrams. Whole for an engram whose best pieces are
#: known, or whose passage is wanted, since any piece may be among them.
#: Otherwise only as much as the whole-engram piece holds: that is all that
#: will be read.
_ENGRAM_TEXT_SQL = (
    "SELECT id, title, description, "
    "CASE WHEN id = ANY({}::uuid[]) THEN body ELSE left(body, {}) END AS body "
    "FROM engrams WHERE id = ANY({}::uuid[])"
)

_FILE_TEXT_SQL = (
    "SELECT id, filename, description FROM attachments "
    "WHERE id = ANY({}::uuid[]) AND status = {}"
)

#: The headline of each long file chunk's body, numbered from 1 in the order
#: given, see :func:`_chunk_headlines`. Follows :data:`_QUERY_SQL`, whose
#: ``query`` relation :func:`_headline` marks by. The bodies come as one
#: array parameter; the statement reads no table.
_CHUNK_HEADLINES_SQL = f"""
    chunks AS (
        SELECT chunk.body, chunk.n
        FROM unnest({{}}::text[]) WITH ORDINALITY AS chunk(body, n)
    )
    SELECT chunks.n, {_headline("chunks.body")} AS headline
    FROM chunks CROSS JOIN query
"""

#: Each candidate file's chunks closest to the query, best first, as
#: :data:`_PASSAGES_SQL` for engrams. Joined to ``attachments`` so only a
#: ready file the caller can see is read. Equal distances fall to the chunk
#: anchor, so the page a hit names does not change from one search to the next.
_FILE_PASSAGES_SQL = """
    SELECT ranked.attachment_id, ranked.chunk_anchor
    FROM (
        SELECT f.attachment_id, f.chunk_anchor,
            row_number() OVER (
                PARTITION BY f.attachment_id
                ORDER BY f.embedding <=> {}::vector, f.chunk_anchor
            ) AS n
        FROM file_embeddings f
        JOIN attachments ON attachments.id = f.attachment_id
        WHERE f.attachment_id = ANY({}::uuid[]) AND f.model_id = {} AND f.dims = {}
          AND attachments.status = {}
    ) ranked
    WHERE ranked.n <= {}
    ORDER BY ranked.attachment_id, ranked.n
"""

#: What some files' chunks are cut from again, and nothing more. One
#: statement for every file.
#:
#: Each wanted row names a file and a page. That page starts a chunk, which
#: also holds the short pages after it, up to the next page of at least
#: ``REEF_EMBEDDING_PIECE_MIN_CHARS`` characters: see
#: :func:`reef.filechunks.page_chunks`. Those pages come whole (``in_chunk``).
#:
#: A wanted row without a page asks for the start of the text, which the
#: whole-file chunk holds: the first pages, cut to ``start`` characters, up
#: to the page that reaches that length (``in_start``). Every row says how
#: many pages the file has, which decides whether a chunk names its page.
#:
#: A long file is not read whole to find these pages. Where a page starts in
#: the text is bounded by its stored bytes alone: ``octet_length`` reads the
#: stored size without unpacking the text, and a character takes at most four
#: bytes, so a quarter of the bytes never places a page later than it is. A
#: few pages too many may come; no page the start needs is left out.
#:
#: Whether a page is short shows in its first ``2 * piece_min`` characters,
#: trimmed of white space at both ends as ``str.strip`` trims a page. A text
#: format's pages are stored as cut, white space and all, so a trim of spaces
#: alone would count a line break and miss a short page. A page whose first
#: characters are mostly white space can count as short when it is not: the
#: statement then returns a page too many, never one too few. Only a page
#: that opens with long runs of a space Postgres does not class as white
#: space, such as the no-break space, is judged as Python would not.
_FILE_PAGES_SQL = """
    WITH sizes AS (SELECT {}::int AS start, {}::int AS piece_min),
    wanted AS (
        SELECT DISTINCT w.attachment_id, w.number
        FROM unnest({}::uuid[], {}::int[]) AS w(attachment_id, number)
    ),
    placed AS (
        SELECT p.attachment_id, p.number, p.text,
            count(*) OVER (PARTITION BY p.attachment_id) AS pages,
            coalesce(sum(octet_length(p.text) / 4
                + CASE WHEN octet_length(p.text) > 0 THEN 2 ELSE 0 END) OVER (
                    PARTITION BY p.attachment_id ORDER BY p.number
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ), 0) AS least_before
        FROM file_pages p
        WHERE p.attachment_id IN (SELECT attachment_id FROM wanted)
    ),
    runs AS (
        SELECT w.attachment_id, w.number AS first, (
            SELECT q.number FROM file_pages q
            WHERE q.attachment_id = w.attachment_id AND q.number > w.number
              AND length(regexp_replace(
                    left(q.text, 2 * sizes.piece_min), '^\\s+|\\s+$', '', 'g'
                  )) >= sizes.piece_min
            ORDER BY q.number
            LIMIT 1
        ) AS stop
        FROM wanted w CROSS JOIN sizes
        WHERE w.number IS NOT NULL
    ),
    marked AS (
        SELECT placed.attachment_id, placed.number, placed.pages, placed.text,
            placed.least_before,
            EXISTS (
                SELECT 1 FROM runs
                WHERE runs.attachment_id = placed.attachment_id
                  AND placed.number >= runs.first
                  AND (runs.stop IS NULL OR placed.number < runs.stop)
            ) AS in_chunk,
            placed.least_before < sizes.start AND EXISTS (
                SELECT 1 FROM wanted
                WHERE wanted.attachment_id = placed.attachment_id
                  AND wanted.number IS NULL
            ) AS in_start
        FROM placed CROSS JOIN sizes
    )
    SELECT marked.attachment_id, marked.number, marked.pages,
        marked.in_chunk, marked.in_start,
        CASE WHEN marked.in_chunk THEN marked.text
            ELSE left(marked.text, (sizes.start - marked.least_before)::int)
        END AS text
    FROM marked CROSS JOIN sizes
    WHERE marked.in_chunk OR marked.in_start
    ORDER BY marked.attachment_id, marked.number
"""

#: Engrams by meaning: each engram counts for its closest piece. Only vectors of
#: the model that embedded the question can be compared with it, and only
#: ones of its length: ``<=>`` raises on two lengths. There is no vector
#: index, see :func:`reef.rls.embedding_statements`, so this compares every
#: vector the caller can see.
_SEMANTIC_SQL = """
    SELECT e.engram_id AS id
    FROM engram_embeddings e
    JOIN engrams ON engrams.id = e.engram_id
    WHERE e.model_id = {} AND e.dims = {}%s
    GROUP BY e.engram_id
    ORDER BY min(e.embedding <=> {}::vector), e.engram_id
    LIMIT {}
"""

#: Engrams and files by meaning, in one ranking: an engram counts for its
#: closest piece, a file for its closest chunk. As :data:`_SEMANTIC_SQL`, only
#: vectors of the question's model and length are compared. A file must be
#: ready, as for a search by words; the join to ``attachments`` also puts its
#: row security in front of its vectors'. The first parameter is the
#: question's vector, compared in both halves. Each half is cut on its own,
#: the closest engrams at the first limit and the closest files at the
#: second, so many close files cannot push every engram out. Both are then
#: ordered together by distance, then id.
_SEMANTIC_FILES_SQL = """
    WITH question AS (SELECT {}::vector AS vector)
    SELECT closest.kind, closest.id
    FROM (
        (
        SELECT 'page' AS kind, e.engram_id AS id,
            min(e.embedding <=> question.vector) AS distance
        FROM engram_embeddings e
        JOIN engrams ON engrams.id = e.engram_id
        CROSS JOIN question
        WHERE e.model_id = {} AND e.dims = {}%s
        GROUP BY e.engram_id
        ORDER BY distance, e.engram_id
        LIMIT {}
        )
        UNION ALL
        (
        SELECT 'file', f.attachment_id, min(f.embedding <=> question.vector)
            AS distance
        FROM file_embeddings f
        JOIN attachments ON attachments.id = f.attachment_id
        CROSS JOIN question
        WHERE f.model_id = {} AND f.dims = {} AND attachments.status = {}%s
        GROUP BY f.attachment_id
        ORDER BY distance, f.attachment_id
        LIMIT {}
        )
    ) closest
    ORDER BY closest.distance, closest.id
"""

#: A quoted phrase or an excluded word. Such a query says exactly what an
#: engram must or must not hold, and a ranking by meaning would bring back
#: the very engrams it rules out. Any dash that does not follow a letter or
#: digit counts, because Postgres reads ``a - b`` and ``a(-b)`` as
#: exclusions too. That also catches ``a -> b`` and ``-5``, which only
#: costs those queries the ranking by meaning. ``check-up`` is a word.
_EXACT = re.compile(r'"|(?<!\w)-')

_SPACE_FILTER = " AND space_id = {}"
_SPACE_FILTER_WHERE = " WHERE space_id = {}"

#: Leaves every file out of a search by words, for a search of engrams alone.
_NO_FILES = " AND false"

#: How many engrams the caller can see; see :func:`_large_enough`.
# Current machine-written overviews are excluded before all candidate limits
# for recall's ordinary ranking. Edited former overviews are ordinary engrams.
_ORDINARY = " AND NOT EXISTS (SELECT 1 FROM gather_provenance gp WHERE gp.engram_id = engrams.id AND gp.version = engrams.version AND gp.space_id = engrams.space_id)"

_COUNT_SQL = "SELECT count(*) AS n FROM engrams"
_ENGRAM_SPACE_FILTER = " AND engrams.space_id = {}"
_FILE_SPACE_FILTER = " AND attachments.space_id = {}"


def _row_payload(
    row: dict, aliases: dict, passages: dict[UUID, str] | None = None
) -> dict:
    """Shape one result row for the tool payload.

    :param row: a row from the union query
    :param aliases: the caller's space-id-to-alias map
    :param passages: each engram's or file's passage, when they were asked
        for; a hit without one gets its snippet. None adds no passage.
    :returns: the fields a reader needs, keyed by kind. A file hit carries
        ``page``: the page it was found on, or None.
    """
    common = {
        "space": aliases[row["space_id"]],
        "kind": row["kind"],
        "snippet": row["snippet"],
    }
    if row["kind"] == "file":
        # Without reading, no statement gives a page.
        page = row.get("page")
        payload = {
            **common,
            "key": row["key"],
            "filename": display_name(row["filename"] or "", row["key"]),
            "page": page,
            **({"why": row["why"]} if row.get("why") else {}),
        }
    else:
        payload = {**common, "path": row["path"], "title": row["title"]}
        for key in ("replaced_by", "replaces", "why", "dreaming"):
            if row.get(key):
                payload[key] = row[key]
    if passages is not None:
        payload["passage"] = passages.get(row["id"]) or row["snippet"]
    if payload.get("dreaming", {}).get("out_of_date"):
        payload["title"] = "Out-of-date overview"
        payload["snippet"] = STALE_NOTICE
        if passages is not None:
            payload["passage"] = STALE_NOTICE
    return payload


def demote(
    ranking: list[tuple[str, UUID]],
    replaced: dict[UUID, list[UUID]],
    insertable: set[UUID],
) -> list[tuple[str, UUID]]:
    """Move replaced engrams after current ones, keeping each group's order.

    Files retain their slots during the reorder. Inserting a missing
    replacement adds a slot where its first old hit stood before demotion.

    :param ranking: the original kind and id pairs
    :param replaced: each replaced engram's terminal replacements
    :param insertable: replacements in the spaces being searched
    :returns: the adjusted ranking, or the original list when unchanged
    """
    if not replaced:
        return ranking
    engrams = [hit for hit in ranking if hit[0] == "page"]
    ordered = iter(
        [hit for hit in engrams if hit[1] not in replaced]
        + [hit for hit in engrams if hit[1] in replaced]
    )
    reordered = [
        next(ordered) if kind == "page" else (kind, row_id) for kind, row_id in ranking
    ]
    positions = {row_id: index for index, (_, row_id) in enumerate(ranking)}
    for replacement, old_hits in _replacement_insertions(
        ranking, replaced, insertable
    ).items():
        reordered.insert(positions[old_hits[0]], ("page", replacement))
    return reordered


def _replacement_insertions(
    ranking: list[tuple[str, UUID]],
    replaced: dict[UUID, list[UUID]],
    insertable: set[UUID],
) -> dict[UUID, list[UUID]]:
    """Choose missing replacements and the original hits they stand in for.

    :param ranking: the hits before demotion
    :param replaced: visible chain ends for each old hit
    :param insertable: replacements in searched spaces
    :returns: inserted ids and their old hits, in original hit order
    """
    present = {row_id for kind, row_id in ranking if kind == "page"}
    inserted: dict[UUID, list[UUID]] = {}
    for kind, old in ranking:
        ends = replaced.get(old, []) if kind == "page" else []
        if not ends or present.intersection(ends):
            continue
        replacement = next((end for end in ends if end in inserted), None)
        if replacement is None:
            replacement = next((end for end in ends if end in insertable), None)
        if replacement is not None:
            inserted.setdefault(replacement, []).append(old)
    return inserted


async def _replacement_order(
    ranking: list[tuple[str, UUID]],
    space_ids: list[UUID],
    aliases: dict[UUID, str],
    keep: frozenset[UUID] = frozenset(),
) -> tuple[list[tuple[str, UUID]], dict[UUID, dict]]:
    """Adjust one ranking and name its visible replacements in a batch.

    A replaced engram in ``keep`` holds a code typed in the question (see
    :mod:`reef.codes`): somebody who types the number of the old contract
    wants the old contract. It keeps its place and no replacement is put
    before it, but it still says what replaced it.

    :param ranking: hits already cut to the asked length
    :param space_ids: searched spaces; empty means all readable spaces
    :param aliases: the reader's names for spaces
    :param keep: replaced engrams that keep their place
    :returns: the ranking and replacement notes for old and inserted hits
    """
    replaced = await replacements(
        [row_id for kind, row_id in ranking if kind == "page"]
    )
    ends = {end for targets in replaced.values() for end in targets}
    details = (
        {
            row["id"]: row
            for row in await Engram.select(
                Engram.id, Engram.space_id, Engram.path, Engram.title
            ).where(Engram.id.is_in(list(ends | replaced.keys())))
        }
        if ends
        else {}
    )
    replaced = {
        source: [
            end
            for end in targets
            if end in details and details[end]["space_id"] in aliases
        ]
        for source, targets in replaced.items()
    }
    replaced = {source: targets for source, targets in replaced.items() if targets}
    refs = {
        row_id: {
            "space": aliases[row["space_id"]],
            "path": row["path"],
            "title": row["title"],
        }
        for row_id, row in details.items()
        if row["space_id"] in aliases
    }
    notes = {
        source: {"replaced_by": [refs[end] for end in targets]}
        for source, targets in replaced.items()
    }
    insertable = {
        end
        for end, row in details.items()
        if end in ends and (not space_ids or row["space_id"] in space_ids)
    }
    moving = {source: ends for source, ends in replaced.items() if source not in keep}
    for new, old_hits in _replacement_insertions(ranking, moving, insertable).items():
        notes.setdefault(new, {})["replaces"] = [
            refs[old] for old in old_hits if old in refs
        ]
    return demote(ranking, moving, insertable), notes


def fuse(
    lexical: list[tuple[str, UUID, bool]],
    semantic: list[tuple[str, UUID]],
    coded: frozenset[tuple[str, UUID]] = frozenset(),
) -> list[tuple[str, UUID]]:
    """Merge the keyword ranking and the meaning ranking into one.

    Reciprocal rank fusion: a row scores by its place in each ranking, not
    by the rankings' own scores, which cannot be compared. A row in both
    outranks a row at the same place in one.

    A place in the meaning ranking counts ``REEF_SEARCH_SEMANTIC_WEIGHT``
    times a place in the keyword ranking. Left at that, any engram close in meaning
    would outrank the best keyword hit that is not, and two kinds of row
    would vanish from the first results: a file or a fresh engram, which has
    no vector to be close with, and the one engram that holds the exact
    identifier somebody typed, when the model does not place it among the
    closest. Which hits are sure is decided by :data:`_RANKING_SQL`. So a keyword hit marked sure that is missing from the meaning
    ranking is taken to stand as high there as it stands by words. Being
    absent costs it nothing. A sure hit that is in the meaning ranking is
    judged by its real place, like any other.

    A keyword hit in ``coded`` holds a code typed in the question (see
    :mod:`reef.codes`). It counts in the meaning ranking at its keyword place
    or its real place, whichever is better, so the best of them comes first
    at any ``REEF_SEARCH_RRF_K``. Several keep the keyword ranking's order.

    A row is its kind and id together: an engram and a file are two rows,
    whatever their ids.

    :param lexical: kind, id and sureness of the keyword hits, best first
    :param semantic: kind and id of the engrams and files closest in
        meaning, best first
    :param coded: the keyword hits that hold a typed code
    :returns: kind and id of every row in either ranking, best first
    """
    k = get_settings().search.rrf_k
    weight = get_settings().search.semantic_weight
    place = {row: rank for rank, row in enumerate(semantic, 1)}
    score: dict[tuple[str, UUID], float] = {}
    for rank, (kind, row_id, sure) in enumerate(lexical, 1):
        by_meaning = place.pop((kind, row_id), None)
        if (kind, row_id) in coded:
            by_meaning = rank if by_meaning is None else min(by_meaning, rank)
        elif sure and by_meaning is None:
            by_meaning = rank
        score[(kind, row_id)] = 1.0 / (k + rank) + (
            weight / (k + by_meaning) if by_meaning else 0.0
        )
    for row, rank in place.items():
        score[row] = weight / (k + rank)
    # sorted() is stable, so equal scores keep the keyword ranking's order.
    return sorted(score, key=lambda key: score[key], reverse=True)


def spread[T](
    ranking: list[T], is_file: Callable[[T], bool], files_in_five: int
) -> list[T]:
    """Keep files from filling the first results, whatever their scores.

    Places are filled one by one, in blocks of five (places 1 to 5, 6 to 10,
    and so on). For each place the first row not yet placed is taken, in the
    ranking's order. If that row is a file, the current block already holds
    ``files_in_five`` files, and an engram is still unplaced, the first
    unplaced engram is taken instead. So files wait for the next block only
    while engrams remain; no place is left empty, and each kind keeps its
    own order. The function is pure: it returns a new list and changes
    nothing else.

    :param ranking: rows, best first
    :param is_file: tells whether a row is a file
    :param files_in_five: the most files in a block of five, from 0 to 5
    :returns: the same rows, with files moved back where a block was full
    """
    engrams: deque[tuple[int, T]] = deque()
    files: deque[tuple[int, T]] = deque()
    for index, row in enumerate(ranking):
        (files if is_file(row) else engrams).append((index, row))
    placed: list[T] = []
    in_block = 0
    while engrams or files:
        first_is_engram = not files or (engrams and engrams[0][0] < files[0][0])
        if first_is_engram or (engrams and in_block >= files_in_five):
            row = engrams.popleft()[1]
        else:
            row = files.popleft()[1]
            in_block += 1
        placed.append(row)
        if len(placed) % 5 == 0:
            in_block = 0
    return placed


def _is_file_row(row: dict) -> bool:
    """Tell whether a result row is a file, for :func:`spread`.

    :param row: a row with a ``kind`` column
    :returns: True for a file
    """
    return row["kind"] == "file"


def _is_file_hit(hit: tuple[str, UUID]) -> bool:
    """Tell whether a ranked kind and id is a file, for :func:`spread`.

    :param hit: kind and id
    :returns: True for a file
    """
    return hit[0] == "file"


async def _closest(
    embedded: tuple[str, list[float]],
    space_ids: list,
    files: bool,
    minimum: int = 0,
    *,
    exclude_overviews: bool = False,
) -> list[tuple[str, UUID]]:
    """Rank the caller's engrams, and with reading on their files, by meaning.

    The statement runs inside a savepoint. If it fails, for whatever
    reason, the savepoint is rolled back and the search goes on with
    keywords: a failed statement would otherwise abort the transaction and
    the person would get an error instead of results.

    :param embedded: the model's name and the query's vector
    :param space_ids: the one space to stay inside, or an empty list
    :param files: rank files by their chunks too, see
        :data:`_SEMANTIC_FILES_SQL`: up to ``REEF_SEARCH_FUSION_DEPTH``
        engrams and as many files. False runs the statement search ran
        before files had text, which keeps that many engrams.
    :param minimum: keep at least this many candidates of each kind
    :returns: kind and id of each row, closest first. Empty when the
        statement failed or nothing visible has a vector of this model.
    """
    model_id, vector = embedded
    depth = max(get_settings().search.fusion_depth, minimum)
    engram_filter = (_ENGRAM_SPACE_FILTER if space_ids else "") + (
        _ORDINARY if exclude_overviews else ""
    )
    if files:
        statement = _SEMANTIC_FILES_SQL % (
            engram_filter,
            _FILE_SPACE_FILTER if space_ids else "",
        )
        params = [
            embedding.literal(vector),
            model_id,
            len(vector),
            *space_ids,
            depth,
            model_id,
            len(vector),
            AttachmentStatus.READY.value,
            *space_ids,
            depth,
        ]
    else:
        statement = _SEMANTIC_SQL % engram_filter
        params = [model_id, len(vector), *space_ids, embedding.literal(vector), depth]
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        rows = await Engram.raw(statement, *params)
    # Broad on purpose: whatever went wrong, the search must still answer.
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning("search answers by keywords alone (%s)", type(error).__name__)
        return []
    await savepoint.release()
    if files:
        return [(row["kind"], row["id"]) for row in rows]
    return [("page", row["id"]) for row in rows]


async def _nearest(
    statement: str, params: list, owner: str, anchor: str, failed: str
) -> dict[UUID, list[str | None]]:
    """Run a statement that lists each owner's pieces closest to the query.

    Runs inside a savepoint, like :func:`_closest`. On any failure it reads
    nothing, and the caller reads its rows from their start instead.

    :param statement: :data:`_PASSAGES_SQL` or :data:`_FILE_PASSAGES_SQL`
    :param params: the statement's values
    :param owner: the column that names the engram or file
    :param anchor: the column that names the piece
    :param failed: what to log on failure, with ``%s`` for the error's class.
        A fixed text: nothing of the query or the rows goes in a log.
    :returns: the anchors of each owner's best pieces, best first
    """
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        rows = await Engram.raw(statement, *params)
    # Broad on purpose: without the best pieces, a row's start will do.
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning(failed, type(error).__name__)
        return {}
    await savepoint.release()
    best: dict[UUID, list[str | None]] = {}
    for row in rows:
        best.setdefault(row[owner], []).append(row[anchor])
    return best


async def _best_anchors(
    engram_ids: list[UUID], embedded: tuple[str, list[float]] | None, count: int
) -> dict[UUID, list[str | None]]:
    """Find each engram's pieces closest to the query.

    Runs inside a savepoint, like :func:`_closest`. On any failure the
    engrams are read from their start instead.

    :param engram_ids: the candidate engrams
    :param embedded: the model's name and the query's vector, if any
    :param count: how many pieces per engram
    :returns: the anchors of each engram's best pieces, best first
    """
    if embedded is None or not engram_ids:
        return {}
    model_id, vector = embedded
    return await _nearest(
        _PASSAGES_SQL,
        [
            embedding.literal(vector),
            [str(engram_id) for engram_id in engram_ids],
            model_id,
            len(vector),
            count,
        ],
        "engram_id",
        "section_anchor",
        "search reads engrams from their start (%s)",
    )


async def _best_chunks(
    file_ids: list[UUID], embedded: tuple[str, list[float]] | None, count: int
) -> dict[UUID, list[str | None]]:
    """Find each file's chunks closest to the query.

    One statement for every file, see :data:`_FILE_PASSAGES_SQL`. A file
    without vectors of the question's model has none. On any failure no
    file has any, and each is shown by its best page by words.

    :param file_ids: the candidate files
    :param embedded: the model's name and the query's vector, if any
    :param count: how many chunks per file
    :returns: the anchors of each file's best chunks, best first; None is
        the whole-file chunk
    """
    if embedded is None or not file_ids:
        return {}
    model_id, vector = embedded
    return await _nearest(
        _FILE_PASSAGES_SQL,
        [
            embedding.literal(vector),
            [str(file_id) for file_id in file_ids],
            model_id,
            len(vector),
            AttachmentStatus.READY.value,
            count,
        ],
        "attachment_id",
        "chunk_anchor",
        "search reads files from their start (%s)",
    )


@dataclass
class _Pages:
    """What was read of one file's pages to cut some of its chunks again.

    ``chunk_pages`` holds each wanted chunk's page and the short pages after
    it, whole. ``head`` holds the first pages, cut, for the start of the
    text, of which ``start_chars`` characters were asked for. ``count`` is
    how many pages the file has.
    """

    count: int = 0
    chunk_pages: list[tuple[int, str]] = field(default_factory=list)
    head: list[str] = field(default_factory=list)
    start_chars: int = 0

    @property
    def start(self) -> str:
        """The start of the file's text, as the whole-file chunk holds it.

        Only as long as was asked for: a page cut short is followed by the
        next, and past that length their join is not the file's text.
        """
        joined = "\n\n".join(text for text in map(str.strip, self.head) if text)
        return joined[: self.start_chars]


async def _read_pages(
    wanted: dict[UUID, set[int | None]], start_chars: int
) -> dict[UUID, _Pages]:
    """Read what some files' chunks are cut from, in one statement.

    Only the pages the wanted chunks need, see :data:`_FILE_PAGES_SQL`, so a
    file of 200 pages is not read whole for one passage. Under the caller's
    row security, like every read here. Call it inside a savepoint: it
    raises as the statement does.

    :param wanted: for each file, the pages whose chunks are wanted; None
        wants the start of the text, for the whole-file chunk
    :param start_chars: how much of the start is wanted
    :returns: what was read of each file that has pages
    """
    ids: list[str] = []
    numbers: list[int | None] = []
    for file_id, pages in wanted.items():
        for number in pages:
            ids.append(str(file_id))
            numbers.append(number)
    rows = await Engram.raw(
        _FILE_PAGES_SQL,
        start_chars,
        get_settings().embedding.piece_min_chars,
        ids,
        numbers,
    )
    read: dict[UUID, _Pages] = {}
    for row in rows:
        pages = read.setdefault(
            row["attachment_id"],
            _Pages(count=row["pages"], start_chars=start_chars),
        )
        if row["in_chunk"]:
            pages.chunk_pages.append((row["number"], row["text"]))
        if row["in_start"]:
            pages.head.append(row["text"])
    return read


def _wanted_pages(anchors: list[str | None]) -> set[int | None]:
    """Say which pages the chunks with these anchors are cut from.

    :param anchors: a file's chunk anchors; none for a file without vectors
    :returns: the page each chunk starts on; None for the whole-file chunk,
        which needs the start of the text. A file without vectors needs it
        too: the reranker then reads it by its start.
    """
    return {filechunks.page_of(anchor) for anchor in anchors} or {None}


def _file_sections(
    row: dict, pages: _Pages, anchors: list[str | None]
) -> list[sections.Section]:
    """Cut a file's chunks with these anchors out of what was read of it.

    Each comes out as it was cut for embedding, see
    :func:`reef.filechunks.page_chunks` and :func:`reef.filechunks.whole`.
    A chunk the file no longer has, read again since it was embedded, gives
    nothing.

    :param row: the file's id, filename and description
    :param pages: what :func:`_read_pages` read of it
    :param anchors: the chunks wanted, best first
    :returns: the chunks, in that order
    """
    filename, description = row["filename"] or "", row["description"] or ""
    cut = {
        chunk.anchor: chunk
        for chunk in filechunks.page_chunks(
            filename, description, pages.chunk_pages, page_count=pages.count
        )
    }
    chunks: list[sections.Section] = []
    for anchor in anchors:
        if anchor is None:
            chunks.append(filechunks.whole(filename, description, pages.start))
        elif anchor in cut:
            chunks.append(cut[anchor])
    return chunks


def _file_chunks(row: dict, pages: _Pages, anchors: list[str | None]) -> list[str]:
    """Give the texts of a file's chunks with these anchors, see :func:`_file_sections`.

    :param row: the file's id, filename and description
    :param pages: what :func:`_read_pages` read of it
    :param anchors: the chunks wanted, best first
    :returns: their texts, in that order
    """
    return [chunk.text for chunk in _file_sections(row, pages, anchors)]


@dataclass
class _Reading:
    """What phase 1 read for the reranker, before any text is cut.

    ``file_text`` says whether reading is on. With it off, a file is read by
    its name and description, as before files had text, and ``chunks`` and
    ``pages`` stay empty.
    """

    candidates: list[tuple[str, UUID]]
    anchors: dict[UUID, list[str | None]] = field(default_factory=dict)
    engrams: list[dict] = field(default_factory=list)
    files: list[dict] = field(default_factory=list)
    file_text: bool = False
    chunks: dict[UUID, list[str | None]] = field(default_factory=dict)
    pages: dict[UUID, _Pages] = field(default_factory=dict)


async def _read_candidates(
    candidates: list[tuple[str, UUID]],
    embedded: tuple[str, list[float]] | None,
    file_text: bool,
) -> _Reading:
    """Read what the reranker will be sent of each candidate.

    Everything is read under the caller's row security, so the reranker can
    only ever be sent text the caller could open anyway. The reads run in a
    savepoint: if one fails, nothing is read again, and the search answers
    in the order it had.

    Cutting the engrams into pieces, and the files into chunks, is left to
    :func:`_documents`, outside the transaction: on long engrams and files
    it takes long enough to matter.

    :param candidates: kind and id of the rows to read again, best first
    :param embedded: the model's name and the query's vector, if any
    :param file_text: whether reading is on: a file is then read by its
        chunks closest to the query, which needs its pages
    :returns: what was read; no candidates if the reads failed
    """
    engram_ids = [row_id for kind, row_id in candidates if kind == "page"]
    file_ids = [row_id for kind, row_id in candidates if kind == "file"]
    settings = get_settings()
    anchors = await _best_anchors(engram_ids, embedded, settings.rerank.passages)
    chunks = (
        await _best_chunks(file_ids, embedded, settings.rerank.passages)
        if file_text
        else {}
    )
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        engrams = (
            await Engram.raw(
                _ENGRAM_TEXT_SQL,
                [str(engram_id) for engram_id in anchors],
                settings.embedding.engram_chars,
                [str(engram_id) for engram_id in engram_ids],
            )
            if engram_ids
            else []
        )
        files = (
            await Engram.raw(
                _FILE_TEXT_SQL,
                [str(file_id) for file_id in file_ids],
                AttachmentStatus.READY.value,
            )
            if file_ids
            else []
        )
        pages = (
            await _read_pages(
                {
                    file_id: _wanted_pages(chunks.get(file_id, []))
                    for file_id in file_ids
                },
                settings.embedding.engram_chars,
            )
            if file_text and file_ids
            else {}
        )
    # Broad on purpose: without passages the search keeps its order.
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning("search keeps its order (%s)", type(error).__name__)
        return _Reading(candidates=[])
    await savepoint.release()
    return _Reading(
        candidates=candidates,
        anchors=anchors,
        engrams=list(engrams),
        files=list(files),
        file_text=file_text,
        chunks=chunks,
        pages=pages,
    )


def _file_documents(row: dict, pages: _Pages, anchors: list[str | None]) -> list[str]:
    """Give the passages the reranker reads of one file.

    Its chunks closest to the query, cut again as they were cut for
    embedding, so each carries the filename, the description and the page
    in front. A file without vectors gives what its whole-file chunk holds:
    its name, description and the start of its text. They are laid out as
    the reranker read a file before files had text, so a file without text
    reads exactly as it did then. A file whose chunks changed since it was
    embedded gives its name and description: its start was not read.

    :param row: the file's id, filename and description
    :param pages: what :func:`_read_pages` read of it
    :param anchors: its best chunks' anchors, best first
    :returns: the passages
    """
    best = _file_chunks(row, pages, anchors)
    if best:
        return best
    whole = (row["filename"], row["description"], pages.start)
    return ["\n\n".join(part for part in whole if part).strip()]


def _documents(reading: _Reading) -> tuple[list[str], list[int]]:
    """Cut what was read into the passages the reranker reads.

    An engram gives its pieces closest to the query, cut as for embedding, so
    each carries its title and heading in front. An engram without vectors
    gives its start. An engram with no text gives its title and description.
    A file gives its name and description, and with reading on its chunks
    closest to the query, see :func:`_file_documents`. Pure, so it can run
    in a thread.

    :param reading: what :func:`_read_candidates` read
    :returns: the passages, and for each the position of its candidate
    """
    texts: dict[tuple[str, UUID], list[str]] = {}
    for row in reading.engrams:
        title, body = row["title"] or "", row["body"] or ""
        description = row["description"] or summary(body)
        pieces = sections.split(title, description, body)
        if not pieces:
            label = "\n".join(part for part in (title, description) if part)
            texts[("page", row["id"])] = [label] if label else []
            continue
        by_anchor = {piece.anchor: piece.text for piece in pieces}
        texts[("page", row["id"])] = [
            by_anchor[anchor]
            for anchor in reading.anchors.get(row["id"], [])
            if anchor in by_anchor
        ] or [pieces[0].text]
    for row in reading.files:
        if reading.file_text:
            texts[("file", row["id"])] = _file_documents(
                row,
                reading.pages.get(row["id"], _Pages()),
                reading.chunks.get(row["id"], []),
            )
            continue
        texts[("file", row["id"])] = [
            f"{row['filename']}\n\n{row['description'] or ''}".strip()
        ]
    documents: list[str] = []
    owners: list[int] = []
    for position, key in enumerate(reading.candidates):
        for text in texts.get(key, []):
            documents.append(text)
            owners.append(position)
    return documents, owners


async def _read_engrams(engram_ids: list[UUID]) -> list[dict]:
    """Read what engrams' passages are cut from.

    Whole: the piece that holds the match may be anywhere in an engram.

    :param engram_ids: the engrams found
    :returns: each engram's id, title, description and body
    """
    if not engram_ids:
        return []
    ids = [str(engram_id) for engram_id in engram_ids]
    rows = await Engram.raw(
        _ENGRAM_TEXT_SQL, ids, get_settings().embedding.engram_chars, ids
    )
    return list(rows)


async def _read_best_pieces(
    engram_ids: list[UUID], embedded: tuple[str, list[float]] | None
) -> tuple[dict[UUID, str | None], list[dict]]:
    """Read what each engram's passage is cut from, and its best piece by meaning.

    The best piece is the one :func:`_best_anchors` puts first, the same
    choice the reranker reads first. An engram without vectors of the
    question's model has none; :func:`_passages` widens its snippet
    instead.

    :param engram_ids: the engrams found
    :param embedded: the model's name and the query's vector, if any
    :returns: the best anchor of each engram that has one, and the text of
        every engram
    """
    anchors = await _best_anchors(engram_ids, embedded, 1)
    best = {engram_id: found[0] for engram_id, found in anchors.items()}
    return best, await _read_engrams(engram_ids)


def _plain(text: str) -> str:
    """Return a text as a snippet is compared with a passage.

    Without the mark character, see :data:`_MARK`, and with each run of white
    space collapsed to one space.

    :param text: a snippet or a passage
    :returns: the text to compare
    """
    return " ".join(text.replace(_MARK, "").split())


#: A letter or a digit. Postgres ends a word at an underscore, so
#: "connections" is a word of "max_connections"; ``\w`` would say it is not.
_WORD = r"[^\W_]"


def _seeker(plain: str) -> re.Pattern[str]:
    """Match a plain text where it stands in a body, as whole words.

    The body keeps its own white space and mark characters, which
    :func:`_plain` drops: between two words any run of them that holds white
    space, inside a word any mark characters. Each run is taken whole, never
    given back, so a search stays linear however long a run is.

    :param plain: a snippet, plain; see :func:`_plain`
    :returns: the pattern
    """
    mark = re.escape(_MARK)
    words = (f"{mark}*+".join(map(re.escape, word)) for word in plain.split(" "))
    start = f"(?<!{_WORD})" if re.match(_WORD, plain) else ""
    end = f"(?!{_WORD})" if re.match(_WORD, plain[-1]) else ""
    return re.compile(start + rf"{mark}*+\s[\s{mark}]*+".join(words) + end)


#: What may stand inside a tag after its name: these characters, white space
#: and quoted text. In quoted text a backslash keeps the next character.
_IN_TAG = (
    r"(?:[A-Za-z0-9=\-_\#/:.&?%~ \t\n\r\f\v]++"
    r'|"(?:[^"\\]|\\.)*+"'
    r"|'(?:[^'\\]|\\.)*+')*+"
)

#: An HTML-like tag as Postgres's text parser reads one, or the start of a
#: comment. Postgres writes one space into a snippet where a tag stood, such
#: as the ``<br>`` of a Markdown table cell, so a snippet that ran over a tag
#: is not in the body as it was written.
#:
#: The pattern follows Postgres's rules and never takes more than Postgres
#: does: text that only looks like a tag (``a < b > c``, ``<2026-10-01>``,
#: ``<name@example.com>``) stays in a snippet, so it has to stay in the body
#: Reef looks in. ``tests/test_search.py`` holds the pattern against the
#: parser itself. A comment is ended by hand, see :func:`_tag_spans`.
_TAG = re.compile(
    r"<(?:"
    r"!--"  # a comment starts
    r"|(?:[A-Za-z:_]|/[A-Za-z])[\w:.\-]*+"  # a tag's name
    rf"(?:/|[ \t\n\r\f\v]{_IN_TAG})?>"  # "<br/>", or what follows the name
    rf"|(?:\?x|![Dd]){_IN_TAG}>"  # "<?xml ...>" and "<!DOCTYPE ...>"
    r")",
    re.DOTALL,
)


def _tag_spans(text: str) -> Iterator[tuple[int, int]]:
    """Find the HTML-like tags of a text, as Postgres's parser reads them.

    A comment runs from ``<!--`` to the first ``-->`` after it, and is one
    tag with everything in it. One that never ends is no comment: the tags
    after its start count by themselves. Once no ``-->`` follows, none can
    follow later either, so the text is read once however many comments
    start in it.

    :param text: a body or a passage
    :returns: where each tag starts and ends, in order
    """
    at = 0
    may_end = True
    while (found := _TAG.search(text, at)) is not None:
        start, end = found.span()
        if found.group() == "<!--":
            close = text.find("-->", end) if may_end else -1
            if close < 0:
                may_end = False
                at = start + 1
                continue
            end = close + 3
        yield start, end
        at = end


def _untagged(text: str) -> str:
    """Return a text with spaces where its HTML-like tags stood.

    Each character of a tag becomes one space, so the result is exactly as
    long as the text and a place in it is the same place in the text.

    :param text: a body or a passage
    :returns: the text without its tags; the text itself when it holds none
    """
    if "<" not in text:
        return text
    parts: list[str] = []
    at = 0
    for start, end in _tag_spans(text):
        parts += (text[at:start], " " * (end - start))
        at = end
    if not parts:
        return text
    parts.append(text[at:])
    return "".join(parts)


def _locate(plain: str, body: str) -> tuple[int, int] | None:
    """Find a plain text in a body: the first place that holds it.

    First in the body as written, see :func:`_seeker`. A snippet that ran
    over a tag is not there, so then in the body without its tags, see
    :func:`_untagged`. Either way the place is a place in the body.

    :param plain: a snippet, plain and not empty; see :func:`_plain`
    :param body: the text to look in
    :returns: where the text starts and ends in the body; None when the
        body does not hold it
    """
    seeker = _seeker(plain)
    found = seeker.search(body)
    if found is None:
        bare = _untagged(body)
        found = seeker.search(bare) if bare is not body else None
    return found.span() if found else None


def _holds(plain: str, passage: str) -> bool:
    """Tell whether a passage holds a plain text in full.

    As written, or with a space where each tag stood: that is how Postgres
    wrote the snippet the text comes from.

    :param plain: a snippet, plain; see :func:`_plain`
    :param passage: a passage
    :returns: whether the text is in the passage
    """
    return plain in _plain(passage) or plain in _plain(_untagged(passage))


def _heading_above(body: str, begin: int, title: str) -> str:
    """Return the nearest Markdown heading whose section holds a place in a body.

    When the shown text starts with a heading, that heading is shown, and only
    one above it at a higher level (fewer ``#``) still holds it: one at the
    same level or lower ended where it starts. Otherwise the nearest heading
    above holds it. When that heading repeats the title, which the passage
    already starts with, there is none to show: an earlier heading may no
    longer hold the text.

    :param body: the engram's body
    :param begin: where the passage's body text starts, at the start of a line
    :param title: the engram's title
    :returns: the heading's text; empty when there is none to show
    """
    starts = [0]
    for line in body.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    found = sections.headings(body)
    shown = next((level for number, level, _ in found if starts[number] == begin), None)
    above = [
        text
        for number, level, text in found
        if starts[number] < begin and (shown is None or level < shown)
    ]
    return above[-1] if above and above[-1] != title else ""


#: Between a passage's title and heading and the body text it shows, when
#: that text does not start at the top of the engram.
_GAP = "…\n\n"

#: Where a paragraph ends: a line break, then one or more blank lines. A blank
#: line may hold spaces, tabs or the carriage return of a Windows line end.
_PARAGRAPH_BREAK = re.compile(r"\n(?:[ \t\r]*\n)+")


def _widen(
    snippet: str,
    title: str,
    body: str,
    whole: sections.Section,
    source_start: list[int] | None = None,
) -> str:
    """Widen an engram's snippet in place into the text a passage is cut from.

    The snippet is found whole in the body, see :func:`_locate`; the first
    place that holds it. When it ends within :data:`PASSAGE_CHARS` of the
    engram's start, the text is the whole-engram piece, as the engram starts.
    Otherwise it is the title and the nearest heading that holds the shown
    text, see :func:`_heading_above`, ``…``, then the body from the start of the
    paragraph that holds the snippet, or of its line when that paragraph
    would push it past the cut. A paragraph ends at a blank line, see
    :data:`_PARAGRAPH_BREAK`.

    :param snippet: the engram's snippet
    :param title: the engram's title
    :param body: the engram's body
    :param whole: the engram's whole-engram piece, see
        :func:`reef.sections.split`
    :param source_start: optional output of the literal passage's source start
    :returns: the text; empty when the snippet is not in the body, or not
        even its line brings it within the cut
    """
    plain = _plain(snippet)
    leading = len(body) - len(body.lstrip())
    body = body.strip()
    found = _locate(plain, body) if plain else None
    if found is None:
        return ""
    start, end = found
    front = len(whole.text) - len(whole.body)
    if end <= len(whole.body) and front + end <= PASSAGE_CHARS:
        if source_start is not None:
            source_start.append(whole.source_start)
        return whole.text
    breaks = [found.end() for found in _PARAGRAPH_BREAK.finditer(body, 0, start)]
    paragraph = breaks[-1] if breaks else 0
    line = body.rfind("\n", 0, start) + 1
    for begin in (paragraph, line):
        heading = _heading_above(body, begin, title)
        head = "\n".join(part for part in (title, heading) if part)
        header = f"{head}\n\n" if head else ""
        gap = _GAP if begin else ""
        if len(header) + len(gap) + end - begin <= PASSAGE_CHARS:
            if source_start is not None:
                source_start.append(leading + begin)
            return f"{header}{gap}{body[begin:]}"
    return ""


def _by_words(
    snippet: str,
    title: str,
    body: str,
    whole: sections.Section,
    source_start: list[int] | None = None,
) -> str:
    """Give an engram's passage by words: its snippet widened in place.

    See :func:`_widen`. The last step holds every such passage to one rule:
    it holds the snippet's text in full, see :func:`_holds`, and is at most
    :data:`PASSAGE_CHARS` long. One that would not is not given, and the hit
    shows its snippet. So a passage is never less than the snippet.

    A snippet of an engram whose title matched and whose body did not marks
    nothing: it is the start of the body, and the passage the engram's start.

    :param snippet: the engram's snippet
    :param title: the engram's title
    :param body: the engram's body
    :param whole: the engram's whole-engram piece
    :param source_start: optional output of the literal passage's source start
    :returns: the passage; empty to show the snippet
    """
    passage = _widen(snippet, title, body, whole, source_start)[:PASSAGE_CHARS]
    plain = _plain(snippet)
    return passage if plain and _holds(plain, passage) else ""


def _passages(
    best: dict[UUID, str | None],
    engrams: list[dict],
    snippets: dict[UUID, str],
    starts: dict[UUID, int] | None = None,
) -> dict[UUID, str]:
    """Cut each engram's passage out of its text.

    An engram with a best piece by meaning gets that piece, cut to its start,
    as the reranker reads it. The piece carries its title and heading in
    front, see :func:`reef.sections.split`.

    Any other engram gets its snippet widened in place, see
    :func:`_by_words`. That is every engram in a search without vectors, an
    engram without vectors yet, and an engram edited since it was embedded,
    whose piece closest in meaning may be gone. When widening gives nothing,
    or the engram has no text, it gets no passage, and shows its snippet.

    Pure, so it can run in a thread.

    :param best: the best anchor by meaning of each engram that has one
    :param engrams: the engrams' text, as :func:`_read_engrams` read it
    :param snippets: each engram's snippet
    :param starts: optional output of selected pieces' exact source starts
    :returns: each engram's passage, at most :data:`PASSAGE_CHARS` long
    """
    passages: dict[UUID, str] = {}
    for row in engrams:
        title, body = row["title"] or "", row["body"] or ""
        pieces = sections.split(title, row["description"] or summary(body), body)
        text = ""
        if row["id"] in best:
            anchor = best[row["id"]]
            selected = next((piece for piece in pieces if piece.anchor == anchor), None)
            if selected is not None:
                text = selected.text
                if starts is not None:
                    starts[row["id"]] = selected.source_start
                if get_settings().search.parts and len(body) > parts.LONG_CHARS:
                    # Preserve the contextual piece format. A word match near
                    # the tail of a merged piece may need a later window.
                    snippet = _plain(snippets.get(row["id"]) or "")
                    match = _locate(snippet, selected.body) if snippet else None
                    if match and not _holds(snippet, text[:PASSAGE_CHARS]):
                        front = selected.text[: len(selected.text) - len(selected.body)]
                        available = max(0, PASSAGE_CHARS - len(front) - len(_GAP))
                        begin = max(0, match[1] - available)
                        # Prefer the paragraph containing the match when it fits.
                        paragraph = selected.body.rfind("\n\n", 0, match[0]) + 2
                        if match[1] - paragraph <= available:
                            begin = max(begin, paragraph)
                        text = front + _GAP + selected.body[begin : begin + available]
                        # The piece map identifies the occurrence, so repeated
                        # snippets elsewhere cannot redirect the selected hit.
                        source = _locate(snippet, body[selected.source_start :])
                        if starts is not None and source:
                            starts[row["id"]] = selected.source_start + source[0]
        if not text and pieces:
            located: list[int] = []
            text = _by_words(
                snippets.get(row["id"]) or "", title, body, pieces[0], located
            )
            if text and located and starts is not None:
                starts[row["id"]] = located[0]
        if text:
            passages[row["id"]] = text[:PASSAGE_CHARS]
    return passages


def _snippets(rows: list[dict]) -> dict[UUID, str]:
    """Return each engram hit's snippet.

    :param rows: result rows of a search
    :returns: the snippet of each engram among them
    """
    return {row["id"]: row["snippet"] for row in rows if row["kind"] == "page"}


async def _read_files(
    nearest: dict[UUID, list[str | None]],
) -> tuple[list[dict], dict[UUID, _Pages]]:
    """Read what each file's passage is cut from: its name, description and pages.

    One statement for the files, one for the pages their closest chunks
    need, in a savepoint: on any failure nothing is read, and each file's
    passage is its snippet. Each closest chunk is read whole, the
    whole-file chunk too: its start up to ``REEF_EMBEDDING_ENGRAM_CHARS``,
    since the passage may be cut from anywhere in it, see
    :func:`_file_passage`.

    :param nearest: the closest chunks of the files found that have one
    :returns: the files' id, filename and description, and what was read of
        their pages
    """
    if not nearest:
        return [], {}
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        files = await Engram.raw(
            _FILE_TEXT_SQL,
            [str(file_id) for file_id in nearest],
            AttachmentStatus.READY.value,
        )
        pages = await _read_pages(
            {
                file_id: _wanted_pages(anchors[:1])
                for file_id, anchors in nearest.items()
            },
            get_settings().embedding.engram_chars,
        )
    # Broad on purpose: without its text, a file's snippet will do.
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning("search shows files by their snippet (%s)", type(error).__name__)
        return [], {}
    await savepoint.release()
    return list(files), pages


def _closest_file_chunks(
    nearest: dict[UUID, list[str | None]],
    files: list[dict],
    pages: dict[UUID, _Pages],
) -> dict[UUID, sections.Section]:
    """Cut each file's closest chunk out of what was read, as the reranker reads it.

    The chunk carries the filename, the description and its page in front,
    see :func:`_file_sections`. A file read again since it was embedded may no
    longer have that chunk; it gets none, and so does a chunk whose text is
    only white space. Pure. It cuts only the pages that were read for each
    found file's closest chunk, so it runs inside the transaction that read
    the files, where the chunks' words are marked next.

    :param nearest: each file's closest chunks, best first
    :param files: the files' id, filename and description
    :param pages: what :func:`_read_pages` read of them
    :returns: each file's closest chunk
    """
    chunks: dict[UUID, sections.Section] = {}
    for row in files:
        found = _file_sections(
            row, pages.get(row["id"], _Pages()), nearest[row["id"]][:1]
        )
        if found and found[0].text.strip():
            chunks[row["id"]] = found[0]
    return chunks


def _file_passage(chunk: sections.Section, headline: str | None) -> str:
    """Cut a file's passage out of its closest chunk, around the question's words.

    A chunk of at most :data:`PASSAGE_CHARS` characters is the passage. So
    is the chunk's start when the headline is missing or marks nothing (it
    holds no :data:`_MARK`), when its text is not found whole in the chunk's
    body (see :func:`_locate`; the first place that holds it), when it ends
    within :data:`PASSAGE_CHARS` of the chunk's start, and when not even its
    line brings it within the cut.

    Otherwise the passage is the chunk's context lines, :data:`_GAP`, then
    the body from the start of the paragraph that holds the headline, or of
    its line when that paragraph would push it past the cut, see
    :data:`_PARAGRAPH_BREAK`; without trailing white space, cut to
    :data:`PASSAGE_CHARS`. It is held to one rule: it holds the headline's
    text in full, see :func:`_holds`. One that would not gives the chunk's
    start instead.

    Pure, so it can run in a thread.

    :param chunk: the file's closest chunk
    :param headline: what Postgres marked of the chunk's body, see
        :data:`_CHUNK_HEADLINES_SQL`; None when none was asked for or the
        statement failed
    :returns: the passage, at most :data:`PASSAGE_CHARS` long. The chunk's
        start is its text without the trailing white space a file without
        text leaves, cut to that length.
    """
    start = chunk.text.rstrip()[:PASSAGE_CHARS]
    plain = _plain(headline or "")
    if not plain or _MARK not in (headline or ""):
        return start
    body = chunk.body
    found = _locate(plain, body)
    if found is None:
        return start
    begin_at, end = found
    front = len(chunk.text) - len(body)
    if front + end <= PASSAGE_CHARS:
        return start
    breaks = [ends.end() for ends in _PARAGRAPH_BREAK.finditer(body, 0, begin_at)]
    paragraph = breaks[-1] if breaks else 0
    line = body.rfind("\n", 0, begin_at) + 1
    header = chunk.text[:front]
    for begin in (paragraph, line):
        gap = _GAP if begin else ""
        if len(header) + len(gap) + end - begin <= PASSAGE_CHARS:
            passage = f"{header}{gap}{body[begin:]}".rstrip()[:PASSAGE_CHARS]
            return passage if _holds(plain, passage) else start
    return start


def _file_passages(
    chunks: dict[UUID, sections.Section], headlines: dict[UUID, str]
) -> dict[UUID, str]:
    """Cut each file's passage out of its closest chunk, see :func:`_file_passage`.

    Pure, so it can run in a thread.

    :param chunks: each file's closest chunk
    :param headlines: what Postgres marked of the long chunks' bodies
    :returns: each file's passage, at most :data:`PASSAGE_CHARS` long
    """
    return {
        file_id: _file_passage(chunk, headlines.get(file_id))
        for file_id, chunk in chunks.items()
    }


async def _chunk_headlines(
    query: str, chunks: dict[UUID, sections.Section]
) -> dict[UUID, str]:
    """Ask Postgres which words of the question each long chunk's body holds.

    Only a chunk longer than :data:`PASSAGE_CHARS` needs it; when none is,
    no statement is sent. One statement for all, see
    :data:`_CHUNK_HEADLINES_SQL`, in a savepoint of the transaction that read
    the files, like :func:`_closest`. It reads no table. On any failure the
    savepoint is rolled back, it gives nothing, and each passage is its
    chunk's start.

    :param query: the search text
    :param chunks: each file's closest chunk
    :returns: the headline of each long chunk's body
    """
    long = [
        (file_id, chunk.body)
        for file_id, chunk in chunks.items()
        if len(chunk.text.rstrip()) > PASSAGE_CHARS
    ]
    if not long:
        return {}
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        rows = await Engram.raw(
            _QUERY_SQL + _CHUNK_HEADLINES_SQL,
            query,
            query,
            [body for _, body in long],
        )
    # Broad on purpose: without the headlines, a chunk's start will do.
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning(
            "search cuts files' passages from their start (%s)",
            type(error).__name__,
        )
        return {}
    await savepoint.release()
    return {long[row["n"] - 1][0]: row["headline"] for row in rows}


def _passage_payloads(
    rows: list[dict],
    aliases: dict,
    found: dict,
    texts: list[dict],
    query: str = "",
    starts: dict[UUID, int] | None = None,
) -> list[dict]:
    """Describe how much of each authorized engram a passage contains.

    Only passage callers get these fields. Plain search and brief retain
    their existing payloads; files do too. Whitespace normalization ignores
    presentation differences while preserving words, values and punctuation.

    :param rows: ranked result rows
    :param aliases: the caller's space aliases
    :param found: selected passages by id
    :param texts: full bodies already read under the caller's row security
    :param query: original question, for optional literal matching-part refs
    :param starts: selected semantic pieces' source starts
    :returns: passage payloads with body length and explicit completeness
    """
    bodies = {row["id"]: row["body"] or "" for row in texts}
    result = []
    for row in rows:
        hit = _row_payload(row, aliases, found)
        if row["kind"] == "page" and row["id"] in bodies:
            body = bodies[row["id"]]
            hit["engram_chars"] = len(body)
            hit["passage_is_partial"] = bool(body.strip()) and (
                " ".join(body.split()) not in " ".join(hit["passage"].split())
            )
            if (
                get_settings().search.parts
                and len(body) > parts.LONG_CHARS
                and hit["passage_is_partial"]
            ):
                _part_payload(hit, body, query, (starts or {}).get(row["id"]))
        result.append(hit)
    return result


def _part_payload(
    hit: dict, body: str, query: str, source_start: int | None = None
) -> None:
    """Attach a source-bound ref without changing a long hit's passage.

    Semantic pieces carry their own start through section splitting. Lexical
    passages are located using the same normalized source locator as search.

    :param hit: authorized long-engram hit, updated in place
    :param body: its already-read body
    :param query: original query, retained for the shared shaping interface
    :param source_start: selected piece's own start, never a repeated tail
    """
    if not hit["path"].endswith(".md"):
        return
    if source_start is None:
        # A fallback snippet has no widening coordinates. Only its complete
        # text may locate it; a short suffix can belong to another section.
        passage = hit["passage"].strip()
        at = body.find(passage) if passage else -1
        plain = _plain(passage)
        span = (
            (at, at + len(passage))
            if at >= 0
            else (_locate(plain, body) if plain else None)
        )
        if span is None:
            return
        source_start = span[0]
    start = source_start
    end = min(len(body), start + PASSAGE_CHARS)
    document = parts.Document(body)
    base = f"{hit['space']}/{hit['path']}"
    left, right = document.around(start, end)
    hit.update(
        heading_path=document.heading_path(start, hit.get("title") or ""),
        part_ref=document.ref(base, left, right),
    )


async def _payloads(
    rows: list[dict],
    aliases: dict,
    passages: bool,
    best: dict[UUID, str | None],
    texts: list[dict],
    chunks: dict[UUID, sections.Section] | None = None,
    headlines: dict[UUID, str] | None = None,
    query: str = "",
) -> list[dict]:
    """Shape the result rows, each with its passage when passages were asked for.

    Passages are cut in a thread, like the reranker's: cutting long engrams
    would hold up every other request. A file's passage is cut from its
    closest chunk around what Postgres marked of it, see
    :func:`_file_passages`.

    :param rows: the result rows, best first
    :param aliases: the caller's space-id-to-alias map
    :param passages: whether passages were asked for
    :param best: the best anchor by meaning of each engram that has one
    :param texts: the engrams' text, as :func:`_read_engrams` read it
    :param chunks: each found file's closest chunk, see
        :func:`_closest_file_chunks`
    :param headlines: what Postgres marked of the long ones, see
        :func:`_chunk_headlines`
    :param query: the original question for literal matching-part refs
    :returns: one payload per row, see :func:`_row_payload`
    """
    if not passages:
        return [_row_payload(row, aliases) for row in rows]
    starts: dict[UUID, int] = {}
    found = (
        await workload.run_thread(_passages, best, texts, _snippets(rows), starts)
        if texts
        else {}
    )
    if chunks:
        found |= await workload.run_thread(_file_passages, chunks, headlines or {})
    return await workload.run_thread(
        _passage_payloads, rows, aliases, found, texts, query, starts
    )


async def _chosen_rows(
    query: str,
    chosen: list[tuple[str, UUID]],
    file_text: bool,
    nearest: dict[UUID, list[str | None]],
) -> list[dict]:
    """Read the result rows of the hits the search chose, in their order.

    They pass through the same joins as a keyword hit, so row security
    decides once more what is shown.

    :param query: the search text
    :param chosen: kind and id of each hit, best first
    :param file_text: whether reading is on. A file hit then names the page
        its passage comes from: its closest chunk's page, None for the
        whole-file chunk, and for a file without vectors its best page by
        words.
    :param nearest: each file's closest chunks, best first
    :returns: the rows
    """
    kinds = [kind for kind, _ in chosen]
    ids = [str(row_id) for _, row_id in chosen]
    if not file_text:
        return await Engram.raw(
            _QUERY_SQL + _CHOSEN_SQL + _CHOSEN_RESULTS_SQL, query, query, kinds, ids
        )
    closest = [kind == "file" and row_id in nearest for kind, row_id in chosen]
    pages = [
        filechunks.page_of(nearest[row_id][0]) if has_chunk else None
        for (_, row_id), has_chunk in zip(chosen, closest, strict=True)
    ]
    return await Engram.raw(
        _QUERY_SQL + _CHOSEN_PAGES_SQL + _CHOSEN_PAGE_RESULTS_SQL,
        query,
        query,
        kinds,
        ids,
        pages,
        closest,
    )


def reorder(
    ranking: list[tuple[str, UUID]],
    count: int,
    owners: list[int],
    scores: list[float],
) -> list[tuple[str, UUID]]:
    """Put the first ``count`` rows of a ranking in the reranker's order.

    A row scores by its best passage. A candidate the reranker read nothing
    of keeps its own place. Rows past ``count`` keep their order and follow.

    :param ranking: kind and id of every row, best first
    :param count: how many rows were candidates
    :param owners: for each passage, the position of its row
    :param scores: for each passage, the reranker's score
    :returns: the ranking, reordered
    """
    best: dict[int, float] = {}
    for position, score in zip(owners, scores, strict=True):
        best[position] = max(best.get(position, score), score)
    read = iter(sorted(best, key=lambda position: (-best[position], position)))
    # A candidate the reranker read nothing of keeps its own place; the
    # ones it read fill the other places in its order.
    order = [
        position if position not in best else next(read) for position in range(count)
    ]
    return [ranking[position] for position in order] + ranking[count:]


async def _large_enough(space_ids: list, exclude_overviews: bool = False) -> bool:
    """Say whether the memory searched is large enough to rerank.

    Counts the engrams the caller can see, in the one space searched if there
    is one. Row security does the counting, so nobody else's engrams count.

    :param space_ids: the one space searched, or an empty list
    :returns: True when there are at least ``REEF_RERANK_MIN_ENGRAMS`` engrams
    """
    least = get_settings().rerank.min_engrams
    if least == 0:
        return True
    count_sql = _COUNT_SQL + (_SPACE_FILTER_WHERE if space_ids else "")
    if exclude_overviews:
        count_sql = (
            _COUNT_SQL
            + " WHERE true"
            + (_SPACE_FILTER if space_ids else "")
            + _ORDINARY
        )
    rows = await Engram.raw(count_sql, *space_ids)
    return rows[0]["n"] >= least


async def _record(log_it: bool, principal: Principal, query: str, rows: list) -> None:
    """Record the search in the person's search log, if asked to.

    :param log_it: whether the caller asked for logging
    :param principal: the person who searched
    :param query: the search text
    :param rows: the result rows
    """
    if log_it:
        await searchlog.record(
            principal, query, [row["id"] for row in rows if row["kind"] == "page"]
        )


async def _lift_order(
    principal: Principal,
    ranking: list[tuple[str, UUID]],
    aliases: dict[UUID, str],
    earlier: list[list[UUID]] | None,
    preferences: MemorySettings,
    exclude_overviews: bool = False,
    generated_edges: bool = False,
    activation: bool = True,
) -> tuple[list[tuple[str, UUID]], dict[UUID, dict]]:
    """Lift matches and name their sources inside the search's transaction.

    Any failure rolls back the savepoint and keeps the input order. The
    caller enters here only with a switch on and a question that is not exact.

    :param principal: the armed reader
    :param ranking: at most fifty candidates, after any reranker and file spread
    :param aliases: the reader's names for their spaces
    :param earlier: supplied history, or None to read this session's log
    :param preferences: this search's resolved per-account choices
    :param activation: let the reader's own use lift, when the server switch is on
    :returns: the order and notes for engrams that rose
    """
    settings = get_settings().search
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        primed: dict[UUID, float] = {}
        if preferences.priming:
            if earlier is None:
                session_id = usage.current_session_id()
                earlier = (
                    await searchlog.earlier_results(principal, session_id)
                    if session_id
                    else []
                )
            if exclude_overviews and earlier:
                ordinary = {
                    r["id"]
                    for r in await Engram.raw(
                        "SELECT id FROM engrams WHERE true" + _ORDINARY
                    )
                }
                earlier = [[i for i in batch if i in ordinary] for batch in earlier]
            primed = lifting.primed_weights(earlier)
        linked: dict[UUID, float] = {}
        origins: dict[UUID, dict[UUID, float]] = {}
        if preferences.spreading:
            sources = {
                row_id: 1 / place
                for place, (kind, row_id) in enumerate(
                    ranking[: lifting.SPREAD_SOURCES], 1
                )
                if kind == "page"
            }
            for row_id, weight in primed.items():
                sources[row_id] = sources.get(row_id, 0.0) + weight
            neighbours, closed = (
                await links.neighbourhood(list(sources), exclude_generated=True)
                if generated_edges
                else await links.neighbourhood(list(sources))
            )
            linked, origins = lifting.linked_weights(sources, neighbours, closed)
        used: dict[UUID, float] | None = None
        if activation and settings.activation:
            used = {}
            for subject, wanted in (("engram", "page"), ("file", "file")):
                used |= await usage.current_activations(
                    principal,
                    [row_id for kind, row_id in ranking if kind == wanted],
                    subject,
                )
        ordered, reasons = lifting.lift(
            ranking,
            primed,
            linked,
            origins,
            priming_lift=settings.priming_lift,
            spreading_lift=settings.spreading_lift,
            activation=used,
            activation_lift=settings.activation_lift,
        )
        source_ids = {source for why in reasons.values() for source in why.linked_from}
        details = (
            {
                row["id"]: {"space": aliases[row["space_id"]], "path": row["path"]}
                for row in await Engram.select(
                    Engram.id, Engram.space_id, Engram.path
                ).where(Engram.id.is_in(list(source_ids)))
                if row["space_id"] in aliases
            }
            if source_ids
            else {}
        )
        notes: dict[UUID, dict] = {}
        for row_id, why in reasons.items():
            note = {"place_by_match": why.place_by_match}
            if why.primed:
                note["primed"] = True
            if why.used_before:
                note["used_before"] = True
            refs = [details[source] for source in why.linked_from if source in details]
            if refs:
                note["linked_from"] = refs
            notes[row_id] = note
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning("search lift keeps the match order (%s)", type(error).__name__)
        return ranking, {}
    await savepoint.release()
    return ordered, notes


async def _search_tagged(
    principal: Principal,
    query: str,
    words: str,
    tags: list[str],
    space: str | None,
    limit: int,
    *,
    log: bool,
    passages: bool,
    files: bool,
    exclude_overviews: bool,
    file_text: bool,
) -> list[dict]:
    """Search among the engrams and files that have certain tags.

    Such a search says exactly what a result must hold, as a quoted phrase
    does. So it stays with the words: no ranking by meaning, no reranker, no
    lift, and no replacement brought in that lacks the tag.

    :param principal: the reader, whose transaction this must run in
    :param query: the search as typed, for the search log
    :param words: the search without its tags; empty lists all, newest first
    :param tags: the tags, in lower case, which must all be there
    :param space: one space by the reader's name for it, or None for all
    :param limit: the most results
    :param log: record the search
    :param passages: give each hit a passage
    :param files: False leaves files out
    :param exclude_overviews: leave current machine-written overviews out
    :param file_text: read the text of files too
    :raises AccessDenied: when ``space`` names no space of the reader's
    :returns: one dict per hit, as :func:`search_engrams`
    """
    aliases = await alias_map(principal)
    space_ids = [(await resolve_space(principal, space)).id] if space else []
    scope = (_SPACE_FILTER if space_ids else "") + TAG_FILTER
    values = [*space_ids, tags]
    filters = {
        "engram_filter": scope + (_ORDINARY if exclude_overviews else ""),
        "file_filter": scope if files else scope + _NO_FILES,
    }
    if words:
        hits_sql = _PAGE_HITS_SQL if file_text else _HITS_SQL
        found = await Engram.raw(
            _QUERY_SQL + hits_sql.format(**filters) + _KEYWORD_RANKING_SQL,
            *_hits_params(words, values, limit, file_text),
        )
    else:
        found = await Engram.raw(
            _TAGGED_SQL.format(**filters),
            *values,
            AttachmentStatus.READY.value,
            *values,
            limit,
        )
    hits = [(row["kind"], row["id"]) for row in found]
    ranking, notes = await _replacement_order(hits, space_ids, aliases)
    ranking = [hit for hit in ranking if hit in hits]
    if file_text:
        ranking = spread(ranking, _is_file_hit, get_settings().search.files_in_five)
    ranking, overviews = await _gather_order(ranking[:limit], aliases)
    rows = await _chosen_rows(words, ranking, file_text, {}) if ranking else []
    for row in rows:
        if row["id"] in overviews:
            row["dreaming"] = overviews[row["id"]]
        if row["kind"] == "page" and row["id"] in notes:
            row.update(notes[row["id"]])
    await _record(log, principal, query, rows)
    engram_ids = [row["id"] for row in rows if row["kind"] == "page"]
    texts = await _read_engrams(engram_ids) if passages else []
    return await _payloads(rows, aliases, passages, {}, texts, query=words)


async def _search_engrams(
    principal: Principal,
    query: str,
    space: str | None = None,
    limit: int = 10,
    *,
    log: bool = False,
    semantic: bool = True,
    rerank: bool = True,
    passages: bool = False,
    files: bool = True,
    earlier: list[list[UUID]] | None = None,
    exclude_overviews: bool = False,
    recall: bool = False,
    activation: bool = True,
) -> list[dict]:
    """Search every engram and described file the caller can see, best match first.

    **By words.** ``websearch_to_tsquery`` parses the query, so plain
    words, quoted phrases, and ``-exclusions`` all work and malformed input
    cannot raise. An engram need not hold every word: engrams that do come
    first, then engrams holding some of them. A query with an exclusion is
    the exception and stays strict. See :data:`_QUERY_SQL`.
    Files match on filename and description, and with reading on
    (``REEF_FILE_TEXT``) on any of their pages; a file counts once, by its
    best match. Only files whose bytes landed (status ``ready``) appear,
    because a hit the reader cannot open reads as reef losing their file.

    **By meaning.** Where there is an embedding service, the query is
    embedded and the engrams closest to it are merged in, see :func:`fuse`.
    An engram can then be found that shares no word with the query, so a
    search with vectors rarely comes back empty. With reading on, files are
    ranked by meaning too, each by its closest chunk, so a photo is found by
    the meaning of its description. With it off, files are found by words
    only.

    **Read again.** Where there is a reranker, and the memory searched
    holds at least ``REEF_RERANK_MIN_ENGRAMS`` engrams, the first
    ``REEF_RERANK_CANDIDATES`` results are read next to the query and put
    in its order, see :mod:`reef.rerank`.

    A query with a quoted phrase or an exclusion is neither merged, read
    again nor lifted: it stays exact.

    **Tags.** A word also finds what has it in a tag. ``#tag`` keeps only what
    has exactly that tag, see :func:`_search_tagged`.

    **Room for engrams.** With reading on, engrams and files are taken as
    candidates each on their own, by words and by meaning, so files that
    rank higher cannot push every engram out. Every five results then hold
    at most ``REEF_SEARCH_FILES_IN_FIVE`` files while engrams remain, see
    :func:`spread`: after the fusion or the keyword ranking, again after
    the reranker, and on the rows of a search by words alone.

    **Session and links.** With priming or spreading on, lift the first 50
    matches after the reranker and its file spread, before replacements.
    Recent results from this person's session give primed weight. Readable
    links from good matches pass weight for two rounds. Each share uses a
    fixed reference and is capped at one, so age and match place still count.
    With ``REEF_SEARCH_ACTIVATION`` on, the reader's own activation of an
    engram, computed now from their usage log, gives a third bounded share,
    see :func:`reef.lifting.used_share`. An engram they never used gets none.
    Only engrams can rise; files keep their slots and no new match enters.
    Fetch at least 50 candidates, or the asked length when larger, and keep
    any tail behind the lifted prefix. Empty rankings skip the stage.
    With every switch off, the original statements and cut stay. The stage's
    reads use a savepoint; a failure keeps the match order and gives no notes.

    **Never slow because of a model.** The search embeds the query first,
    then reads in one short transaction, then asks the reranker, then reads
    the results in a second short transaction. When passages are asked
    for, the second also reads what they are cut from and has Postgres mark
    the question's words in long file chunks; the passages themselves are
    cut after it, in a thread. No database connection waits on a model.
    Called inside a transaction, it runs in that one.

    **Replacements.** Cut to the asked length, then move replaced engram
    hits after current ones. A hit's readable chain ends are named in
    ``replaced_by``. If none is present, insert the first end in a searched
    space at the old hit's original place, with ``replaces`` naming the hits
    it stands in for. Spread files again and cut again;
    an inserted replacement can push its old hit out. A failed replacement
    query keeps the original order and adds no notes.

    Only an engram whose final place is better than its place before the
    lift carries ``why``. It names any priming, any use by the reader
    (``used_before``) and up to three direct link neighbours that passed it
    weight, strongest first.

    Search never fails because of the embedding service, reranker or lift.
    Without them, or when they are slow or down, the answer is the order
    it had without them.

    :param principal: the authenticated person
    :param query: words to search for
    :param space: restrict to one space by its alias; all spaces when None
    :param limit: maximum results, clamped to a sane ceiling
    :param log: record the search in the person's search log. Set by the
        tools a person's assistant calls, not by scripts. See
        :mod:`reef.searchlog`, which records nothing unless switched on.
    :param semantic: allow the ranking by meaning when the account permits it.
        False measures keyword search alone.
    :param rerank: let the reranker reorder results when the account permits it
        and there
        is one. False measures the search without it.
    :param passages: give each hit a ``passage`` too: its piece or chunk
        closest to the query, as the reranker reads it, cut to
        :data:`PASSAGE_CHARS` characters. It uses the query's vector the
        search already has, so the query is still embedded once. A file's
        chunk longer than that is cut around the fragment Postgres marks in
        its body: its context lines, then the text from the paragraph or
        line that holds the fragment. The passage holds the whole fragment,
        or it is the chunk's start, as before: when nothing is marked, the
        fragment is not found, it already lies within the cut, or it would
        not fit. See :func:`_file_passage`. Every other
        engram gets its snippet widened in place: an engram without vectors,
        any engram in a search without them, and one edited since it was
        embedded. The passage is the engram's start when the snippet ends
        within the cut. Otherwise it is the title, the nearest heading above,
        and the text from the start of the snippet's paragraph, or of its
        line when the paragraph is too long. Such a passage always holds the
        snippet's text; when it could not, the passage is the snippet. See
        :func:`_by_words`. A file without vectors gets its snippet, and so
        does every file with reading off.
    :returns: one dict per hit — engrams carry path and title, files key,
        filename and ``page``; both carry the space alias, kind, and a
        snippet. ``page`` always says where the file's passage comes from:
        the page of its closest chunk, None when that is the whole-file
        chunk, and for a file without vectors its best page by words, else
        None. A file's snippet comes from that page.
    :param files: False searches engrams alone, so no file takes the place
        of an engram. True, the default, searches files beside engrams.
    :param earlier: earlier results, newest search first, each best engram
        first. When supplied, the search log is not read. None uses the
        current session, when priming is on. With both switches off this
        argument changes nothing.
    :param activation: False keeps the reader's own use out of the lift, for
        a caller that records what it returns as use. True follows
        ``REEF_SEARCH_ACTIVATION``.
    :raises AccessDenied: when ``space`` names no space of the caller's
    """
    # Postgres text cannot hold a NUL byte, and one in a parameter fails the
    # whole statement rather than matching nothing.
    query = query.replace("\x00", "").strip()
    if not query:
        return []
    settings = get_settings()
    limit = max(1, min(limit, settings.search.max_results))
    exact = _EXACT.search(query) is not None
    preferences = await for_search(principal)
    if "#" in query:
        async with transaction_scope():
            await arm(principal)
            words, tags = await read_query(query)
            if tags:
                return await _search_tagged(
                    principal,
                    query,
                    words,
                    tags,
                    space,
                    limit,
                    log=log,
                    passages=passages,
                    files=files,
                    exclude_overviews=exclude_overviews,
                    file_text=preferences.file_text,
                )
    lift_on = not exact and (
        preferences.priming
        or preferences.spreading
        or (activation and settings.search.activation)
    )
    file_text = preferences.file_text
    files_in_five = settings.search.files_in_five
    embedded = (
        await embedding.embed_question(query)
        if semantic and preferences.semantic and not exact
        else None
    )
    reread = rerank and preferences.rerank and not exact and reranking.wanted()
    # Rows that hold a code typed in the question; only the fused route has them.
    coded: frozenset[tuple[str, UUID]] = frozenset()
    reading = _Reading(candidates=[])
    gather_notes = {}
    async with transaction_scope():
        aliases = await alias_map(principal)
        space_filter = ""
        space_ids: list = []
        if space is not None:
            target = await resolve_space(principal, space)
            space_filter = _SPACE_FILTER
            space_ids = [target.id]
        has_overviews = await gather_exists(
            list(aliases) if preferences.spreading else space_ids or list(aliases)
        )
        paired = recall and has_overviews
        if not paired:
            hits_sql = _QUERY_SQL + (_PAGE_HITS_SQL if file_text else _HITS_SQL).format(
                engram_filter=space_filter + (_ORDINARY if exclude_overviews else ""),
                file_filter=space_filter if files else space_filter + _NO_FILES,
            )
            if reread:
                reread = await _large_enough(space_ids, exclude_overviews)
            closest = (
                await _closest(
                    embedded,
                    space_ids,
                    file_text and files,
                    max(limit, lifting.CANDIDATES) if lift_on else 0,
                    exclude_overviews=exclude_overviews,
                )
                if embedded
                else []
            )
            words_only = not closest and not reread and not lift_on
            if words_only:
                # With both lifts off, keep the original keyword statement and cut.
                rows = await Engram.raw(
                    hits_sql + (_PAGE_RESULTS_SQL if file_text else _RESULTS_SQL),
                    *_hits_params(query, space_ids, limit, file_text),
                )
                if file_text:
                    rows = spread(rows, _is_file_row, files_in_five)
                rows = rows[:limit]
                ranking, notes = await _replacement_order(
                    [(row["kind"], row["id"]) for row in rows], space_ids, aliases
                )
                if has_overviews and not exclude_overviews:
                    ranking, gather_notes = await _gather_order(ranking, aliases)
                by_id = {(row["kind"], row["id"]): row for row in rows}
                missing = [hit for hit in ranking if hit not in by_id]
                if missing:
                    by_id.update(
                        {
                            (row["kind"], row["id"]): row
                            for row in await _chosen_rows(query, missing, file_text, {})
                        }
                    )
                rows = [by_id[hit] for hit in ranking if hit in by_id]
                for row in rows:
                    if row["id"] in gather_notes:
                        row["dreaming"] = gather_notes[row["id"]]
                    if row["kind"] == "page" and row["id"] in notes:
                        row.update(notes[row["id"]])
                if file_text:
                    # Up to the limit of each kind: spread, then cut.
                    rows = spread(rows, _is_file_row, files_in_five)
                rows = rows[:limit]
                await _record(log, principal, query, rows)
                engram_ids = [row["id"] for row in rows if row["kind"] == "page"]
                texts = await _read_engrams(engram_ids) if passages else []
            elif closest:
                model_id, vector = embedded
                typed = codes(query) if preferences.codes_first else []
                keyword = await Engram.raw(
                    hits_sql + (_RANKING_CODES_SQL if typed else _RANKING_SQL),
                    *_hits_params(
                        query,
                        space_ids,
                        max(
                            limit,
                            settings.search.fusion_depth,
                            lifting.CANDIDATES if lift_on else 0,
                        ),
                        file_text,
                    ),
                    len(query.split()) <= settings.search.sure_words,
                    model_id,
                    len(vector),
                    *([" or ".join(typed)] * 2 if typed else []),
                )
                coded = frozenset(
                    (row["kind"], row["id"])
                    for row in keyword
                    if typed and row["holds_code"]
                )
                ranking = fuse(
                    [(row["kind"], row["id"], row["sure"]) for row in keyword],
                    closest,
                    coded,
                )
            else:
                keyword = await Engram.raw(
                    hits_sql + _KEYWORD_RANKING_SQL,
                    *_hits_params(
                        query,
                        space_ids,
                        max(limit, lifting.CANDIDATES)
                        if lift_on
                        else max(limit, settings.rerank.candidates),
                        file_text,
                    ),
                )
                ranking = [(row["kind"], row["id"]) for row in keyword]
            if file_text and not words_only:
                ranking = spread(ranking, _is_file_hit, files_in_five)
            if lift_on:
                ranking = ranking[: max(limit, lifting.CANDIDATES)]
            if reread and len(ranking) > 1:
                reading = await _read_candidates(
                    ranking[: get_settings().rerank.candidates], embedded, file_text
                )
    if paired:
        return await _paired_recall(
            principal,
            query,
            limit,
            aliases,
            space_ids,
            embedded,
            preferences,
            lift_on,
            reread,
            files,
            earlier,
            activation,
        )

    if words_only:
        # Nothing was ranked by meaning, so no engram has a best piece by
        # meaning and no file a closest chunk.
        return await _payloads(rows, aliases, passages, {}, texts, query=query)
    if reading.candidates:
        # In a thread: cutting long engrams would hold up every other request.
        documents, owners = await workload.run_thread(_documents, reading)
        scores = await reranking.rerank(query, documents) if documents else None
        if scores is not None:
            ranking = reorder(ranking, len(reading.candidates), owners, scores)
    best: dict[UUID, str | None] = {}
    texts: list[dict] = []
    chunks: dict[UUID, sections.Section] = {}
    headlines: dict[UUID, str] = {}
    async with transaction_scope():
        await arm(principal)
        why: dict[UUID, dict] = {}
        if file_text:
            ranking = spread(ranking, _is_file_hit, files_in_five)
        if lift_on and ranking:
            lifted, why = await _lift_order(
                principal,
                ranking[: lifting.CANDIDATES],
                aliases,
                earlier,
                preferences,
                exclude_overviews,
                has_overviews,
                activation,
            )
            ranking = lifted + ranking[lifting.CANDIDATES :]
        ranking, notes = await _replacement_order(
            ranking[:limit],
            space_ids,
            aliases,
            frozenset(row_id for kind, row_id in coded if kind == "page"),
        )
        if file_text:
            ranking = spread(ranking, _is_file_hit, files_in_five)
        if has_overviews and not exclude_overviews:
            ranking, gather_notes = await _gather_order(ranking, aliases)
        chosen = ranking[:limit]
        # Without a vector in sight, no file has a closest chunk.
        nearest = (
            await _best_chunks(
                [row_id for kind, row_id in chosen if kind == "file"], embedded, 1
            )
            if file_text and closest
            else {}
        )
        rows = await _chosen_rows(query, chosen, file_text, nearest) if chosen else []
        for place, row in enumerate(rows, 1):
            if row["id"] in gather_notes:
                row["dreaming"] = gather_notes[row["id"]]
            if row["kind"] == "page" and row["id"] in notes:
                row.update(notes[row["id"]])
            if row["id"] in why and place < why[row["id"]]["place_by_match"]:
                row["why"] = why[row["id"]]
        await _record(log, principal, query, rows)
        if passages:
            best, texts = await _read_best_pieces(
                [row["id"] for row in rows if row["kind"] == "page"], embedded
            )
            file_rows, pages = await _read_files(
                {
                    row["id"]: nearest[row["id"]]
                    for row in rows
                    if row["kind"] == "file" and row["id"] in nearest
                }
            )
            # Pure and small: at most ``limit`` chunks of pages already read.
            chunks = _closest_file_chunks(nearest, file_rows, pages)
            headlines = await _chunk_headlines(query, chunks)
    return await _payloads(
        rows, aliases, passages, best, texts, chunks, headlines, query
    )


@read_request
async def search_engrams(
    principal: Principal,
    query: str,
    space: str | None = None,
    limit: int = 10,
    recall: bool = False,
    **options,
) -> list[dict]:
    """Search normally and mark generated overviews against live source versions.

    Stale text is withheld and sorted after its sources. Ordinary results are
    unchanged when no overview exists. Files keep their existing payloads.

    :param principal: authenticated reader
    :param query: search text
    :param space: optional space alias
    :param limit: maximum result count
    :param recall: preserve ordinary hits and append one eligible overview
    :param options: ordinary search options
    :returns: search payloads with visible provenance where applicable
    """
    if recall:
        options.update(log=True, passages=True)
    return await _search_engrams(
        principal, query, space, limit, recall=recall, **options
    )


async def recall_hits(
    principal: Principal, question: str, space: str | None, limit: int
) -> list[dict]:
    """Keep the ordinary ranking and append one relevant current overview.

    :param principal: authenticated reader
    :param question: product recall question
    :param space: searched alias or all accessible spaces
    :param limit: number of ordinary hits; the overview is additional
    :returns: ordinary passages plus at most one overview ranked in the first five
    """
    return await search_engrams(principal, question, space, limit, recall=True)


async def _gather_order(
    ranking: list[tuple[str, UUID]], aliases: dict
) -> tuple[list[tuple[str, UUID]], dict]:
    """Place stale overviews after their readable sources before cutting results.

    Only sources already matched can move ahead. No nonmatching engram enters.

    :param ranking: current match order in an armed transaction
    :param aliases: caller's space aliases
    :returns: stable order with evidence before stale summaries
    """
    ids = [i for kind, i in ranking if kind == "page"]
    if not ids:
        return ranking, {}
    rows = await Engram.select(Engram.id, Engram.space_id, Engram.version).where(
        Engram.id.is_in(ids)
    )
    marked = await markings(rows, aliases)
    ordered = list(ranking)
    by_ref = (
        {
            (aliases[r["space_id"]], r["path"]): r["id"]
            for r in await Engram.select(Engram.id, Engram.space_id, Engram.path).where(
                Engram.id.is_in(ids)
            )
        }
        if any(m["out_of_date"] for m in marked.values())
        else {}
    )
    for row_id, mark in marked.items():
        if not mark["out_of_date"]:
            continue
        hit = ("page", row_id)
        ordered.remove(hit)
        matching = []
        for source in mark["sources"]:
            alias, _, path = source["ref"].partition("/")
            source_hit = ("page", by_ref.get((alias, path)))
            if source_hit in ordered:
                matching.append(ordered.index(source_hit))
        ordered.insert(max(matching) + 1 if matching else len(ordered), hit)
    return ordered, marked


@dataclass
class _GatherRanking:
    """One bounded candidate order in a recall with generated overviews."""

    ranking: list[tuple[str, UUID]]
    limit: int
    ordinary: bool
    reread: bool
    closest: bool
    words_only: bool
    coded: frozenset[tuple[str, UUID]] = frozenset()
    word_rows: list[dict] = field(default_factory=list)
    notes: dict = field(default_factory=dict)
    why: dict = field(default_factory=dict)


async def _gather_candidates(
    query: str,
    limit: int,
    space_ids: list[UUID],
    embedded: tuple[str, list[float]] | None,
    preferences: MemorySettings,
    lift_on: bool,
    reread: bool,
    files: bool,
    ordinary: bool,
) -> _GatherRanking:
    """Collect one rank population before any cap can displace an ordinary hit.

    :param query: sanitized search text
    :param limit: result count for this population
    :param space_ids: already resolved search scope
    :param embedded: the request's single query embedding
    :param preferences: resolved search preferences
    :param lift_on: whether deterministic lifts apply
    :param reread: whether the reranker is available
    :param files: whether files participate
    :param ordinary: exclude current generated versions before all cuts
    :returns: candidate state; no result text or external service call
    """
    settings = get_settings()
    file_text = preferences.file_text
    scope = _SPACE_FILTER if space_ids else ""
    sql = _QUERY_SQL + (_PAGE_HITS_SQL if file_text else _HITS_SQL).format(
        engram_filter=scope + (_ORDINARY if ordinary else ""),
        file_filter=scope if files else scope + _NO_FILES,
    )
    reread = reread and await _large_enough(space_ids, ordinary)
    closest = (
        await _closest(
            embedded,
            space_ids,
            file_text and files,
            max(limit, lifting.CANDIDATES) if lift_on else 0,
            exclude_overviews=ordinary,
        )
        if embedded
        else []
    )
    words_only = not closest and not reread and not lift_on
    coded: frozenset[tuple[str, UUID]] = frozenset()
    rows = []
    if words_only:
        rows = await Engram.raw(
            sql + (_PAGE_RESULTS_SQL if file_text else _RESULTS_SQL),
            *_hits_params(query, space_ids, limit, file_text),
        )
        if file_text:
            rows = spread(rows, _is_file_row, settings.search.files_in_five)
        rows = rows[:limit]
        ranking = [(r["kind"], r["id"]) for r in rows]
    elif closest:
        model_id, vector = embedded
        typed = codes(query) if preferences.codes_first else []
        keyword = await Engram.raw(
            sql + (_RANKING_CODES_SQL if typed else _RANKING_SQL),
            *_hits_params(
                query,
                space_ids,
                max(
                    limit,
                    settings.search.fusion_depth,
                    lifting.CANDIDATES if lift_on else 0,
                ),
                file_text,
            ),
            len(query.split()) <= settings.search.sure_words,
            model_id,
            len(vector),
            *([" or ".join(typed)] * 2 if typed else []),
        )
        coded = frozenset(
            (r["kind"], r["id"]) for r in keyword if typed and r["holds_code"]
        )
        ranking = fuse(
            [(r["kind"], r["id"], r["sure"]) for r in keyword], closest, coded
        )
    else:
        keyword = await Engram.raw(
            sql + _KEYWORD_RANKING_SQL,
            *_hits_params(
                query,
                space_ids,
                max(limit, lifting.CANDIDATES)
                if lift_on
                else max(limit, settings.rerank.candidates),
                file_text,
            ),
        )
        ranking = [(r["kind"], r["id"]) for r in keyword]
    if file_text and not words_only:
        ranking = spread(ranking, _is_file_hit, settings.search.files_in_five)
    if lift_on:
        ranking = ranking[: max(limit, lifting.CANDIDATES)]
    return _GatherRanking(
        ranking, limit, ordinary, reread, bool(closest), words_only, coded, rows
    )


async def _paired_recall(
    principal: Principal,
    query: str,
    limit: int,
    aliases: dict[UUID, str],
    space_ids: list[UUID],
    embedded: tuple[str, list[float]] | None,
    preferences: MemorySettings,
    lift_on: bool,
    reread: bool,
    files: bool,
    earlier: list[list[UUID]] | None,
    activation: bool,
) -> list[dict]:
    """Share reads, embedding and one rerank across two candidate populations.

    The ordinary population is exactly the population main would have without
    generated overviews. The normal population only decides whether an overview
    belongs in the first five. One union read supplies the cross-encoder, and
    one final payload read supplies the returned ordinary hits and extra hit.

    :param principal: authenticated reader
    :param query: sanitized search text
    :param limit: number of ordinary results
    :param aliases: resolved readable spaces
    :param space_ids: searched space or all when empty
    :param embedded: already computed single query embedding
    :param preferences: resolved product preferences
    :param lift_on: whether deterministic lifts apply
    :param reread: whether a reranker is available
    :param files: whether files participate
    :param earlier: supplied session history or None to read it
    :param activation: preserve the caller's use-lift choice in both populations
    :returns: unchanged ordinary results plus at most one current overview
    """
    settings = get_settings()
    file_text = preferences.file_text
    async with transaction_scope():
        await arm(principal)
        states = [
            await _gather_candidates(
                query,
                length,
                space_ids,
                embedded,
                preferences,
                lift_on,
                reread,
                files,
                ordinary,
            )
            for length, ordinary in ((limit, True), (5, False))
        ]
        union = list(
            dict.fromkeys(
                hit
                for state in states
                if state.reread and len(state.ranking) > 1
                for hit in state.ranking[: settings.rerank.candidates]
            )
        )
        reading = (
            await _read_candidates(union, embedded, file_text)
            if union
            else _Reading(candidates=[])
        )
    if reading.candidates:
        documents, owners = await workload.run_thread(_documents, reading)
        scores = await reranking.rerank(query, documents) if documents else None
        if scores is not None:
            for state in states:
                if not state.reread or len(state.ranking) < 2:
                    continue
                head = state.ranking[: settings.rerank.candidates]
                position = {hit: i for i, hit in enumerate(head)}
                values = [
                    (position[reading.candidates[owner]], score)
                    for owner, score in zip(owners, scores, strict=True)
                    if reading.candidates[owner] in position
                ]
                state.ranking = reorder(
                    state.ranking,
                    len(head),
                    [v[0] for v in values],
                    [v[1] for v in values],
                )
    async with transaction_scope():
        await arm(principal)
        # Read session history once for both deterministic ranking branches.
        if lift_on and preferences.priming and earlier is None:
            session_id = usage.current_session_id()
            earlier = (
                await searchlog.earlier_results(principal, session_id)
                if session_id
                else []
            )
        for state in states:
            if file_text and not state.words_only:
                state.ranking = spread(
                    state.ranking, _is_file_hit, settings.search.files_in_five
                )
            if lift_on and state.ranking:
                lifted, state.why = await _lift_order(
                    principal,
                    state.ranking[: lifting.CANDIDATES],
                    aliases,
                    earlier,
                    preferences,
                    state.ordinary,
                    True,
                    activation,
                )
                state.ranking = lifted + state.ranking[lifting.CANDIDATES :]
            state.ranking, state.notes = await _replacement_order(
                state.ranking[: state.limit],
                space_ids,
                aliases,
                frozenset(i for kind, i in state.coded if kind == "page"),
            )
            if file_text:
                state.ranking = spread(
                    state.ranking, _is_file_hit, settings.search.files_in_five
                )
            state.ranking = state.ranking[: state.limit]
        baseline, normal = states
        normal.ranking, marked = await _gather_order(normal.ranking, aliases)
        extra = next(
            (
                hit
                for hit in normal.ranking[:5]
                if hit[0] == "page"
                and hit[1] in marked
                and not marked[hit[1]]["out_of_date"]
            ),
            None,
        )
        chosen = baseline.ranking + ([extra] if extra else [])
        nearest = (
            await _best_chunks([i for kind, i in chosen if kind == "file"], embedded, 1)
            if file_text and any(s.closest for s in states)
            else {}
        )
        by_id = {(r["kind"], r["id"]): r for state in states for r in state.word_rows}
        missing = [hit for hit in chosen if hit not in by_id]
        if missing:
            by_id.update(
                {
                    (r["kind"], r["id"]): r
                    for r in await _chosen_rows(query, missing, file_text, nearest)
                }
            )
        rows = [by_id[hit] for hit in chosen if hit in by_id]
        for place, row in enumerate(rows, 1):
            if row["id"] in marked:
                row["dreaming"] = marked[row["id"]]
            if row["kind"] == "page" and row["id"] in baseline.notes:
                row.update(baseline.notes[row["id"]])
            if (
                row["id"] in baseline.why
                and place < baseline.why[row["id"]]["place_by_match"]
            ):
                row["why"] = baseline.why[row["id"]]
        await _record(
            True,
            principal,
            query,
            [r for r in rows if (r["kind"], r["id"]) in baseline.ranking],
        )
        best, texts = await _read_best_pieces(
            [r["id"] for r in rows if r["kind"] == "page"], embedded
        )
        file_rows, pages = await _read_files(
            {
                r["id"]: nearest[r["id"]]
                for r in rows
                if r["kind"] == "file" and r["id"] in nearest
            }
        )
        chunks = _closest_file_chunks(nearest, file_rows, pages)
        headlines = await _chunk_headlines(query, chunks)
    payloads = await _payloads(
        rows, aliases, True, best, texts, chunks, headlines, query
    )
    for payload in payloads:
        if payload.get("dreaming") and "passage" in payload:
            payload["passage"] = payload["passage"][:PASSAGE_CHARS]
    return payloads
