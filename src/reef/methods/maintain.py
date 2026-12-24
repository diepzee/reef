"""Maintain: ``correct``, ``undo`` and ``forget``.

Each takes an artifact in place of an engram and hands it to
:mod:`reef.methods.artifacts`.

- :func:`correct` replaces one exact passage of an engram.
- :func:`undo` restores an earlier version of an engram, as a new change.
- :func:`forget` deletes an engram or a file for good, in two calls: the
  first says what would go and gives a token, the second brings the token
  back. See :mod:`reef.methods.staged`.

**The persona.** It changes through ``instruct`` only, so all three refuse
its path before reading or writing anything. Other ``meta/`` paths are
refused as a write to them is.

**Privacy.** Nothing the caller sent -- a passage, a title, a file name --
is logged. Titles and file names appear only in the reply to the caller.
"""

from uuid import UUID

from reef import dreams, filetext
from reef.access import resolve_writable_space
from reef.attachments import S3ObjectStore, delete_attachment, get_attachment
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import (
    PERSONA_PATH,
    PROTECTED_PREFIX,
    EngramNotFound,
    InvalidPath,
    delete_engram,
    get_engram,
    normalize_path,
    save_engram,
)
from reef.methods import Caller, MethodError, forgetting, method, staged
from reef.methods.artifact_sharing import correct_shared, share_id
from reef.methods.artifacts import correct_artifact, forget_artifact, undo_artifact
from reef.methods.find import FILE_PREFIX
from reef.methods.logs import LOG_TAG
from reef.methods.refusals import refusals
from reef.models import AccessKind, Engram, Revision


def _refuse_meta(path: str) -> None:
    """Refuse the persona, and any other path under ``meta/``.

    The path is checked as sent and as normalized, so ``META/Persona`` does
    not slip past.

    :param path: the engram's path as the caller sent it
    :raises MethodError: ``use_instruct`` for the persona,
        ``protected_path`` for another ``meta/`` path
    """
    forms = {path, path.strip().lower()}
    try:
        forms.add(normalize_path(path))
    except InvalidPath:
        pass
    if PERSONA_PATH in forms:
        raise MethodError("use_instruct")
    if any(form.startswith(PROTECTED_PREFIX) for form in forms):
        raise MethodError("protected_path")


async def _find(caller: Caller, space: str, path: str) -> Engram:
    """Find an engram the caller may change, by the name it is stored under.

    An engram stored before paths were normalized keeps its name, so the
    path is tried as sent first, then normalized.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param path: the engram's path
    :returns: the engram
    :raises MethodError: ``not_found`` when there is none, and the refusals
        of :func:`reef.methods.refusals.refusals`
    """
    with refusals():
        await resolve_writable_space(caller.principal, space)
        engram = await get_engram(caller.principal, space, path)
        if engram is None:
            try:
                engram = await get_engram(caller.principal, space, normalize_path(path))
            except InvalidPath:
                engram = None
    if engram is None:
        raise MethodError("not_found")
    return engram


def _changed(space: str, engram: Engram) -> dict:
    """Shape what :func:`correct` and :func:`undo` return.

    :param space: the caller's name for the space
    :param engram: the engram as saved
    :returns: ``space``, ``engram`` (its path) and ``version``
    """
    return {"space": space, "engram": engram.path, "version": engram.version}


