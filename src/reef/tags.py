"""Tags as somebody types them in a search.

``#insurance`` asks for what has exactly that tag, whatever the capitals. The
rest of the query is read as before, among what has the tag.

Tags are stored on ``items``, see :mod:`reef.item_schema`. There each row also
has a ``search_vector`` of its tags, which weighs as much as a title. A search
by words reads both, see :data:`TAGGED`.
"""

import re

from reef.models import Item

#: Joins a table's rows to their tags. The columns have names of their own, so
#: a statement can go on calling its table's columns without naming the table.
TAGGED = (
    "JOIN (SELECT id AS item_id, tags, search_vector AS tag_words FROM items) tagged "
    "ON tagged.item_id = {table}.id"
)

#: Keeps the rows that have every tag of a parameter, given in lower case.
TAG_FILTER = (
    " AND {}::text[] <@ ARRAY(SELECT lower(tag) FROM unnest(tagged.tags) AS tag)"
)

#: A hash that starts a word: ``#car``, or ``#"home insurance"`` for a tag with
#: a space. The ``#`` in ``C#`` is not one.
_TYPED = re.compile(r'(?<!\S)#(?:"([^"]+)"|([^\s"#]+))')

_USED_SQL = (
    "SELECT DISTINCT lower(tag) AS tag FROM items, unnest(items.tags) AS tag "
    "WHERE lower(tag) = ANY({}::text[])"
)


def _name(typed: re.Match[str]) -> str:
    """Return the tag that was typed.

    :param typed: a match of :data:`_TYPED`
    :returns: the tag in lower case, without the punctuation of a sentence
    """
    return (typed[1] or typed[2].rstrip(".,;:!?)")).lower()


async def read_query(query: str) -> tuple[str, list[str]]:
    """Split a search into its words and its tags.

    A hash only asks for a tag that something the reader can see has. Any other
    stays a word: somebody who types ``#345`` mostly means a number.

    Must run in a transaction that is armed for the reader.

    :param query: the search as typed
    :returns: the words that are left, and the tags in lower case
    """
    typed = {_name(match) for match in _TYPED.finditer(query)} - {""}
    if not typed:
        return query, []
    used = {row["tag"] for row in await Item.raw(_USED_SQL, sorted(typed))}
    if not used:
        return query, []
    words = _TYPED.sub(lambda match: "" if _name(match) in used else match[0], query)
    return " ".join(words.split()), sorted(used)
