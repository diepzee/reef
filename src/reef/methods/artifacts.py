"""Artifacts: keeping what an assistant made, and the artifact side of the
methods that open, correct, undo and forget.

:func:`keep_artifact` is a method of its own. The others are called by
:func:`reef.methods.find.open` and by :mod:`reef.methods.maintain`, because a
person says "change it" or "go back" whatever the thing is.

**Not memory.** Nothing here makes a vector or queues a job. Opening or saving
one is logged as this person's use, see :mod:`reef.usage`.

**Privacy.** Nothing an artifact says is logged. Its title appears only in
the reply to the caller.
"""

from datetime import datetime
from uuid import UUID

from reef import usage
from reef.access import Principal, resolve_writable_space
from reef.artifacts import (
    ArtifactRefused,
    Source,
    artifact_address,
    artifact_ref,
    delete_artifact,
    engrams_linking,
    folder_of,
    get_artifact,
    get_version,
    get_version_as_of,
    save_artifact,
    sources_of,
)
from reef.comments import open_comments
from reef.db import transaction_scope
from reef.engrams import PrivateContentLeak
from reef.methods import Caller, MethodError, forgetting, method
from reef.methods.artifact_sharing import replace_shared, share_id
from reef.methods.refusals import refusals
from reef.models import AccessKind, Artifact, ArtifactVersion
from reef.shares import live_shares
from reef.tags import tags_of

#: How many linking engrams the question before a deletion names.
_NAMED = 5

_PRIVATE = (
    "This would copy text from the person's personal space into a shared "
    "space. Leave that text out, or ask the person to share the engram it "
    "comes from first, with share. If the words only match by chance, write "
    "them differently."
)


async def _changed(space: str, artifact: Artifact) -> dict:
    """Shape what every change to an artifact returns.

    :param space: the caller's name for the space
    :param artifact: the artifact as saved
    :returns: ``space``, ``artifact`` (its id), ``version``, ``ref`` and
        ``url``, ``folder`` unless it is in Unsorted, and ``tags`` if any
    """
    ref = artifact_ref(space, artifact.id)
    folder = await folder_of(artifact)
    tags = (await tags_of([artifact.id])).get(artifact.id)
    return {
        "space": space,
        "artifact": str(artifact.id),
        "version": artifact.version,
        "ref": ref,
        **artifact_address(ref),
        **({"folder": folder} if folder else {}),
        **({"tags": tags} if tags else {}),
    }


async def _save(caller: Caller, space: str, **arguments) -> dict:
    """Save a version, with every refusal in plain words.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param arguments: the further arguments of
        :func:`reef.artifacts.save_artifact`
    :returns: what :func:`_changed` shapes
    :raises MethodError: when it is refused
    """
    with refusals():
        try:
            saved = await save_artifact(
                caller.principal, space, channel=caller.writer, **arguments
            )
        except PrivateContentLeak:
            raise MethodError("private_content", _PRIVATE) from None
    return await _changed(space, saved)


def _sources(based_on: list[dict] | None) -> list[Source] | None:
    """Read the list of engrams an assistant says it used.

    :param based_on: items with ``engram`` and possibly ``version``
    :returns: the sources, or None when no list was given
    :raises MethodError: ``artifact_sources`` for anything else
    """
    if based_on is None:
        return None
    sources = []
    for item in based_on:
        if not isinstance(item, dict) or not item.keys() <= {"engram", "version"}:
            raise MethodError("artifact_sources")
        path, version = item.get("engram"), item.get("version")
        if not isinstance(path, str) or type(version) not in (int, type(None)):
            raise MethodError("artifact_sources")
        sources.append(Source(path, version))
    return sources