@method("correct")
async def correct(
    caller: Caller,
    reason: str,
    space: str | None,
    engram: str | None,
    old_text: str,
    new_text: str,
    message: str,
    expected_version: int | None = None,
    artifact: str | None = None,
) -> dict:
    """Replace one exact passage of an engram or artifact, and nothing else.

    The passage must occur exactly once. History keeps the old text and who
    changed it. A changed passage records a correction in the caller's
    usage log; replacing a passage with itself records no use.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param space: the caller's name for the space
    :param engram: the engram's path
    :param old_text: the passage to replace, exactly as the engram has it
    :param new_text: what takes its place
    :param message: what changed and why, kept in history
    :param expected_version: the version the change is based on; the one
        now, when None
    :param artifact: an artifact's id instead of ``engram``
    :returns: ``space``, ``engram`` and the new ``version``; for an artifact
        what :func:`reef.methods.artifacts.keep_artifact` returns
    :raises MethodError: ``one_target``, ``use_instruct``, ``protected_path``,
        ``unknown_space``, ``read_only``, ``not_found``,
        ``passage_not_found``, ``passage_ambiguous``, ``version_conflict``,
        ``engram_too_large`` or ``private_content``
    """
    if (engram is None) == (artifact is None):
        raise MethodError("one_target")
    if share_id(artifact):
        if space is not None:
            raise MethodError("artifact_target")
        return await correct_shared(
            caller, artifact, old_text, new_text, expected_version
        )
    if not space:
        raise MethodError("artifact_target")
    if artifact is not None:
        return await correct_artifact(
            caller, space, artifact, old_text, new_text, message, expected_version
        )
    _refuse_meta(engram)
    async with transaction_scope():
        current = await _find(caller, space, engram)
        found = current.body.count(old_text) if old_text else 0
        if found == 0:
            raise MethodError("passage_not_found")
        if found > 1:
            raise MethodError("passage_ambiguous")
        with refusals(current.path):
            saved = await save_engram(
                caller.principal,
                space,
                current.path,
                current.body.replace(old_text, new_text),
                message=message,
                expected_version=(
                    current.version if expected_version is None else expected_version
                ),
                channel=caller.writer,
                via=AccessKind.CORRECT if old_text != new_text else None,
            )
    return _changed(space, saved)


@method("undo")
async def undo(
    caller: Caller,
    reason: str,
    space: str | None = None,
    engram: str | None = None,
    version: int | None = None,
    dream: str | None = None,
    action: str | None = None,
    artifact: str | None = None,
    confirm: str | None = None,
) -> dict:
    """Restore an earlier version of an engram, as a new change.

    Versions number the engram's revisions in order, from 1. With no
    ``version`` the one before the current version comes back. Body, title
    and tags are restored; history keeps everything, the undone change
    included. A forgotten engram has no history left, so it cannot come
    back.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param space: the caller's name for the space
    :param engram: the engram's path
    :param version: the version to restore, or None for the one before this
    :param dream: a dream id instead of an engram; takes two calls
    :param action: undo just this action of the dream
    :param artifact: an artifact's id instead of an engram
    :param confirm: the staged token after the person's yes
    :returns: ``space``, ``engram`` and the new ``version``; for an artifact
        what :func:`reef.methods.artifacts.keep_artifact` returns
    :raises MethodError: ``one_target``, ``invalid_undo``, ``use_instruct``, ``protected_path``,
        ``unknown_space``, ``read_only``, ``not_found``,
        ``nothing_to_undo``, ``no_such_version``, ``version_conflict``,
        ``engram_too_large`` or ``private_content``
    """
    if dream is not None:
        if any(given is not None for given in (space, engram, version, artifact)):
            raise MethodError("invalid_undo")
        return await _undo_dream(caller, dream, action, confirm)
    if engram is not None and artifact is not None:
        raise MethodError("one_target")
    if space and artifact and action is None and confirm is None:
        return await undo_artifact(caller, space, artifact, version)
    if not space or not engram or action is not None or confirm is not None:
        raise MethodError("invalid_undo")
    _refuse_meta(engram)
    async with transaction_scope():
        current = await _find(caller, space, engram)
        wanted = current.version - 1 if version is None else version
        if wanted == current.version or (version is None and wanted < 1):
            raise MethodError("nothing_to_undo")
        if wanted < 1 or wanted > current.version:
            raise MethodError("no_such_version")
        revisions = (
            await Revision.objects()
            .where(Revision.engram_id == current.id)
            .order_by(Revision.created_at, Revision.id)
            .limit(1)
            .offset(wanted - 1)
        )
        if not revisions:
            raise MethodError("no_such_version")
        old = revisions[0]
        with refusals(current.path):
            saved = await save_engram(
                caller.principal,
                space,
                current.path,
                old.body,
                message=f"Undo to version {wanted}",
                title=old.title,
                tags=_restored_tags(current, old),
                expected_version=current.version,
                channel=caller.writer,
            )
    return _changed(space, saved)


