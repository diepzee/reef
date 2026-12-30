"""The one list: what a person can see, whatever its kind.

A space's page on the website shows its engrams, files and artifacts together,
and Home searches all of them. Both ask :func:`list_items`.

**A search is by words**, so it can run while somebody types. One rule holds for
all kinds, so that none is ahead of another: a match in the name comes first,
then one in a tag, in the description, in the path of an engram, and in the text.
Among equals the better match by ``ts_rank`` comes first. A name, a description
and a path also match on part of a word. An assistant's search, which reads by
meaning as well, is :mod:`reef.search`.

Read only, and never the content: no body, no source and no text of a file.
"""

from collections import Counter
from uuid import UUID

from reef import folders
from reef.access import Principal, accessible_spaces, alias_map
from reef.artifacts import describe_artifacts
from reef.context import describe_engrams
from reef.library import describe_files
from reef.models import AttachmentStatus, Item, ItemKind
from reef.tags import TAG_FILTER, TAGGED, read_query

#: Most items one request returns.
PAGE_MAX = 200

#: The kinds, as filters.
KINDS: tuple[str, ...] = tuple(kind.value for kind in ItemKind)

#: Sort orders without a search; a search puts the best match first.
SORTS: dict[str, str] = {
    "newest": "at DESC",
    "oldest": "at",
    "name": "name = '', lower(name)",
}

#: Smaller lists, which Home counts and links to: what was made in the last seven
#: days, and the engrams of over a month old that the person has not used for a
#: month. Only engrams, because use of files and artifacts is not recorded as long.
#: An engram that only came back in an answer from search was not used, so the page
#: says "not opened".
ONLY: tuple[str, ...] = ("new", "unused")

#: Everything a person can see, and in which of :data:`ONLY` it is.
_ONLY_SQL = f"""
    SELECT items.id,
        coalesce(e.created_at, f.created_at, a.created_at)
            > LOCALTIMESTAMP - interval '7 days' AS new,
        coalesce(e.created_at < LOCALTIMESTAMP - interval '30 days', false)
            AND NOT EXISTS (
                SELECT 1 FROM engram_access used
                WHERE used.engram_id = e.id AND used.person_id = {{}}
                    AND used.accessed_at > LOCALTIMESTAMP - interval '30 days'
            ) AS unused
    FROM items
    LEFT JOIN engrams e ON e.id = items.id
    LEFT JOIN attachments f ON f.id = items.id
    LEFT JOIN artifacts a ON a.id = items.id
    WHERE items.space_id = ANY({{}})
        AND (f.id IS NULL OR f.status = '{AttachmentStatus.READY.value}')
        AND (e.id IS NULL OR e.path NOT LIKE 'meta/%')
"""

#: Everything in some spaces, each with the same columns. A file counts from the
#: moment its bytes arrived. Of the name of a file, only what a reader sees of it
#: is searched, never the path before it.
_THINGS = f"""
    SELECT items.id, items.kind, tagged.tag_words, e.path,
        coalesce(nullif(e.title, ''), e.path, a.title,
            regexp_replace(f.filename, '^.*[/\\\\]', '')) AS name,
        coalesce(e.description, f.description, a.description, '') AS note,
        coalesce(e.updated_at, f.created_at, a.updated_at) AS at,
        coalesce(e.search_vector, f.search_vector, a.search_vector) AS vector,
        items.folder_id
    FROM items {TAGGED.format(table="items")}
    LEFT JOIN engrams e ON e.id = items.id
    LEFT JOIN attachments f ON f.id = items.id
    LEFT JOIN artifacts a ON a.id = items.id
    WHERE items.space_id = ANY({{}})
        AND (f.id IS NULL OR f.status = '{AttachmentStatus.READY.value}'){TAG_FILTER}
"""

#: Without words to search for. What steers the assistant stays out, unless
#: somebody asks for its tag.
_ALL_SQL = """
    SELECT id, kind, folder_id, NULL AS match, NULL::int AS page
    FROM ({things}) AS things WHERE {{}} OR path IS NULL OR path NOT LIKE 'meta/%'
    ORDER BY {order}, id
"""

#: The stored vector keeps "boiler-manual.pdf" as one word, so the name is split
#: on punctuation here: "boiler manual" then finds it. That part has no index,
#: which is fine for one person's spaces. A page of a file counts together with the
#: file's name, tags and description; ``any_word`` first picks the pages by index.
_FOUND_SQL = f"""
    WITH query AS (
        SELECT websearch_to_tsquery('english', {{}}) || websearch_to_tsquery('dutch', {{}})
            AS words, {{}}::text[] AS parts
    ), any_word AS (
        SELECT replace(words::text, '&', '|')::tsquery AS words FROM query
    ), things AS MATERIALIZED ({_THINGS}), named AS (
        SELECT things.*,
            to_tsvector('english', regexp_replace(name, '[^[:alnum:]]+', ' ', 'g'))
            || to_tsvector('dutch', regexp_replace(name, '[^[:alnum:]]+', ' ', 'g'))
                AS name_words
        FROM things
    ), read AS (
        SELECT named.id, min(file_pages.number) AS page,
            max(ts_rank(file_pages.search_vector, query.words, 1)) AS rank
        FROM file_pages CROSS JOIN query CROSS JOIN any_word
        JOIN named ON named.id = file_pages.attachment_id
        WHERE file_pages.search_vector @@ any_word.words
            AND (name_words || tag_words || vector || file_pages.search_vector)
                @@ query.words
        GROUP BY named.id
    ), found AS (
        SELECT named.id, kind, folder_id, at, read.page,
            CASE
                WHEN name ILIKE ALL (parts) OR name_words @@ query.words THEN 1
                WHEN tag_words @@ query.words THEN 2
                WHEN note ILIKE ALL (parts)
                    OR to_tsvector('english', note) @@ query.words
                    OR to_tsvector('dutch', note) @@ query.words THEN 3
                WHEN concat_ws(' ', note, path) ILIKE ALL (parts) THEN 4
                WHEN (name_words || tag_words || vector) @@ query.words
                    OR concat_ws(' ', name, note, path) ILIKE ALL (parts)
                    OR read.page IS NOT NULL THEN 5
            END AS place,
            greatest(
                ts_rank(setweight(name_words, 'A') || tag_words || vector, query.words, 1),
                read.rank
            ) AS rank
        FROM named LEFT JOIN read ON read.id = named.id CROSS JOIN query
        -- A word to leave out may be in the name while the description lacks it.
        WHERE parts IS NOT NULL OR read.page IS NOT NULL
            OR (name_words || tag_words || vector) @@ query.words
    )
    SELECT id, kind, folder_id,
        (ARRAY['name', 'tag', 'description', 'path', 'text'])[place] AS match,
        CASE place WHEN 5 THEN page END AS page
    FROM found WHERE place IS NOT NULL
    ORDER BY place, rank DESC, at DESC, id
"""