@method("keep_artifact")
async def keep_artifact(
    caller: Caller,
    reason: str,
    space: str | None,
    title: str,
    kind: str,
    source: str,
    description: str,
    message: str | None = None,
    based_on: list[dict] | None = None,
    artifact: str | None = None,
    expected_version: int | None = None,
    keeps_data: bool | None = None,
    folder: str | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Keep something the assistant made, exactly as written.

    With ``artifact`` and ``expected_version`` it becomes the next version of
    that artifact; the earlier ones stay.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param space: the caller's name for the space
    :param title: its title
    :param kind: ``html``, ``svg``, ``mermaid``, ``markdown``, ``react``, ``slides`` or ``sheet``;
        React is one JSX or TSX file with a default export. The viewer
        provides react, recharts, lucide-react and Tailwind classes
    :param source: the complete source
    :param description: what it shows; search reads this and the title
    :param message: what changed and why, kept in history
    :param based_on: the engrams it was made from, each with ``engram`` (a
        path in the same space) and ``version`` (the one read). None keeps
        those of the version it replaces; an empty list clears them
    :param artifact: the id of the artifact to replace
    :param expected_version: the version the caller read, with ``artifact``
    :param keeps_data: enable storage for html or react; omission preserves it
    :param folder: folder path such as house/contracts, whose missing folders
        are made. None keeps an artifact where it is; empty means Unsorted
    :param tags: its tags. None keeps those it has; an empty list clears them
    :returns: ``space``, ``artifact`` (its id), ``version``, ``ref`` and
        ``url``, ``folder`` unless it is in Unsorted, and ``tags`` if any
    :raises MethodError: ``artifact_title``, ``artifact_description``,
        ``artifact_kind``, ``artifact_kind_fixed``, ``artifact_source``,
        ``artifact_too_large``, ``artifact_sources``,
        ``artifact_version_required``, ``version_conflict``,
        ``artifact_not_found``, ``artifact_source_not_found``,
        ``artifact_folder_shared``, ``artifact_tags_shared``,
        ``invalid_folder``, ``tag_too_long``, ``too_many_tags``,
        ``unknown_space``, ``read_only`` or ``private_content``
    """
    if artifact and share_id(artifact):
        if space is not None:
            raise MethodError("artifact_target")
        if keeps_data is not None:
            raise MethodError("artifact_data_shared")
        if folder is not None:
            raise MethodError("artifact_folder_shared")
        if tags is not None:
            raise MethodError("artifact_tags_shared")
        return await replace_shared(
            caller,
            artifact,
            title=title,
            kind=kind,
            source=source,
            description=description,
            expected_version=expected_version,
            based_on=based_on,
        )
    if not space:
        raise MethodError("artifact_target")
    sources = _sources(based_on)
    async with transaction_scope():
        return await _save(
            caller,
            space,
            title=title,
            kind=kind,
            source=source,
            description=description,
            message=message or ("Kept" if artifact is None else "Replaced"),
            based_on=sources,
            artifact=artifact,
            expected_version=expected_version,
            keeps_data=keeps_data,
            folder=folder,
            tags=tags,
        )


async def read_artifact(
    principal: Principal,
    space: str,
    artifact: str,
    moment: datetime | None,
    as_of: str | None,
    *,
    links: bool = True,
    via: AccessKind = AccessKind.READ,
) -> dict | None:
    """Read one artifact with its complete source, and record that when it is read as it is now.

    :param principal: the caller, inside a transaction
    :param space: the caller's name for the space
    :param artifact: its id
    :param moment: read it as it stood then, or None for now
    :param as_of: that moment as the caller wrote it
    :param links: also find the engrams that link to it
    :param via: how the person reads it
    :returns: the artifact, or None when there is none, or none yet. Now, and
        not in the past, with ``linked_from``: the engrams that link to it,
        ``folder`` unless it is in Unsorted, and ``tags`` if any
    :raises reef.access.AccessDenied: when the caller has no space of that name
    """
    current = await get_artifact(principal, space, artifact)
    if current is None:
        return None
    version = await (
        get_version(current.id, current.version)
        if moment is None
        else get_version_as_of(current.id, moment)
    )
    if version is None:
        return None
    if moment is None:
        await usage.record(principal, current.id, via, kind="artifact")
    based_on = (await sources_of(principal, [version.id])).get(version.id)
    linked = await engrams_linking(current) if links and moment is None else []
    grants = await live_shares(principal, space, artifact) if moment is None else []
    comments = await open_comments(principal, artifact, space=space)
    folder = await folder_of(current) if moment is None else None
    tags = (await tags_of([current.id])).get(current.id) if moment is None else None
    return {
        "kind": "artifact",
        "space": space,
        "artifact": str(current.id),
        "artifact_kind": current.kind,
        **artifact_address(artifact_ref(space, current.id)),
        **comments,
        **({"folder": folder} if folder else {}),
        **({"tags": tags} if tags else {}),
        "title": version.title,
        "description": version.description,
        "source": version.source,
        "keeps_data": version.keeps_data,
        **(
            {"version": version.number}
            if moment is None
            # Not "version": nobody should base a change on an old one.
            else {"as_of": as_of, "version_then": version.number}
        ),
        "updated_at": version.created_at.isoformat(),
        **(
            {
                "shares": [
                    {
                        key: value
                        for key, value in row.items()
                        if key not in {"artifact_id", "created_by"}
                    }
                    for row in grants
                ]
            }
            if grants
            else {}
        ),
        **({"based_on": based_on} if based_on else {}),
        **(
            {"linked_from": [{"space": space, **engram} for engram in linked]}
            if linked
            else {}
        ),
    }


async def _locked(
    caller: Caller, space: str, artifact: str
) -> tuple[Artifact, ArtifactVersion]:
    """Hold an artifact for a change, so a second one waits for this one.

    :param caller: who is calling, inside a transaction
    :param space: the caller's name for the space
    :param artifact: its id
    :returns: the artifact and its latest version
    :raises MethodError: ``artifact_not_found``, ``unknown_space`` or ``read_only``
    """
    with refusals():
        current = await get_artifact(caller.principal, space, artifact, lock=True)
        version = current and await get_version(current.id, current.version)
        if not current or not version:
            raise ArtifactRefused("artifact_not_found")
    return current, version


async def correct_artifact(
    caller: Caller,
    space: str,
    artifact: str,
    old_text: str,
    new_text: str,
    message: str,
    expected_version: int | None,
) -> dict:
    """Replace one exact passage of an artifact's source.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param artifact: its id
    :param old_text: the passage, which must occur exactly once
    :param new_text: what takes its place
    :param message: what changed and why, kept in history
    :param expected_version: the version the caller read, or None to change
        whatever is there now
    :returns: what :func:`keep_artifact` returns
    :raises MethodError: ``version_conflict``, ``passage_not_found``,
        ``passage_ambiguous``, or a refusal of :func:`keep_artifact`
    """
    async with transaction_scope():
        current, latest = await _locked(caller, space, artifact)
        if expected_version not in (None, current.version):
            raise MethodError("version_conflict")
        found = latest.source.count(old_text) if old_text else 0
        if found != 1:
            raise MethodError("passage_ambiguous" if found else "passage_not_found")
        return await _save(
            caller,
            space,
            title=current.title,
            kind=current.kind,
            source=latest.source.replace(old_text, new_text),
            description=current.description,
            message=message,
            artifact=artifact,
            expected_version=current.version,
            via=AccessKind.CORRECT,
        )


async def undo_artifact(
    caller: Caller, space: str, artifact: str, version: int | None
) -> dict:
    """Restore an earlier version of an artifact, as a new one.

    Source, title, description and sources come back.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param artifact: its id
    :param version: the version to restore, or None for the one before this
    :returns: what :func:`keep_artifact` returns, and ``restored``, the
        number of the version that came back
    :raises MethodError: ``nothing_to_undo``, ``no_such_version``,
        ``version_conflict`` when it changed during this call, or a
        refusal of :func:`keep_artifact`
    """
    async with transaction_scope():
        with refusals():
            seen = await get_artifact(caller.principal, space, artifact)
        current, _ = await _locked(caller, space, artifact)
        # "The one before" counts from what the caller could have seen, not
        # from a change this call had to wait for.
        if version is None and seen and seen.version != current.version:
            raise MethodError("version_conflict")
        wanted = current.version - 1 if version is None else version
        if wanted == current.version or (version is None and wanted < 1):
            raise MethodError("nothing_to_undo")
        if not 1 <= wanted <= current.version:
            raise MethodError("no_such_version")
        old = await get_version(current.id, wanted)
        if old is None:
            raise MethodError("no_such_version")
        saved = await _save(
            caller,
            space,
            title=old.title,
            kind=current.kind,
            source=old.source,
            description=old.description,
            message=f"Undo to version {wanted}",
            artifact=artifact,
            expected_version=current.version,
            sources_from=old.id,
            keeps_data=old.keeps_data,
        )
    return {**saved, "restored": wanted}


async def forget_artifact(
    caller: Caller, space: str, artifact: str, confirm: str | None
) -> dict:
    """Stage or carry out the deletion of an artifact with all its versions.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param artifact: its id
    :param confirm: the token, or None to stage
    :returns: what :func:`reef.methods.maintain.forget` returns
    :raises MethodError: ``artifact_not_found``, ``unknown_space``, ``read_only``,
        ``stale_token`` or ``not_configured``
    """
    try:
        artifact = str(UUID(artifact))
    except ValueError:
        pass
    subject = {"space": space, "artifact": artifact}
    if confirm is None:
        async with transaction_scope():
            current, _ = await _locked(caller, space, artifact)
            resolved = await resolve_writable_space(caller.principal, space)
            linked = [engram["path"] for engram in await engrams_linking(current)]
            grants = await live_shares(caller.principal, space, artifact)
        count = f"{current.version} version{'s' if current.version > 1 else ''}"
        effect = (
            f'This permanently deletes the artifact "{current.title}" and its '
            f"{count}. It cannot be undone."
        )
        effect = forgetting.shared(effect, space, resolved.kind)
        if grants:
            effect += f" Its {len(grants)} live shares stop too."
        if linked:
            link = "engram links" if len(linked) == 1 else "engrams link"
            names = ", ".join(linked[:_NAMED])
            more = len(linked) - _NAMED
            effect += f" {len(linked)} {link} to this artifact: {names}"
            effect += f" and {more} more." if more > 0 else "."
        return {
            "effect": effect,
            **forgetting.stage(caller, {**subject, "space_id": str(resolved.id)}),
        }
    staged_for = await forgetting.take(caller, confirm, [subject])
    with refusals():
        async with transaction_scope():
            resolved = await resolve_writable_space(caller.principal, space)
            if str(resolved.id) != staged_for.get("space_id"):
                raise ArtifactRefused("artifact_not_found")
            await delete_artifact(caller.principal, space, artifact)
    return {"forgotten": artifact_ref(space, UUID(artifact))}