async def _undo_dream(
    caller: Caller, dream: str, action: str | None, confirm: str | None
) -> dict:
    """Stage or perform an undo, binding consent to the current visible actions.

    :param caller: who asked
    :param dream: the dream id
    :param action: optional action id
    :param confirm: the first call's token
    :returns: a preview or the undo outcomes
    :raises MethodError: for an inaccessible subject or stale consent
    """
    try:
        dream_id = UUID(dream)
        action_id = UUID(action) if action else None
    except ValueError:
        raise MethodError("not_found") from None
    subject = await staged.take(caller, "undo_dream", confirm) if confirm else None
    async with transaction_scope():
        from reef.access import arm
        from reef.links import lock_typed_links
        from reef.models import DreamAction, Link, Membership

        await arm(caller.principal)
        await lock_typed_links()
        writable = [
            r["space_id"]
            for r in await Membership.select(Membership.space_id).where(
                Membership.person_id == caller.principal.person_id,
                Membership.role == "member",
            )
        ]
        if not writable:
            raise MethodError("not_found")
        query = DreamAction.objects().where(
            DreamAction.dream_id == dream_id, DreamAction.space_id.is_in(writable)
        )
        if action_id:
            query = query.where(DreamAction.id == action_id)
        rows = await query.order_by(DreamAction.position).lock_rows()
        if not rows:
            raise MethodError("not_found")
        snapshot = []
        for row in rows:
            model, target = (
                (Link, row.link_id) if row.link_id else (Engram, row.engram_id)
            )
            current = (
                await model.objects().where(model.id == target).lock_rows().first()
            )
            snapshot.append(
                [
                    str(row.id),
                    current.version if current else None,
                    row.undone_at.isoformat() if row.undone_at else None,
                ]
            )
        wanted = {
            "dream": str(dream_id),
            "action": str(action_id) if action_id else None,
            "snapshot": snapshot,
        }
        if confirm:
            if subject != wanted:
                raise MethodError("stale_token")
            await staged.consume(caller, confirm)
            try:
                return await dreams.undo_actions(
                    caller.principal, dream_id, action_id, channel=caller.writer
                )
            except dreams.DreamRefused as error:
                raise MethodError(error.code) from None
        return {
            "dream": str(dream_id),
            "effect": f"Undo {len(rows)} dream changes in spaces you may write. Later changes are kept and reported.",
            **staged.stage(caller, "undo_dream", wanted),
        }


def _restored_tags(current: Engram, old: Revision) -> list[str]:
    """Choose the tags an undo restores.

    Being a log is structure, not content, so a current ``log`` tag stays
    even when the old revision has none: logs tagged by a migration have no
    revision that carries it.

    :param current: the engram as it is now
    :param old: the revision being restored
    :returns: the old tags, plus ``log`` when the engram is a log now
    """
    tags = list(old.tags)
    if LOG_TAG in (current.tags or []) and LOG_TAG not in tags:
        tags.append(LOG_TAG)
    return tags


@method("forget")
async def forget(
    caller: Caller,
    reason: str,
    space: str,
    engram: str | None = None,
    file: str | None = None,
    artifact: str | None = None,
    confirm: str | None = None,
) -> dict:
    """Delete an engram or artifact, with its history, or a file, for good.

    Two calls. The first changes nothing: it says what would go, and gives a
    token. Show the person the effect and wait for a yes. The second call
    brings the token back as ``confirm`` for the same target, and deletes.
    A token for one target does not delete another.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param space: the caller's name for the space
    :param engram: the path of the engram to forget; or one of the others
    :param file: the key of the file to forget
    :param artifact: the id of the artifact to forget
    :param confirm: the token from the first call
    :returns: without ``confirm``, ``effect`` (plain text), ``token`` and
        ``expires_in``, plus ``next``, how to confirm; with it, ``forgotten``,
        a reference like :func:`reef.methods.find.open` takes
    :raises MethodError: ``one_target``, ``use_instruct``,
        ``protected_path``, ``unknown_space``, ``read_only``,
        ``not_found`` for a target that is missing or that the caller may
        not read, ``stale_token`` or ``not_configured``
    """
    if [engram, file, artifact].count(None) != 2:
        raise MethodError("one_target")
    if artifact is not None:
        return await forget_artifact(caller, space, artifact, confirm)
    if engram is not None:
        _refuse_meta(engram)
        return await _forget_engram(caller, space, engram, confirm)
    assert file is not None
    return await _forget_file(caller, space, file, confirm)


