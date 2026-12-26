"""Tags: how one is written, read and typed in a search.

``#insurance`` asks for what has exactly that tag, whatever the capitals. The
rest of the query is read as before, among what has the tag.

Tags are stored on ``items``, see :mod:`reef.item_schema`. There each row also
has a ``search_vector`` of its tags, which weighs as much as a title. A search
by words reads both, see :data:`TAGGED`.

Every tag is stored as :func:`clean_tags` writes it, whoever sets it. A search
cleans what is typed in the same way, so any stored tag can be asked for.
"""

import re
from collections.abc import Collection
from unicodedata import category, normalize
from uuid import UUID

from reef.limits import TAG_CHARS, TAGS_MAX
from reef.models import Item

#: The tag that makes an engram a log, see :mod:`reef.methods.logs`.
LOG_TAG = "log"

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
#: a space. The ``#`` in ``C#`` is not one. A quoted phrase is matched as well,
#: without a group, so a hash inside it is passed over.
_TYPED = re.compile(r'(?<!\S)#(?:"([^"]+)"|([^\s"]+))|"[^"]*"')

_USED_SQL = (
    "SELECT DISTINCT lower(tag) AS tag FROM items, unnest(items.tags) AS tag "
    "WHERE lower(tag) = ANY({}::text[])"
)

#: The tags in use per space, most used first. A tag that is written in two ways
#: is given once, in the usual one. ``log`` is Reef's own to give.
_IN_USE_SQL = (
    "SELECT space_id, mode() WITHIN GROUP (ORDER BY tag) AS tag "
    "FROM items, unnest(items.tags) AS tag WHERE lower(tag) <> {} "
    "GROUP BY space_id, lower(tag) ORDER BY count(*) DESC, lower(tag)"
)

#: The words that either language leaves out of a search. Both languages read
#: every text, so "the" counts as a word in Dutch and "de" in English. Ranking
#: by meaning makes up for that among engrams; elsewhere nothing would.
_COMMON_SQL = (
    "SELECT word FROM unnest({}::text[]) AS word "
    "WHERE ts_lexize('english_stem', word) = '{{}}' "
    "OR ts_lexize('dutch_stem', word) = '{{}}'"
)

#: A word, or a whole quoted phrase, which loses none of its words.
_WORD = re.compile(r'"[^"]*"|\w+')


class TagsRefused(Exception):
    """Raised for tags that cannot be stored.

    ``code`` is ``tag_too_long`` or ``too_many_tags``.
    """

    def __init__(self, code: str) -> None:
        """Build the error.

        :param code: which limit was passed
        """
        self.code = code
        super().__init__(code)


def clean_tag(tag: str) -> str:
    """Write one tag the way it is stored.

    :param tag: the tag as somebody gave it
    :returns: the tag without a hash before it, the punctuation of a sentence
        after it, quotes, or characters nobody can see; empty when nothing is left
    """
    shown = (
        " " if char == '"' or category(char) in {"Cc", "Zl", "Zp"} else char
        for char in tag
        if category(char) not in {"Cf", "Cs"}
    )
    name = (
        " ".join(normalize("NFC", "".join(shown)).split())
        .lstrip("# ")
        .rstrip(".,;:!?) ")
    )
    return LOG_TAG if name.lower() == LOG_TAG else name


def clean_tags(tags: list[str]) -> list[str]:
    """Write tags the way they are stored: each once, whatever its capitals.

    :param tags: the tags as somebody gave them
    :returns: the tags in the same order, the first spelling of each
    :raises TagsRefused: for a tag over :data:`~reef.limits.TAG_CHARS`
        characters, or more than :data:`~reef.limits.TAGS_MAX` tags
    """
    found: dict[str, str] = {}
    for name in map(clean_tag, tags):
        if len(name) > TAG_CHARS:
            raise TagsRefused("tag_too_long")
        if name:
            found.setdefault(name.lower(), name)
    if len(found) > TAGS_MAX:
        raise TagsRefused("too_many_tags")
    return list(found.values())


async def tags_of(things: Collection[UUID]) -> dict[UUID, list[str]]:
    """Read the tags of engrams, files and artifacts.

    :param things: their ids, in a transaction that is armed for the reader
    :returns: the tags of each that has any
    """
    if not things:
        return {}
    rows = await Item.select(Item.id, Item.tags).where(Item.id.is_in(list(things)))
    return {row["id"]: row["tags"] for row in rows if row["tags"]}


async def tags_in_use() -> dict[UUID, list[str]]:
    """List the tags each space uses, on things of any kind.

    Must run in a transaction that is armed for the reader.

    :returns: per space that has any, its tags with the most used first
    """
    used: dict[UUID, list[str]] = {}
    for row in await Item.raw(_IN_USE_SQL, LOG_TAG):
        used.setdefault(row["space_id"], []).append(row["tag"])
    return used


async def set_tags(thing: UUID, tags: list[str]) -> None:
    """Replace the tags of a file or an artifact.

    Those of an engram are set by :func:`reef.engrams.save_engram`.

    :param thing: its id, in a transaction armed for somebody who may change it
    :param tags: the tags, as :func:`clean_tags` returns them
    """
    await Item.update({Item.tags: tags}).where(Item.id == thing)


async def without_common_words(questions: list[str]) -> list[str]:
    """Take the common words of both languages out of questions.

    :param questions: the questions as asked
    :returns: each with only the words that can point at something, and with
        its quoted phrases and minus signs
    """
    questions = [question.replace("\0", " ") for question in questions]
    words = {word.lower() for question in questions for word in _WORD.findall(question)}
    rows = await Item.raw(_COMMON_SQL, sorted(words))
    common = {row["word"] for row in rows}
    return [
        _WORD.sub(lambda m: "" if m[0].lower() in common else m[0], question)
        for question in questions
    ]


def _name(typed: re.Match[str]) -> str:
    """Return the tag that was typed.

    :param typed: a match of :data:`_TYPED`
    :returns: the tag as it is stored, in lower case; empty for a quoted phrase
    """
    return clean_tag(typed[1] or typed[2] or "").lower()


async def read_query(query: str) -> tuple[str, list[str]]:
    """Split a search into its words and its tags.

    A hash only asks for a tag that something the reader can see has. Any other
    stays a word: somebody who types ``#345`` mostly means a number.

    Beside a tag every word that is left must be found, so common words are
    taken out: "what do we have on #insurance" asks for all of it.

    Must run in a transaction that is armed for the reader.

    :param query: the search as typed
    :returns: the words that are left, empty when none can be searched for, and
        the tags in lower case; the query as typed when it has no tags
    """
    typed = {_name(match) for match in _TYPED.finditer(query)} - {""}
    if not typed:
        return query, []
    used = {row["tag"] for row in await Item.raw(_USED_SQL, sorted(typed))}
    if not used:
        return query, []
    rest = _TYPED.sub(lambda match: "" if _name(match) in used else match[0], query)
    [words] = await without_common_words([rest])
    return " ".join(words.split()) if re.search(r"\w", words) else "", sorted(used)
