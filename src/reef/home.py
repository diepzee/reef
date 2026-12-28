"""Home: what one person needs to go on where they were.

Four parts, all about one person and read under their own rights: what others
and dreams changed, what the person uses most, the conversations their
assistants had with Reef, and two numbers. Each part says only what was
recorded: which assistant opened or changed what, never why.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from uuid import UUID

from reef import items
from reef.access import Principal, alias_map
from reef.models import ArtifactVersion, DreamAction, EngramAccess, Item, Revision
from reef.spaces import member_roster
from reef.usage import CHAT_LABEL

#: How many of the most used things Home shows.
OFTEN = 5

#: Most conversations Home can show.
THREADS = 30

#: After this long without a use, an assistant's next one is another conversation,
#: unless its app says which chat it is. The next use of one thing is then also
#: another time: an assistant opens a long file piece by piece.
PAUSE = timedelta(minutes=30)

#: How much further back news goes when there is none since yesterday.
WEEK = timedelta(days=6)

#: Most sentences about what other people changed.
NEWS = 3

#: Between storing something and recording that, at most this much time passes: a
#: file has to arrive in between.
_SLACK = timedelta(minutes=1)

#: The same for a version of an artifact, which is recorded at once.
_VERSION_SLACK = timedelta(seconds=5)

#: What was used, and what its link needs. Reef's own engrams, which an
#: assistant reads in every conversation, and files that never arrived stay out.
_THINGS_SQL = """
    SELECT i.id, i.kind, i.space_id, e.path, coalesce(e.title, a.title) AS title,
        a.kind AS artifact_kind, f.object_key, f.filename, f.mime,
        coalesce(e.created_at, f.created_at, a.created_at) AS created_at
    FROM items i
    LEFT JOIN engrams e ON e.id = i.id
    LEFT JOIN attachments f ON f.id = i.id
    LEFT JOIN artifacts a ON a.id = i.id
    WHERE i.id = ANY({}::uuid[])
        AND (e.path NOT LIKE 'meta/%' OR f.status = 'ready' OR a.id IS NOT NULL)
"""

_SUBJECT = "coalesce(engram_id, attachment_id, artifact_id)"

#: Every use by an assistant, the oldest first. The website has no session.
_USES_SQL = f"""
    SELECT session_id, client, {_SUBJECT} AS subject_id, accessed_at,
        via <> 'read' AS changed
    FROM engram_access
    WHERE person_id = {{}} AND session_id IS NOT NULL AND via <> 'web'
        AND accessed_at > LOCALTIMESTAMP - interval '14 days'
    ORDER BY accessed_at
"""

_OFTEN_SQL = f"""
    WITH uses AS (
        SELECT {_SUBJECT} AS subject_id, accessed_at,
            accessed_at - lag(accessed_at) OVER (
                PARTITION BY {_SUBJECT} ORDER BY accessed_at
            ) AS pause
        FROM engram_access
        WHERE person_id = {{}} AND accessed_at > LOCALTIMESTAMP - interval '30 days'
    )
    SELECT subject_id, count(*) AS uses FROM uses
    WHERE pause IS NULL OR pause >= {{}}
    GROUP BY subject_id HAVING count(*) > 1
    ORDER BY uses DESC, max(accessed_at) DESC
"""

_NEWS_SQL = """
    WITH changes AS (
        SELECT author_id, engram_id AS id, channel, created_at FROM revisions
        UNION ALL
        SELECT author_id, artifact_id, channel, created_at FROM artifact_versions
    )
    SELECT author_id, id, max(created_at) AS at FROM changes
    WHERE created_at >= {} AND author_id <> {}
        AND coalesce(channel, '') NOT IN ('dream', 'system')
    GROUP BY author_id, id ORDER BY at DESC, id
"""

_DREAMS_SQL = """
    SELECT kind, count(*) AS changes, array_agg(DISTINCT dream_id) AS dreams
    FROM dream_actions WHERE created_at >= {} AND undone_at IS NULL GROUP BY kind