def _parts(words: str) -> list[str] | None:
    """Turn what was typed into patterns that match each word literally.

    :param words: the search without its tags
    :returns: ``ILIKE`` patterns, or None for a search with a quoted phrase or
        a word to leave out, which asks for whole words
    """
    typed = words.split()
    if '"' in words or any(word.startswith("-") for word in typed):
        return None
    for sign in ("\\", "%", "_"):
        typed = [word.replace(sign, f"\\{sign}") for word in typed]
    return [f"%{word}%" for word in typed]


async def counts(principal: Principal) -> dict[str, int]:
    """Count what a person can see, and what is in each list of :data:`ONLY`.

    :param principal: the authenticated person
    :returns: ``total``, ``new`` and ``unused``
    """
    spaces = list(await alias_map(principal))
    rows = await Item.raw(_ONLY_SQL, principal.person_id, spaces)
    return {"total": len(rows)} | {
        only: sum(row[only] for row in rows) for only in ONLY
    }


async def list_items(
    principal: Principal,
    *,
    space: str | None = None,
    query: str = "",
    kind: str | None = None,
    folder: str | None = None,
    direct: bool = False,
    only: str | None = None,
    sort: str = "newest",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """List the engrams, files and artifacts a person can see.

    A space or a folder the person does not have gives an empty list, not an
    error: the page only offers their own, so anything else is an old address.

    :param principal: the authenticated person
    :param space: the person's name for one space, or None for all
    :param query: words to find; ``#tag`` keeps only what has exactly that tag
    :param kind: one of :data:`KINDS`, or None for all
    :param folder: a folder's id, which includes the folders below it;
        :data:`reef.folders.UNSORTED` for items in no folder; or None
    :param direct: only immediate members; without a folder, only unfiled items
    :param only: one of :data:`ONLY`, or None for all
    :param sort: one of :data:`SORTS`; a search for words ignores it
    :param limit: how many to return, at most :data:`PAGE_MAX`
    :param offset: how many to skip
    :returns: ``total``; ``kind_counts``, which leave the kind asked for out of
        account; and ``items``, each with its ``kind``, the thing itself under
        the name of that kind, and where a search found it: ``match`` (``name``,
        ``tag``, ``description``, ``path``, ``text`` or None) and ``page``, of a file
    """
    folder_id = UUID(folder) if folder and folder != folders.UNSORTED else None
    aliases = await alias_map(principal)
    spaces = [
        found.id
        for found in await accessible_spaces(principal)
        if space in (None, aliases[found.id])
    ]
    words, tags = await read_query(query.replace("\0", " ").strip())
    if words:
        rows = await Item.raw(_FOUND_SQL, words, words, _parts(words), spaces, tags)
    else:
        rows = await Item.raw(
            _ALL_SQL.format(things=_THINGS, order=SORTS[sort]), spaces, tags, bool(tags)
        )
    if folder_id:
        inside = {folder_id} if direct else await folders.subtree_ids(spaces, folder_id)
        rows = [row for row in rows if row["folder_id"] in inside]
    elif folder or direct:
        rows = [row for row in rows if row["folder_id"] is None]
    if only:
        marked = await Item.raw(_ONLY_SQL, principal.person_id, spaces)
        inside = {row["id"] for row in marked if row[only]}
        rows = [row for row in rows if row["id"] in inside]
    kind_counts = Counter(row["kind"] for row in rows)
    rows = [row for row in rows if kind in (None, row["kind"])]
    page = rows[offset : offset + min(limit, PAGE_MAX)]

    paths = await folders.folder_paths(spaces) if page else {}
    things: dict[UUID, dict] = {}
    for each, describe in (
        (ItemKind.ENGRAM, describe_engrams),
        (ItemKind.FILE, describe_files),
        (ItemKind.ARTIFACT, describe_artifacts),
    ):
        ids = [row["id"] for row in page if row["kind"] == each.value]
        if ids:
            things |= await describe(ids, aliases, paths)
    return {
        "total": len(rows),
        "kind_counts": {each: kind_counts[each] for each in KINDS},
        "items": [
            {
                "kind": row["kind"],
                "match": row["match"],
                "page": row["page"],
                row["kind"]: things[row["id"]],
            }
            for row in page
            if row["id"] in things
        ],
    }
