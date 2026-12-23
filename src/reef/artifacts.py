"""Artifacts in storage: what an assistant made, kept with every version.

An artifact is a page, a chart, a diagram or a document. It lives in a space
like an engram does, but it is never memory: nothing here makes a vector, a
job or a usage record, and its source is never searched.

Every function here assumes it runs inside :func:`reef.db.transaction_scope`.
"""

import html
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from piccolo.columns.defaults.timestamp import TimestampNow

from reef import audit
from reef.access import (
    Principal,
    alias_map,
    resolve_space,
    resolve_writable_space,
)
from reef.engrams import refuse_private_copy
from reef.limits import (
    ARTIFACT_DESCRIPTION_CHARS,
    ARTIFACT_SOURCE_CHARS,
    ARTIFACT_TITLE_CHARS,
)
from reef.links import replacement_refs
from reef.models import (
    Artifact,
    ArtifactKind,
    ArtifactSource,
    ArtifactVersion,
    Engram,
    Space,
    SpaceKind,
)

#: What stands between the space and the id in an artifact's reference.
ARTIFACT_PREFIX = "artifact/"

#: The most engrams one version may name as its sources.
MAX_SOURCES = 20


_TAG = re.compile(r"<[^<>]*>")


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
) -> Artifact:
    """Keep a new artifact, or a further version of one.

    :param principal: who saves it
    :param alias: their name for the space
    :param title: its title
    :param kind: ``html``, ``svg``, ``mermaid`` or ``markdown``
    :param source: the complete source, stored exactly as given
    :param description: what it shows, which is what search reads
    :param message: why this version was made
    :param channel: who made the change, as on an engram's revision
    :param based_on: the engrams it was made from. None means none for a new
        artifact, and those of the previous version for a further one
    :param artifact: the artifact to add a version to; None makes a new one
    :param expected_version: the version the caller read; needed with
        ``artifact`` and only then
    :param sources_from: an earlier version of this artifact whose sources to
        take over, instead of ``based_on`` or those of the previous version
    :raises ArtifactRefused: when it cannot be stored as asked
    :raises reef.engrams.PrivateContentLeak: for personal text in a shared space
    :raises reef.access.AccessDenied: for a space they cannot reach or write
    :returns: the artifact as it now stands
    """
    _refuse_unusable(title, kind, source, description)
    if (artifact is None) != (expected_version is None):
        raise ArtifactRefused("artifact_version_required")
    space = await resolve_writable_space(principal, alias)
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
    await saved.save()
    version = ArtifactVersion(
        id=uuid4(),
        artifact_id=saved.id,
        number=saved.version,
        title=title,
        description=description,
        source=source,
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
    return saved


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
    rows = await ArtifactSource.raw(
        "SELECT s.engram_id, a.id, a.space_id, a.title FROM artifact_sources s "
        "JOIN artifact_versions v ON v.id = s.artifact_version_id "
        "JOIN artifacts a ON a.id = v.artifact_id AND a.version = v.number "
        "WHERE s.engram_id = ANY({}) ORDER BY a.updated_at DESC, a.id",
        engram_ids,
    )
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
