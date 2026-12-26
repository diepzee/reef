"""Artifacts in storage: what an assistant made, kept with every version.

An artifact is a page, a chart, a diagram or a document. It lives in a space
like an engram does, but it is never memory: nothing here makes a vector or
a job, and its source is never searched. The reader's own use of it is logged
and lifts it a little among artifacts, see :mod:`reef.usage`.

Every function here assumes it runs inside :func:`reef.db.transaction_scope`.
"""

import html
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from piccolo.columns.defaults.timestamp import TimestampNow

from reef import audit, lifting, usage
from reef.access import (
    Principal,
    alias_map,
    resolve_space,
    resolve_writable_space,
)
from reef.config import get_settings
from reef.engrams import refuse_private_copy
from reef.folders import ensure_folder_path, folder_paths
from reef.limits import (
    ARTIFACT_DESCRIPTION_CHARS,
    ARTIFACT_SOURCE_CHARS,
    ARTIFACT_TITLE_CHARS,
)
from reef.links import replacement_refs
from reef.models import (
    AccessKind,
    Artifact,
    ArtifactKind,
    ArtifactSource,
    ArtifactVersion,
    Engram,
    Space,
    SpaceKind,
)
from reef.search import _QUERY_SQL, _RANK_NORMALIZATION, words_of
from reef.spaces import display_names
from reef.tags import TAG_FILTER, TAGGED, read_query

#: What stands between the space and the id in an artifact's reference.
ARTIFACT_PREFIX = "artifact/"

#: The most engrams one version may name as its sources.
MAX_SOURCES = 20


_TAG = re.compile(r"<[^<>]*>")