async def _forget_engram(
    caller: Caller, space: str, path: str, confirm: str | None
) -> dict:
    """Stage or carry out the forgetting of one engram.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param path: the engram's path
    :param confirm: the token, or None to stage
    :returns: what :func:`forget` returns
    :raises MethodError: as :func:`forget` does
    """
    if confirm is None:
        async with transaction_scope():
            current = await _find(caller, space, path)
            with refusals():
                resolved = await resolve_writable_space(caller.principal, space)
        effect = (
            f'This permanently deletes the engram "{current.title}" '
            f"({current.path}) and its whole history. It cannot be undone."
        )
        return {
            "effect": forgetting.shared(effect, space, resolved.kind),
            **forgetting.stage(
                caller,
                {
                    "space": space,
                    "engram": current.path,
                    "space_id": str(resolved.id),
                    "engram_id": str(current.id),
                },
            ),
        }
    names = {path}
    try:
        names.add(normalize_path(path))
    except InvalidPath:
        pass
    subject = await forgetting.take(
        caller, confirm, [{"space": space, "engram": n} for n in names]
    )
    try:
        with refusals():
            async with transaction_scope():
                resolved = await resolve_writable_space(caller.principal, space)
                current = await get_engram(caller.principal, space, subject["engram"])
                # The token was staged for one engram in one space. A new
                # engram at the same path, or the name now pointing at
                # another space, is something nobody has confirmed.
                if (
                    current is None
                    or str(resolved.id) != subject.get("space_id")
                    or str(current.id) != subject.get("engram_id")
                ):
                    raise EngramNotFound
                await delete_engram(caller.principal, space, subject["engram"])
    except EngramNotFound:
        raise MethodError("not_found") from None
    return {"forgotten": f"{space}/{subject['engram']}"}


async def _forget_file(
    caller: Caller, space: str, key: str, confirm: str | None
) -> dict:
    """Stage or carry out the forgetting of one stored file.

    :param caller: who is calling
    :param space: the caller's name for the space
    :param key: the file's key
    :param confirm: the token, or None to stage
    :returns: what :func:`forget` returns
    :raises MethodError: as :func:`forget` does
    """
    subject = {"space": space, "file": key}
    if confirm is None:
        with refusals():
            async with transaction_scope():
                resolved = await resolve_writable_space(caller.principal, space)
                attachment = await get_attachment(caller.principal, space, key)
                read = (
                    attachment is not None
                    and get_settings().reading.enabled
                    and await filetext.has_pages(attachment.id)
                )
        if attachment is None:
            raise MethodError("not_found")
        name = attachment.filename or key.rsplit("/", 1)[-1]
        gone = " and the text Reef read from it" if read else ""
        effect = (
            f'This permanently deletes the file "{name}" '
            f"({attachment.byte_size:,} bytes){gone}. It cannot be undone."
        )
        return {
            "effect": forgetting.shared(effect, space, resolved.kind),
            **forgetting.stage(caller, {**subject, "space_id": str(resolved.id)}),
        }
    staged_for = await forgetting.take(caller, confirm, [subject])
    with refusals():
        removed = await delete_attachment(
            caller.principal,
            space,
            key,
            store=S3ObjectStore(),
            expected_space_id=staged_for.get("space_id") or "",
        )
    if not removed:
        raise MethodError("not_found")
    return {"forgotten": f"{space}/{FILE_PREFIX}{key}"}