"""


def _conversations(uses: Iterable[dict]) -> list[list[dict]]:
    """Divide uses over conversations.

    A label that an app gave its own chat is one conversation, however long the
    pauses in it. Any other label is of a connection, and some apps open a new one
    for every call. So those also belong together when the same assistant used
    them with less than :data:`PAUSE` between one use and the next.

    :param uses: rows of :data:`_USES_SQL`, the oldest first
    :returns: the uses of each conversation, the oldest first
    """
    found: dict[str, list[dict]] = {}
    latest: dict[str | None, dict] = {}
    for use in uses:
        label, client = use["session_id"], use["client"]
        mine = found.setdefault(label, [])
        mine.append(use)
        if label.startswith(CHAT_LABEL):
            continue
        before = latest.get(client)
        latest[client] = use
        if before and use["accessed_at"] - before["accessed_at"] < PAUSE:
            other = found[before["session_id"]]
            if other is not mine:
                other.extend(mine)
                # Every label of the one now leads to the other.
                for each in {joined["session_id"] for joined in mine}:
                    found[each] = other
    return [
        sorted(rows, key=lambda use: use["accessed_at"])
        for rows in {id(rows): rows for rows in found.values()}.values()
    ]


def group(uses: Iterable[dict]) -> list[dict]:
    """Make conversations of uses, the newest first.

    :param uses: rows of :data:`_USES_SQL`, the oldest first
    :returns: for each conversation its ``client``, the time of its last use
        ``at``, and its ``things``: what was changed and then what was only
        read, the latest first. Each has its ``subject_id``, ``used_at``, and
        ``first_changed_at`` and ``changed_at``, which are None when it was
        only read
    """
    threads = []
    for rows in _conversations(uses):
        things: dict[UUID, dict] = {}
        for use in rows:
            thing = things.setdefault(
                use["subject_id"],
                {
                    "subject_id": use["subject_id"],
                    "first_changed_at": None,
                    "changed_at": None,
                },
            )
            thing["used_at"] = use["accessed_at"]
            if use["changed"]:
                thing["first_changed_at"] = (
                    thing["first_changed_at"] or use["accessed_at"]
                )
                thing["changed_at"] = use["accessed_at"]
        threads.append(
            {
                "client": next((use["client"] for use in rows if use["client"]), None),
                "at": rows[-1]["accessed_at"],
                "things": sorted(
                    things.values(),
                    key=lambda thing: (
                        thing["changed_at"] is not None,
                        thing["changed_at"] or thing["used_at"],
                    ),
                    reverse=True,
                ),
            }
        )
    return sorted(threads, key=lambda thread: thread["at"], reverse=True)


async def _things(ids: Iterable[UUID], aliases: dict[UUID, str]) -> dict[UUID, dict]:
    """Look up what a page needs to name some things and link to them.

    :param ids: the engrams, files and artifacts
    :param aliases: the person's name for each of their spaces
    :returns: id to row, with the person's name for its ``space``; what they
        cannot see is absent
    """
    rows = await Item.raw(_THINGS_SQL, list(set(ids)))
    return {
        row["id"]: row | {"space": aliases[row["space_id"]]}
        for row in rows
        if row["space_id"] in aliases
    }


def _shown(row: dict) -> dict:
    """Say what one thing is, for the page.

    :param row: a row of :func:`_things`
    :returns: its kind, its space, its name and what its link needs
    """
    thing = {"kind": row["kind"], "space": row["space"]}
    match row["kind"]:
        case "engram":
            return thing | {"path": row["path"], "title": row["title"]}
        case "file":
            return thing | {
                "key": row["object_key"],
                "filename": row["filename"],
                "mime": row["mime"],
            }
        case _:
            return thing | {
                "id": str(row["id"]),
                "title": row["title"],
                "artifact_kind": row["artifact_kind"],
            }


async def _news(
    principal: Principal, aliases: dict[UUID, str], since: datetime
) -> dict:
    """List what other people changed, by person and space, and what dreams did.

    :param principal: the reader
    :param aliases: their name for each of their spaces
    :param since: from when, in the server's local time
    :returns: ``changes``: at most :data:`NEWS`, the latest first; ``more``: how
        many other things changed; ``dreams``: how many dreams changed something,
        and how much of each kind, or None
    """
    rows = await Revision.raw(_NEWS_SQL, since, principal.person_id)
    things = await _things([row["id"] for row in rows], aliases)
    groups: dict[tuple[UUID, UUID], list[dict]] = defaultdict(list)
    for row in rows:
        if thing := things.get(row["id"]):
            groups[row["author_id"], thing["space_id"]].append(thing)
    changes = []
    for (author, space), changed in list(groups.items())[:NEWS]:
        roster = {
            member["person_id"]: member["display_name"]
            for member in await member_roster(space)
        }
        named = changed if len(changed) <= 3 else changed[:2]
        changes.append(
            {
                # Somebody who has left the space since is not on its list.
                "author": roster.get(author) or None,
                "space": aliases[space],
                "things": [_shown(thing) for thing in named],
                "more": len(changed) - len(named),
            }
        )
    dreamed = await DreamAction.raw(_DREAMS_SQL, since)
    return {
        "changes": changes,
        "more": sum(len(changed) for changed in list(groups.values())[NEWS:]),
        "dreams": {
            "count": len({dream for row in dreamed for dream in row["dreams"]}),
            "changes": {row["kind"]: row["changes"] for row in dreamed},
        }
        if dreamed
        else None,
    }


async def _often(principal: Principal, aliases: dict[UUID, str]) -> list[dict]:
    """List what the person used most in the last 30 days, more than once.

    :param principal: the person whose use counts
    :param aliases: their name for each of their spaces
    :returns: at most :data:`OFTEN` things, each with its number of ``uses``
    """
    rows = await EngramAccess.raw(_OFTEN_SQL, principal.person_id, PAUSE)
    things = await _things([row["subject_id"] for row in rows], aliases)
    return [
        _shown(things[row["subject_id"]]) | {"uses": row["uses"]}
        for row in rows
        if row["subject_id"] in things
    ][:OFTEN]


async def _threads(principal: Principal, aliases: dict[UUID, str]) -> list[dict]:
    """List the person's conversations of the last 14 days that used something.

    :param principal: the person whose assistants they were
    :param aliases: their name for each of their spaces
    :returns: at most :data:`THREADS`, the newest first; each thing in them has
        its ``change``: ``new``, ``changed``, ``version 3`` of an artifact, or
        None when it was only read
    """
    uses = await EngramAccess.raw(_USES_SQL, principal.person_id)
    things = await _things([use["subject_id"] for use in uses], aliases)
    threads = group(use for use in uses if use["subject_id"] in things)[:THREADS]
    changed = [
        use["subject_id"]
        for thread in threads
        for use in thread["things"]
        if use["changed_at"] and things[use["subject_id"]]["kind"] == "artifact"
    ]
    versions = await ArtifactVersion.raw(
        "SELECT artifact_id, number, created_at FROM artifact_versions "
        "WHERE artifact_id = ANY({}::uuid[])",
        changed,
    )

    def change(use: dict) -> str | None:
        """Say what a conversation did to a thing.

        :param use: a thing of :func:`group`
        :returns: the change, or None
        """
        if use["changed_at"] is None:
            return None
        thing = things[use["subject_id"]]
        if abs(thing["created_at"] - use["first_changed_at"]) < _SLACK:
            return "new"
        made = [
            version["number"]
            for version in versions
            if version["artifact_id"] == use["subject_id"]
            and version["created_at"] < use["changed_at"] + _VERSION_SLACK
        ]
        return f"version {max(made)}" if made else "changed"

    return [
        {
            "client": thread["client"],
            "at": thread["at"].isoformat(),
            "items": [
                _shown(things[use["subject_id"]]) | {"change": change(use)}
                for use in thread["things"]
            ],
        }
        for thread in threads
    ]


async def home(principal: Principal, since: datetime) -> dict:
    """Gather everything Home shows for one person.

    :param principal: the authenticated person
    :param since: from when something is news, in the server's local time
    :returns: ``news``, ``often``, ``threads``, and ``counts`` as
        :func:`reef.items.counts` gives them. News says in ``week`` whether it
        is of the whole week, because there was none since ``since``.
    """
    aliases = await alias_map(principal)
    news = await _news(principal, aliases, since)
    week = not (news["changes"] or news["dreams"])
    if week:
        news = await _news(principal, aliases, since - WEEK)
    return {
        "news": {**news, "week": week},
        "often": await _often(principal, aliases),
        "threads": await _threads(principal, aliases),
        "counts": await items.counts(principal),
    }
