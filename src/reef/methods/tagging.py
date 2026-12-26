"""Tagging: adding tags to engrams, files and artifacts, and taking them off.

One call covers all three kinds, because a person says "tag these" whatever
the things are. The website calls :func:`change_tags` too, for many at once.

**An engram's tags are part of its history.** So a change makes a new version
with the same text, which :func:`reef.methods.maintain.undo` takes back. Those
of a file or an artifact stand beside its content and have no history.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from reef.access import resolve_writable_space
from reef.artifacts import get_artifact
from reef.attachments import get_attachment
from reef.db import retry_deadlock, transaction_scope
from reef.engrams import save_engram
from reef.limits import TAG_BATCH
from reef.methods import Caller, MethodError, method
from reef.methods.find import _parse_ref
from reef.methods.maintain import _find, _refuse_meta
from reef.methods.refusals import refusals
from reef.models import Artifact, Attachment, Engram, Item
from reef.tags import LOG_TAG, clean_tag, clean_tags, set_tags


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
    return await retry_deadlock(
        lambda: change_tags(caller, refs, add or [], remove or [], TAG_BATCH)
    )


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
    removing = {clean_tag(name).lower() for name in remove} - {""}
    if not adding and not removing:
        raise MethodError("tags_needed")
    if LOG_TAG in {*adding, *removing}:
        raise MethodError("tag_log")
    if not 1 <= len(set(refs)) <= most:
        raise MethodError("tag_refs")
    found: dict[str, tuple[str, Engram | Attachment | Artifact]] = {}
    changed: dict[UUID, dict] = {}
    async with transaction_scope():
        for ref in dict.fromkeys(refs):
            with _named(ref):
                found[ref] = await _find_thing(caller, ref)
        held = await _hold([thing for _, thing in found.values()])
        # Saving an engram holds its space too. In one order, so that two calls
        # cannot each hold a space the other waits for.
        for ref, (space, thing) in sorted(
            found.items(), key=lambda entry: entry[1][1].space_id
        ):
            if thing.id not in changed:
                with _named(ref):
                    changed[thing.id] = await _change(
                        caller, space, held.get(thing.id), adding, removing
                    )
    return {
        "tagged": [
            {"ref": ref, **changed[thing.id]} for ref, (_, thing) in found.items()
        ]
    }


@contextmanager
def _named(ref: str) -> Iterator[None]:
    """Say in a refusal which thing it is about, and that nothing changed.

    :param ref: the thing
    :raises MethodError: the refusal, with its own code
    """
    try:
        yield
    except MethodError as refused:
        raise MethodError(
            refused.code,
            f"{ref}: {refused.message} Nothing in this call was changed.",
        ) from None


async def _find_thing(
    caller: Caller, ref: str
) -> tuple[str, Engram | Attachment | Artifact]:
    """Find one thing the caller may tag.

    :param caller: who is calling, inside a transaction
    :param ref: the thing
    :returns: the caller's name for its space, and the thing
    :raises MethodError: when there is none, or it cannot be tagged
    """
    parsed = _parse_ref(ref)
    if parsed is None:
        raise MethodError("tag_refs")
    if parsed.kind == "engram":
        _refuse_meta(parsed.locator)
        return parsed.space, await _find(caller, parsed.space, parsed.locator)
    with refusals():
        await resolve_writable_space(caller.principal, parsed.space)
        thing = await (get_attachment if parsed.kind == "file" else get_artifact)(
            caller.principal, parsed.space, parsed.locator
        )
    if thing is None:
        raise MethodError(
            "not_found" if parsed.kind == "file" else "artifact_not_found"
        )
    return parsed.space, thing


async def _hold(
    things: list[Engram | Attachment | Artifact],
) -> dict[UUID, Engram | Item]:
    """Hold everything before the first change, so a change to one waits.

    Were they held one by one, a save of the last could hold it and wait for
    the space, which this call would hold since it saved the first.

    :param things: the things, inside a transaction
    :returns: by id, what holds the tags of each: the engram, or the item of a
        file or an artifact. One that is gone by now is left out
    """
    held: dict[UUID, Engram | Item] = {}
    for table, ids in (
        (Engram, [thing.id for thing in things if isinstance(thing, Engram)]),
        (Item, [thing.id for thing in things if not isinstance(thing, Engram)]),
    ):
        if ids:
            rows = table.objects().where(table.id.is_in(ids))
            held |= {row.id: row for row in await rows.order_by(table.id).lock_rows()}
    return held


async def _change(
    caller: Caller,
    space: str,
    thing: Engram | Item | None,
    add: list[str],
    remove: set[str],
) -> dict:
    """Change the tags of one thing that is held.

    :param caller: who is calling, inside a transaction
    :param space: the caller's name for its space
    :param thing: what holds its tags, or None when it is gone by now
    :param add: the tags to add, cleaned
    :param remove: the tags to take off, cleaned and in lower case
    :returns: ``tags`` as they are now and, for an engram, ``version``
    :raises MethodError: when it is gone or the change is refused
    """
    if thing is None:
        raise MethodError("not_found")
    kept = [name for name in thing.tags if clean_tag(name).lower() not in remove]
    with refusals():
        tags = clean_tags([*kept, *add])
        if not isinstance(thing, Engram):
            if tags != thing.tags:
                await set_tags(thing.id, tags)
            return {"tags": tags}
        if tags != thing.tags:
            thing = await save_engram(
                caller.principal,
                space,
                thing.path,
                thing.body,
                message="Tags changed",
                tags=tags,
                expected_version=thing.version,
                channel=caller.writer,
                # Sorting things is no use of what they say.
                via=None,
            )
    return {"tags": list(thing.tags), "version": thing.version}
