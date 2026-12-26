"""Tagging: adding tags to engrams, files and artifacts, and taking them off.

One call covers all three kinds, because a person says "tag these" whatever
the things are. The website calls :func:`change_tags` too, for many at once.

**An engram's tags are part of its history.** So a change makes a new version
with the same text, which :func:`reef.methods.maintain.undo` takes back. Those
of a file or an artifact stand beside its content and have no history.
"""

from uuid import UUID

from reef.access import resolve_writable_space
from reef.artifacts import get_artifact
from reef.attachments import get_attachment
from reef.db import transaction_scope
from reef.engrams import save_engram
from reef.limits import TAG_BATCH
from reef.methods import Caller, MethodError, method
from reef.methods.find import Ref, _parse_ref
from reef.methods.maintain import _find, _refuse_meta
from reef.methods.refusals import refusals
from reef.models import Engram, Item
from reef.tags import LOG_TAG, clean_tags, set_tags


@method("tag")
async def tag(
    caller: Caller,
    reason: str,
    refs: list[str],
    add: list[str] | None = None,
    remove: list[str] | None = None,
) -> dict:
    """Add tags to things, take tags off them, or both, all or nothing.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param refs: what to tag, at most :data:`~reef.limits.TAG_BATCH`, as
        :func:`reef.methods.find.recall` gives them
    :param add: the tags to add
    :param remove: the tags to take off, whatever their capitals
    :returns: what :func:`change_tags` returns
    :raises MethodError: what :func:`change_tags` raises
    """
    return await change_tags(caller, refs, add or [], remove or [], TAG_BATCH)


async def change_tags(
    caller: Caller, refs: list[str], add: list[str], remove: list[str], most: int
) -> dict:
    """Change the tags of several things, all or nothing.

    :param caller: who is calling
    :param refs: what to tag; a page or part at the end of one is passed over
    :param add: the tags to add
    :param remove: the tags to take off first
    :param most: how many refs the caller may give
    :returns: ``tagged``: per thing its ``ref``, its ``tags`` now and, for an
        engram, its ``version``, in the order given
    :raises MethodError: ``tag_refs``, ``tags_needed``, ``tag_log``,
        ``tag_too_long``, ``too_many_tags``, ``unknown_space``, ``read_only``,
        ``not_found``, ``artifact_not_found``, ``use_instruct``,
        ``protected_path`` or ``version_conflict``
    """
    with refusals():
        adding = clean_tags(add)
        removing = {name.lower() for name in clean_tags(remove)}
    if not adding and not removing:
        raise MethodError("tags_needed")
    if LOG_TAG in {*adding, *removing}:
        raise MethodError("tag_log")
    wanted = list(dict.fromkeys(refs))
    if not 1 <= len(wanted) <= most:
        raise MethodError("tag_refs")
    changed = {}
    async with transaction_scope():
        # In one order, so that two calls about the same things cannot each
        # hold what the other waits for.
        for ref in sorted(wanted):
            try:
                changed[ref] = await _change(caller, ref, adding, removing)
            except MethodError as refused:
                raise MethodError(
                    refused.code,
                    f"{ref}: {refused.message} Nothing in this call was changed.",
                ) from None
    return {"tagged": [{"ref": ref, **changed[ref]} for ref in wanted]}


async def _change(caller: Caller, ref: str, add: list[str], remove: set[str]) -> dict:
    """Change the tags of one thing.

    :param caller: who is calling, inside a transaction
    :param ref: the thing
    :param add: the tags to add, cleaned
    :param remove: the tags to take off, cleaned and in lower case
    :returns: ``tags`` as they are now and, for an engram, ``version``
    :raises MethodError: when it cannot be tagged
    """
    parsed = _parse_ref(ref)
    if parsed is None:
        raise MethodError("tag_refs")

    def changed(tags: list[str]) -> list[str]:
        """Work out the new tags.

        :param tags: the tags it has
        :returns: the tags it gets
        """
        kept = [name for name in tags if name.lower() not in remove]
        return clean_tags([*kept, *add])

    if parsed.kind != "engram":
        thing = await _locked(caller, parsed)
        with refusals():
            tags = changed(thing.tags)
        if tags != thing.tags:
            await set_tags(thing.id, tags)
        return {"tags": tags}
    _refuse_meta(parsed.locator)
    found = await _find(caller, parsed.space, parsed.locator)
    engram = await Engram.objects().where(Engram.id == found.id).lock_rows().first()
    if engram is None:
        raise MethodError("not_found")
    with refusals():
        tags = changed(engram.tags)
        if tags != engram.tags:
            engram = await save_engram(
                caller.principal,
                parsed.space,
                engram.path,
                engram.body,
                message="Tags changed",
                tags=tags,
                expected_version=engram.version,
                channel=caller.writer,
                # Sorting things is no use of what they say.
                via=None,
            )
    return {"tags": list(engram.tags), "version": engram.version}


async def _locked(caller: Caller, ref: Ref) -> Item:
    """Hold the item of a file or an artifact, so a second change waits.

    :param caller: who is calling, inside a transaction
    :param ref: the file or artifact
    :returns: its item
    :raises MethodError: ``unknown_space``, ``read_only``, ``not_found`` or
        ``artifact_not_found``
    """
    with refusals():
        await resolve_writable_space(caller.principal, ref.space)
        found = await (get_attachment if ref.kind == "file" else get_artifact)(
            caller.principal, ref.space, ref.locator
        )
    identifier: UUID | None = found and found.id
    item = await Item.objects().where(Item.id == identifier).lock_rows().first()
    if item is None:
        raise MethodError("not_found" if ref.kind == "file" else "artifact_not_found")
    return item
