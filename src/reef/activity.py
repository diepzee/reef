"""What changed across the caller's spaces: the awareness surface.

A shared space only works if its members can see what the others'
assistants wrote — otherwise the space drifts while everyone assumes it
stands still. Everything here reads under the same armed RLS session as
any other read, so activity in somebody else's personal space simply does
not come back.
"""

from datetime import UTC, datetime, timedelta

from reef.access import Principal, alias_map
from reef.artifacts import artifact_ref
from reef.library import display_name
from reef.models import ArtifactVersion, Attachment, AttachmentStatus, Revision
from reef.spaces import member_roster

_DEFAULT_WINDOW = timedelta(days=7)

_MAX_EVENTS = 100

#: Apart from the rest: many small changes to a chart hide no engram.
_MAX_ARTIFACT_EVENTS = 20


def _naive_local(moment: datetime) -> datetime:
    """Convert a possibly-aware moment to the naive local time rows store.

    :param moment: the moment to normalize
    :returns: the same instant, naive, in local time
    """
    if moment.tzinfo is not None:
        return moment.astimezone().replace(tzinfo=None)
    return moment


async def whats_new(
    principal: Principal,
    since: datetime | None = None,
    limit: int = _MAX_EVENTS,
) -> list[dict]:
    """List engram writes, artifact versions and file arrivals, newest first.

    Engram and artifact events carry the author's display name and the write message —
    the same accountability the revision history stores. File events carry
    no author, because attachments do not record one. An author whose
    person row is no longer visible reads as None rather than a guess.

    :param principal: the authenticated person
    :param since: include events after this moment; the last 7 days if None
    :param limit: maximum events returned, apart from the latest 20 artifact
        versions
    :returns: one dict per event, newest first
    """
    aliases = await alias_map(principal)
    cutoff = _naive_local(
        since if since is not None else datetime.now(UTC) - _DEFAULT_WINDOW
    )
    revisions = await Revision.select(
        Revision.path,
        Revision.title,
        Revision.message,
        Revision.created_at,
        Revision.author_id,
        Revision.engram_id.space_id,
    ).where(
        Revision.created_at > cutoff,
        Revision.channel.is_null() | (Revision.channel != "dream"),
    )
    files = await Attachment.select(
        Attachment.space_id,
        Attachment.object_key,
        Attachment.filename,
        Attachment.mime,
        Attachment.folder_id,
        Attachment.created_at,
    ).where(
        Attachment.created_at > cutoff,
        Attachment.status == AttachmentStatus.READY.value,
    )
    artifacts = await (
        ArtifactVersion.select(
            ArtifactVersion.artifact_id,
            ArtifactVersion.title,
            ArtifactVersion.message,
            ArtifactVersion.author_id,
            ArtifactVersion.created_at,
            ArtifactVersion.artifact_id.space_id,
        )
        .where(ArtifactVersion.created_at > cutoff)
        .order_by(ArtifactVersion.created_at, ascending=False)
        .limit(_MAX_ARTIFACT_EVENTS)
    )
    # Direct person reads are RLS-scoped to the caller's own row; co-member
    # names come from the roster functions, per space, like every other
    # surface that shows who is in the room.
    names: dict = {}
    for space_id in {r["engram_id.space_id"] for r in revisions} | {
        a["artifact_id.space_id"] for a in artifacts
    }:
        for member in await member_roster(space_id):
            names[member["person_id"]] = member["display_name"]
    from reef.folders import folder_paths

    paths = await folder_paths(list(aliases))
    events = [
        {
            "kind": "engram",
            "space": aliases[r["engram_id.space_id"]],
            "path": r["path"],
            "title": r["title"],
            "message": r["message"],
            "author": names.get(r["author_id"]),
            "at": r["created_at"],
        }
        for r in revisions
    ] + [
        {
            "kind": "file",
            "space": aliases[f["space_id"]],
            "key": f["object_key"],
            "filename": display_name(
                f["filename"] or "", f["object_key"], f["mime"] or ""
            ),
            "folder": paths.get(f["folder_id"], {}).get("path"),
            "author": None,
            "at": f["created_at"],
        }
        for f in files
    ]
    events.sort(key=lambda e: e["at"], reverse=True)
    events = events[:limit] + [
        {
            "kind": "artifact",
            "space": aliases[a["artifact_id.space_id"]],
            "ref": artifact_ref(aliases[a["artifact_id.space_id"]], a["artifact_id"]),
            "title": a["title"],
            "message": a["message"],
            "author": names.get(a["author_id"]),
            "at": a["created_at"],
        }
        for a in artifacts
    ]
    events.sort(key=lambda e: e["at"], reverse=True)
    return [{**e, "at": e["at"].isoformat()} for e in events]