#: A link's destination in an engram, as in ``[chart](artifact/<id>)``. This
#: does not parse Markdown, so a mention in code counts as well. As part of a
#: longer address it is not such a link.
_LINKED = re.compile(
    rf"(?<![\w/]){ARTIFACT_PREFIX}([0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}})(?![\w/?#-])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Source:
    """An engram an artifact is based on, in the artifact's own space.

    :param path: the engram's path
    :param version: the version that was read; the current one when left out
    """

    path: str
    version: int | None = None


class ArtifactRefused(Exception):
    """Raised when an artifact cannot be kept, changed or deleted as asked.

    It holds a code and nothing the caller wrote, so it is safe in a log.
    """

    def __init__(self, code: str) -> None:
        """Hold the code.

        :param code: a key of :data:`reef.methods.MESSAGES`
        """
        super().__init__(code)
        self.code = code


def artifact_ref(alias: str, artifact_id: UUID) -> str:
    """Return the reference an assistant opens an artifact with.

    :param alias: the reader's name for its space
    :param artifact_id: the artifact
    :returns: ``<space>/artifact/<id>``
    """
    return f"{alias}/{ARTIFACT_PREFIX}{artifact_id}"


def artifact_address(ref: str) -> dict[str, str]:
    """Return where a person sees an artifact on the website.

    :param ref: ``<space>/artifact/<id>`` or ``share:<share id>``
    :returns: ``url``, or nothing on a server without a web address
    """
    base = get_settings().web.base_url.rstrip("/")
    if not base:
        return {}
    if ref.startswith("share:"):
        return {"url": f"{base}/app/shared/{ref.removeprefix('share:')}"}
    return {"url": f"{base}/app/s/{ref}"}


def _storable(text: str) -> bool:
    """Say whether Postgres can hold a text.

    :param text: the text
    :returns: False for a NUL character or half a surrogate pair
    """
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return "\0" not in text


def _refuse_unusable(title: str, kind: str, source: str, description: str) -> None:
    """Refuse text that is empty, too long or impossible to store.

    :param title: the title
    :param kind: what the source is written in
    :param source: the source
    :param description: what the artifact shows
    :raises ArtifactRefused: naming the first field that is wrong
    """
    if not title.strip() or len(title) > ARTIFACT_TITLE_CHARS or not _storable(title):
        raise ArtifactRefused("artifact_title")
    if (
        not description.strip()
        or len(description) > ARTIFACT_DESCRIPTION_CHARS
        or not _storable(description)
    ):
        raise ArtifactRefused("artifact_description")
    if kind not in {known.value for known in ArtifactKind}:
        raise ArtifactRefused("artifact_kind")
    if len(source) > ARTIFACT_SOURCE_CHARS:
        raise ArtifactRefused("artifact_too_large")
    if not source.strip() or not _storable(source):
        raise ArtifactRefused("artifact_source")


def _words(title: str, description: str, source: str) -> str:
    """Return everything an artifact says, for the guard on private text.

    The guard looks for a run of words, and markup between them breaks the
    run. So the source comes twice: as it is, because a script holds text
    too, and as it reads, without tags and with entities written out.

    :param title: the title
    :param description: the description
    :param source: the source
    :returns: the text to compare
    """
    read = html.unescape(_TAG.sub(" ", source))
    return f"{title}\n{description}\n{source}\n{read}"


async def _find(space: Space, artifact: str, *, lock: bool) -> Artifact | None:
    """Fetch an artifact from a space that is already resolved.

    :param space: the space
    :param artifact: its id, as the caller wrote it
    :param lock: hold the row until the transaction ends
    :returns: the artifact, or None for an id that is not one here
    """
    try:
        artifact_id = UUID(artifact)
    except ValueError:
        return None
    query = Artifact.objects().where(
        Artifact.id == artifact_id, Artifact.space_id == space.id
    )
    return await (query.lock_rows() if lock else query).first()


async def get_artifact(
    principal: Principal, alias: str, artifact: str, *, lock: bool = False
) -> Artifact | None:
    """Fetch an artifact, as its latest version describes it.

    :param principal: the reader
    :param alias: the reader's name for the space
    :param artifact: the artifact's id
    :param lock: hold it for a change; needs the right to write
    :raises reef.access.AccessDenied: for a space the reader cannot reach
    :raises reef.access.ReadOnlyMembership: for a viewer who asks for the lock
    :returns: the artifact, or None when that space has none by that id
    """
    resolve = resolve_writable_space if lock else resolve_space
    return await _find(await resolve(principal, alias), artifact, lock=lock)


async def get_version(artifact_id: UUID, number: int) -> ArtifactVersion | None:
    """Fetch one version of an artifact.

    :param artifact_id: the artifact, which :func:`get_artifact` returned
    :param number: the version number
    :returns: the version, or None
    """
    return (
        await ArtifactVersion.objects()
        .where(
            ArtifactVersion.artifact_id == artifact_id,
            ArtifactVersion.number == number,
        )
        .first()
    )


async def get_version_as_of(
    artifact_id: UUID, moment: datetime
) -> ArtifactVersion | None:
    """Fetch the version an artifact had at a moment in the past.

    :param artifact_id: the artifact, which :func:`get_artifact` returned
    :param moment: that moment; one with a time zone is converted to the
        naive local time the versions are stored in
    :returns: the newest version made by then, or None before the first
    """
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return (
        await ArtifactVersion.objects()
        .where(
            ArtifactVersion.artifact_id == artifact_id,
            ArtifactVersion.created_at <= moment,
        )
        .order_by(ArtifactVersion.number, ascending=False)
        .first()
    )


async def _read_sources(space: Space, based_on: list[Source]) -> list[tuple[UUID, int]]:
    """Look up the engrams a new version is based on.

    They are locked against deletion until the version is stored.

    :param space: the artifact's space, which must hold them all
    :param based_on: the engrams, by path
    :raises ArtifactRefused: ``artifact_sources`` for too many, or a version
        the engram never had; ``artifact_source_not_found`` for an unknown path
    :returns: each engram's id and the version that was read
    """
    if len(based_on) > MAX_SOURCES:
        raise ArtifactRefused("artifact_sources")
    if not based_on:
        return []
    if not all(_storable(source.path) for source in based_on):
        raise ArtifactRefused("artifact_source_not_found")
    rows = (
        await Engram.select(Engram.id, Engram.path, Engram.version)
        .where(
            Engram.space_id == space.id,
            Engram.path.is_in([source.path for source in based_on]),
        )
        .order_by(Engram.id)
        .lock_rows("KEY SHARE")
    )
    known = {row["path"]: row for row in rows}
    used: dict[UUID, int] = {}
    for source in based_on:
        engram = known.get(source.path)
        if engram is None:
            raise ArtifactRefused("artifact_source_not_found")
        version = engram["version"] if source.version is None else source.version
        if not 1 <= version <= engram["version"]:
            raise ArtifactRefused("artifact_sources")
        used.setdefault(engram["id"], version)
    return list(used.items())


async def _copied_sources(version_id: UUID) -> list[tuple[UUID | None, int]]:
    """Read the sources of a stored version, to give them to a new one.

    The engrams are locked against deletion first. One that is being deleted
    is waited for, and then counts as deleted.

    :param version_id: the stored version
    :returns: each engram's id, None for a deleted one, and the version read
    """
    query = ArtifactSource.select(
        ArtifactSource.engram_id, ArtifactSource.engram_version
    ).where(ArtifactSource.artifact_version_id == version_id)
    ids = [row["engram_id"] for row in await query if row["engram_id"]]
    if ids:
        await (
            Engram.select(Engram.id)
            .where(Engram.id.is_in(ids))
            .order_by(Engram.id)
            .lock_rows("KEY SHARE")
        )
    return [(row["engram_id"], row["engram_version"]) for row in await query]


async def save_artifact(
    principal: Principal,
    alias: str,
    *,
    title: str,
    kind: str,
    source: str,
    description: str,
    message: str,
    channel: str,
    based_on: list[Source] | None = None,
    artifact: str | None = None,
    expected_version: int | None = None,
    sources_from: UUID | None = None,
    keeps_data: bool | None = None,
    folder: str | None = None,
    via: AccessKind = AccessKind.WRITE,
) -> Artifact:
    """Keep a new artifact, or a further version of one.

    :param principal: who saves it
    :param alias: their name for the space
    :param title: its title
    :param kind: ``html``, ``svg``, ``mermaid``, ``markdown``, ``react``, ``slides`` or ``sheet``
    :param source: the complete source, stored exactly as given
    :param description: what it shows, which is what search reads
    :param message: why this version was made
    :param channel: who made the change, as on an engram's revision
    :param based_on: the engrams it was made from. None means none for a new
        artifact, and those of the previous version for a further one
    :param artifact: the artifact to add a version to; None makes a new one
    :param expected_version: the version the caller read; needed with
        ``artifact`` and only then
    :param keeps_data: allow artifact storage; omission preserves the prior version
    :param sources_from: an earlier version of this artifact whose sources to
        take over, instead of ``based_on`` or those of the previous version
    :param folder: the path of its folder, whose missing parts are made; empty
        means Unsorted. None leaves an existing artifact where it is
    :param via: how the save counts as a use by this person
    :raises ArtifactRefused: when it cannot be stored as asked
    :raises reef.folders.FolderError: for a folder path that is not one
    :raises reef.engrams.PrivateContentLeak: for personal text in a shared space
    :raises reef.access.AccessDenied: for a space they cannot reach or write
    :returns: the artifact as it now stands
    """
    _refuse_unusable(title, kind, source, description)
    if keeps_data is not None and type(keeps_data) is not bool:
        raise ArtifactRefused("artifact_data_kind")
    if keeps_data and kind not in {"html", "react"}:
        raise ArtifactRefused("artifact_data_kind")
    if (artifact is None) != (expected_version is None):
        raise ArtifactRefused("artifact_version_required")
    space = await resolve_writable_space(principal, alias)
    # Before the artifact is locked: deleting a folder holds the tree first too.
    folder_id, _ = await ensure_folder_path(principal, space.id, folder)
    existing = previous = None
    if artifact is not None:
        existing = await _find(space, artifact, lock=True)
        if existing is None:
            raise ArtifactRefused("artifact_not_found")
        if existing.kind != kind:
            raise ArtifactRefused("artifact_kind_fixed")
        if existing.version != expected_version:
            raise ArtifactRefused("version_conflict")
        previous = await get_version(existing.id, existing.version)
    if space.kind == SpaceKind.SHARED.value:
        await refuse_private_copy(
            principal,
            alias,
            "artifact",
            _words(title, description, source),
            _words(previous.title, previous.description, previous.source)
            if previous
            else "",
        )
    if based_on is None and previous is not None:
        used = await _copied_sources(sources_from or previous.id)
    else:
        used = await _read_sources(space, based_on or [])
    now = TimestampNow().python()
    if existing is None:
        saved = Artifact(
            id=uuid4(),
            space_id=space.id,
            title=title,
            kind=kind,
            description=description,
            version=1,
            created_at=now,
            updated_at=now,
        )
    else:
        saved = existing
        saved.title = title
        saved.description = description
        saved.version += 1
        saved.updated_at = now
    if folder is not None:
        saved.folder_id = folder_id
    await saved.save()
    version = ArtifactVersion(
        id=uuid4(),
        artifact_id=saved.id,
        number=saved.version,
        title=title,
        description=description,
        source=source,
        keeps_data=keeps_data
        if keeps_data is not None
        else bool(previous and previous.keeps_data),
        message=message.replace("\0", "").encode(errors="ignore").decode(),
        author_id=principal.person_id,
        channel=channel,
        created_at=now,
    )
    await version.save()
    if used:
        await ArtifactSource.insert(
            *(
                ArtifactSource(
                    artifact_version_id=version.id,
                    engram_id=engram_id,
                    engram_version=number,
                )
                for engram_id, number in used
            )
        )
    await Space.update({Space.version: Space.version + 1}).where(Space.id == space.id)
    await usage.record(principal, saved.id, via, kind="artifact")
    return saved


async def folder_of(artifact: Artifact) -> str | None:
    """Say which folder an artifact is in.

    :param artifact: the artifact, which :func:`get_artifact` returned
    :returns: the folder's path, or None for Unsorted
    """
    if artifact.folder_id is None:
        return None
    paths = await folder_paths([artifact.space_id])
    return paths.get(artifact.folder_id, {}).get("path")


async def sources_of(
    principal: Principal, version_ids: list[UUID]
) -> dict[UUID, list[dict]]:
    """Say what versions are based on, and how those engrams stand now.

    Reads no engram's text.

    :param principal: the reader
    :param version_ids: versions the reader may read
    :returns: per version that has any, its sources: ``path``, ``title``,
        ``version_used`` and ``state``, which is ``unchanged``, ``changed``,
        ``replaced`` or ``deleted``, the last without path or title
    """
    if not version_ids:
        return {}
    rows = await ArtifactSource.raw(
        "SELECT s.artifact_version_id, s.engram_version, "
        "e.id, e.path, e.title, e.version FROM artifact_sources s "
        "JOIN artifact_versions v ON v.id = s.artifact_version_id "
        "JOIN artifacts a ON a.id = v.artifact_id "
        "LEFT JOIN engrams e ON e.id = s.engram_id AND e.space_id = a.space_id "
        "WHERE s.artifact_version_id = ANY({}) ORDER BY e.path NULLS LAST, s.id",
        version_ids,
    )
    ids = list({row["id"] for row in rows if row["id"]})
    replaced = await replacement_refs(principal, ids) if ids else {}
    found: dict[UUID, list[dict]] = defaultdict(list)
    for row in rows:
        used = row["engram_version"]
        if row["id"] is None:
            source = {"version_used": used, "state": "deleted"}
        else:
            state = "unchanged" if row["version"] == used else "changed"
            source = {
                "path": row["path"],
                "title": row["title"],
                "version_used": used,
                "state": "replaced" if row["id"] in replaced else state,
            }
        found[row["artifact_version_id"]].append(source)
    return dict(found)


#: The artifacts whose latest version names these engrams as a source.
_BASED_ON_SQL = (
    "SELECT s.engram_id, a.id, a.space_id, a.title FROM artifact_sources s "
    "JOIN artifact_versions v ON v.id = s.artifact_version_id "
    "JOIN artifacts a ON a.id = v.artifact_id AND a.version = v.number "
    "WHERE s.engram_id = ANY({}) ORDER BY a.updated_at DESC, a.id"
)


async def artifacts_from(
    principal: Principal, engram_ids: list[UUID]
) -> dict[UUID, list[dict]]:
    """Name the artifacts whose latest version is based on these engrams.

    :param principal: the reader
    :param engram_ids: the engrams
    :returns: per engram that has any, the ``title``, ``artifact`` (its
        id) and ``ref`` of each,
        most recently changed first
    """
    if not engram_ids:
        return {}
    aliases = await alias_map(principal)
    rows = await ArtifactSource.raw(_BASED_ON_SQL, engram_ids)
    found: dict[UUID, list[dict]] = defaultdict(list)
    for row in rows:
        found[row["engram_id"]].append(
            {
                "title": row["title"],
                "artifact": str(row["id"]),
                "ref": artifact_ref(aliases[row["space_id"]], row["id"]),
            }
        )
    return dict(found)


#: What a search by words reads of an artifact.
_TEXT = f"({words_of('artifacts')})"

#: Artifacts whose title, description or tags match a question, read as engrams
#: are: in English and Dutch, any word counts and every word counts more. The
#: first condition is true for a question of tags alone, which finds them all.
_MATCHES_SQL = f"""
    {_QUERY_SQL.rstrip().rstrip(",")}
    SELECT artifacts.id,
        {_TEXT} @@ (query.english || query.dutch) AS every_word,
        ts_rank({_TEXT}, query.english_any || query.dutch_any,
            {_RANK_NORMALIZATION}) AS rank,
        updated_at
    FROM artifacts {TAGGED.format(table="artifacts")} CROSS JOIN query
    WHERE ({{}} OR {_TEXT} @@ (query.english_any || query.dutch_any))
        AND space_id = ANY({{}}){TAG_FILTER}
    ORDER BY every_word DESC, rank DESC, updated_at DESC, artifacts.id
    LIMIT {{}}
"""


#: The words that either language leaves out of a search. Both languages read
#: every text, so "the" counts as a word in Dutch and "de" in English. Ranking
#: by meaning makes up for that among engrams; here nothing would.
_COMMON_SQL = (
    "SELECT word FROM unnest({}::text[]) AS word "
    "WHERE ts_lexize('english_stem', word) = '{{}}' "
    "OR ts_lexize('dutch_stem', word) = '{{}}'"
)

_WORD = re.compile(r"\w+")


async def _without_common_words(questions: list[str]) -> list[str]:
    """Take the common words of both languages out of questions.

    :param questions: the questions as asked
    :returns: each with only the words that can point at an artifact, and
        with its quotes and minus signs
    """
    questions = [question.replace("\0", " ") for question in questions]
    words = {word.lower() for question in questions for word in _WORD.findall(question)}
    rows = await Artifact.raw(_COMMON_SQL, sorted(words))
    common = {row["word"] for row in rows}
    return [
        _WORD.sub(lambda m: "" if m[0].lower() in common else m[0], question)
        for question in questions
    ]


async def search_artifacts(
    principal: Principal,
    questions: list[str],
    alias: str | None,
    beside: list[dict],
    limit: int = 3,
) -> list[dict]:
    """Find the artifacts to show after the ordinary results of a search.

    First those whose own title, description or tags match, best first. With
    ``REEF_SEARCH_ACTIVATION`` on, the reader's own use lifts a match as it
    does an engram, but never past one that holds more of the words. Places
    left go to artifacts based on the engrams that were found, except for a
    question with a ``#tag``: that one only finds what has the tag itself.

    :param principal: who asks
    :param questions: what they ask; an artifact counts once, by its best match
    :param alias: stay inside this space, by the caller's name for it
    :param beside: the engrams that were found, in order: ``space`` and
        ``path``, and possibly ``question_indexes``
    :param limit: the most artifacts
    :returns: per artifact ``space``, ``artifact`` (its id), ``title``,
        ``description``, ``author``, ``updated_at``, ``ref`` and
        ``question_indexes``, the questions it was found for
    """
    aliases = await alias_map(principal)
    space_ids = {name: space_id for space_id, name in aliases.items()}
    if alias is not None:
        space_ids = {alias: space_ids[alias]} if alias in space_ids else {}
    if not space_ids:
        return []
    split = [await read_query(question) for question in questions]
    plain = {index for index, (_, tags) in enumerate(split) if not tags}
    beside = [
        {**engram, "question_indexes": indexes}
        for engram in beside
        if (indexes := [i for i in engram.get("question_indexes", [0]) if i in plain])
    ]
    asked: dict[tuple[str, tuple[str, ...]], list[int]] = defaultdict(list)
    words = await _without_common_words([words for words, _ in split])
    for index, (question, (_, tags)) in enumerate(zip(words, split, strict=True)):
        asked[question.strip(), tuple(tags)].append(index)
    settings = get_settings().search
    depth = max(limit, lifting.CANDIDATES) if settings.activation else limit
    ranks: dict[UUID, tuple] = {}
    found_for: dict[UUID, set[int]] = defaultdict(set)
    for (question, tags), indexes in asked.items():
        rows = await Artifact.raw(
            _MATCHES_SQL,
            question,
            question,
            bool(tags) and not question,
            list(space_ids.values()),
            list(tags),
            depth,
        )
        used = (
            await usage.current_activations(
                principal, [row["id"] for row in rows], "artifact"
            )
            if settings.activation
            else {}
        )
        lifted = {}
        for row in rows:
            share = lifting.used_share(used[row["id"]]) if row["id"] in used else 0.0
            rank = row["rank"] * (1 + settings.activation_lift * share)
            lifted[row["id"]] = (row["every_word"], rank, row["updated_at"])
        for found in sorted(lifted, key=lifted.get, reverse=True)[:limit]:
            ranks[found] = max(lifted[found], ranks.get(found, lifted[found]))
            found_for[found].update(indexes)
    chosen = sorted(ranks, key=lambda found: ranks[found], reverse=True)[:limit]
    if len(chosen) < limit and beside:
        for artifact_id, indexes in await _based_on(space_ids, beside):
            if artifact_id in ranks:
                continue
            if artifact_id not in chosen:
                if len(chosen) == limit:
                    continue
                chosen.append(artifact_id)
            found_for[artifact_id].update(indexes)
    if not chosen:
        return []
    rows = await Artifact.raw(
        "SELECT a.id, a.space_id, a.title, a.description, a.updated_at, "
        "v.author_id FROM artifacts a JOIN artifact_versions v "
        "ON v.artifact_id = a.id AND v.number = a.version WHERE a.id = ANY({})",
        chosen,
    )
    names = await display_names([row["author_id"] for row in rows if row["author_id"]])
    details = {row["id"]: row for row in rows}
    return [
        {
            "space": aliases[row["space_id"]],
            "artifact": str(row["id"]),
            "title": row["title"],
            "description": row["description"],
            "author": names.get(row["author_id"]),
            "updated_at": row["updated_at"].isoformat(),
            "ref": artifact_ref(aliases[row["space_id"]], row["id"]),
            "question_indexes": sorted(found_for[row["id"]]),
        }
        for row in (details[found] for found in chosen if found in details)
    ]


async def _based_on(
    space_ids: dict[str, UUID], engrams: list[dict]
) -> list[tuple[UUID, list[int]]]:
    """Name the artifacts based on engrams, in the order of those engrams.

    :param space_ids: the spaces to look in, by the reader's names for them
    :param engrams: ``space`` and ``path`` of each, and possibly
        ``question_indexes``
    :returns: artifact ids, each with the questions its engram was found for;
        an artifact comes once per engram
    """
    wanted = [engram for engram in engrams if engram["space"] in space_ids]
    if not wanted:
        return []
    ids = {
        (row["space_id"], row["path"]): row["id"]
        for row in await Engram.select(Engram.id, Engram.space_id, Engram.path).where(
            Engram.space_id.is_in([space_ids[engram["space"]] for engram in wanted]),
            Engram.path.is_in([engram["path"] for engram in wanted]),
        )
    }
    rows = await ArtifactSource.raw(_BASED_ON_SQL, list(ids.values()))
    found = []
    for engram in wanted:
        engram_id = ids.get((space_ids[engram["space"]], engram["path"]))
        found += [
            (row["id"], engram.get("question_indexes", [0]))
            for row in rows
            if row["engram_id"] == engram_id
        ]
    return found


async def latest_artifacts(
    principal: Principal, alias: str | None, limit: int = 10
) -> list[dict]:
    """List the most recently changed artifacts of each space.

    :param principal: the reader
    :param alias: one space, by the reader's name for it; all of them when None
    :param limit: how many to name per space
    :returns: per space that has any: ``space``, ``total`` and ``latest``, the
        ``title`` and ``ref`` of each, newest first
    """
    aliases = await alias_map(principal)
    rows = await Artifact.raw(
        "SELECT * FROM (SELECT id, space_id, title, "
        "count(*) OVER (PARTITION BY space_id) AS total, "
        "row_number() OVER (PARTITION BY space_id "
        "ORDER BY updated_at DESC, id) AS place "
        "FROM artifacts WHERE space_id = ANY({})) ranked "
        "WHERE place <= {} ORDER BY place",
        [space for space, name in aliases.items() if alias in (None, name)],
        limit,
    )
    found = []
    for space_id, name in aliases.items():
        mine = [row for row in rows if row["space_id"] == space_id]
        if mine:
            latest = [
                {"title": row["title"], "ref": artifact_ref(name, row["id"])}
                for row in mine
            ]
            found.append({"space": name, "total": mine[0]["total"], "latest": latest})
    return found


async def list_artifacts(principal: Principal) -> list[dict]:
    """List every artifact a person may read, for the website.

    :param principal: the reader
    :returns: per artifact its ``space``, ``artifact`` (the id),
        ``artifact_kind``, ``title``, ``description``, ``version``,
        ``updated_at`` and ``folder`` (``id``, ``name`` and ``path``, or None
        for Unsorted), most recently changed first; never its source
    """
    aliases = await alias_map(principal)
    if not aliases:
        return []
    rows = (
        await Artifact.select()
        .where(Artifact.space_id.is_in(list(aliases)))
        .order_by(Artifact.updated_at, ascending=False)
        .order_by(Artifact.id)
    )
    paths = await folder_paths(list(aliases))
    return [
        {
            "space": aliases[row["space_id"]],
            "artifact": str(row["id"]),
            "artifact_kind": row["kind"],
            "title": row["title"],
            "description": row["description"],
            "version": row["version"],
            "updated_at": row["updated_at"].isoformat(),
            "folder": (
                {key: found[key] for key in ("id", "name", "path")}
                if (found := paths.get(row["folder_id"]))
                else None
            ),
        }
        for row in rows
    ]


async def versions_of(artifact: Artifact) -> list[dict]:
    """List an artifact's versions, without their sources.

    :param artifact: the artifact, which :func:`get_artifact` returned
    :returns: per version its ``number``, ``message``, ``author`` (None when
        that person is gone) and ``created_at``, newest first
    """
    rows = (
        await ArtifactVersion.select(
            ArtifactVersion.number,
            ArtifactVersion.message,
            ArtifactVersion.author_id,
            ArtifactVersion.created_at,
        )
        .where(ArtifactVersion.artifact_id == artifact.id)
        .order_by(ArtifactVersion.number, ascending=False)
    )
    names = await display_names([row["author_id"] for row in rows if row["author_id"]])
    return [
        {
            "number": row["number"],
            "message": row["message"],
            "author": names.get(row["author_id"]),
            "created_at": row["created_at"].isoformat(),
        }
        for row in rows
    ]


def linked_ids(text: str) -> list[UUID]:
    """Read which artifacts a text links to.

    :param text: an engram's body, or part of one
    :returns: the ids, each once, in the order of the text
    """
    return list(dict.fromkeys(UUID(found) for found in _LINKED.findall(text)))


async def artifact_links(principal: Principal, alias: str, body: str) -> list[dict]:
    """Look up the artifacts an engram links to, in its own space.

    :param principal: the reader
    :param alias: the reader's name for the engram's space
    :param body: the engram's body
    :returns: per artifact its ``ref`` and ``title``, or ``missing`` when that
        space has none by that id
    """
    ids = linked_ids(body)
    if not ids:
        return []
    space = await resolve_space(principal, alias)
    rows = await Artifact.select(Artifact.id, Artifact.title).where(
        Artifact.id.is_in(ids), Artifact.space_id == space.id
    )
    titles = {row["id"]: row["title"] for row in rows}
    return [
        {"title": titles[found], "ref": artifact_ref(alias, found)}
        if found in titles
        else {"ref": artifact_ref(alias, found), "missing": True}
        for found in ids
    ]


async def engrams_linking(artifact: Artifact) -> list[dict]:
    """Name the engrams that link to an artifact, in its own space.

    Read from the text each time, so nothing kept can go out of date. Looking
    for the prefix first spares most engrams the slow ``lower``: 5,000 engrams
    of 6,000 characters took 7 ms instead of 124 ms on 24 December 2026.

    :param artifact: the artifact, which :func:`get_artifact` returned
    :returns: ``path`` and ``title`` of each, by path
    """
    rows = await Engram.raw(
        "SELECT path, title, body FROM engrams WHERE space_id = {} "
        "AND position({} in body) > 0 AND position({} in lower(body)) > 0 "
        "ORDER BY path",
        artifact.space_id,
        ARTIFACT_PREFIX,
        f"{ARTIFACT_PREFIX}{artifact.id}",
    )
    return [
        {"path": row["path"], "title": row["title"]}
        for row in rows
        if artifact.id in linked_ids(row["body"])
    ]


async def delete_artifact(principal: Principal, alias: str, artifact: str) -> int:
    """Delete an artifact with all its versions, for good.

    :param principal: who deletes it
    :param alias: their name for the space
    :param artifact: the artifact's id
    :raises ArtifactRefused: ``artifact_not_found``
    :raises reef.access.AccessDenied: for a space they cannot reach or write
    :returns: how many versions went with it
    """
    found = await get_artifact(principal, alias, artifact, lock=True)
    if found is None:
        raise ArtifactRefused("artifact_not_found")
    versions = await ArtifactVersion.count().where(
        ArtifactVersion.artifact_id == found.id
    )
    # The versions and their sources go with it, by the foreign keys.
    await Artifact.delete().where(Artifact.id == found.id)
    await Space.update({Space.version: Space.version + 1}).where(
        Space.id == found.space_id
    )
    audit.record_after_commit(
        audit.ARTIFACT_DELETED,
        actor=principal.person_id,
        space_id=found.space_id,
        artifact_id=found.id,
        versions=versions,
    )
    return versions
