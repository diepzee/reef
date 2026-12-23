"""Permanent account erasure while preserving other members' shared spaces."""

from dataclasses import dataclass

from reef import audit
from reef.access import Principal, accessible_spaces, alias_map, arm
from reef.models import (
    Artifact,
    Attachment,
    Engram,
    Folder,
    MemberRole,
    Membership,
    Person,
    Revision,
    Space,
    SpaceKind,
)
from reef.spaces import SpaceError, lock_space


@dataclass
class AccountDeletion:
    """Rows affected by account deletion, plus object keys to erase post-commit."""

    deleted_spaces: list[str]
    transferred_spaces: list[str]
    file_keys: list[str]


async def delete_account_rows(principal: Principal) -> AccountDeletion:
    """Delete a person and private/sole-member data inside the current transaction.

    Shared spaces with another member survive: ownership moves deterministically
    to a remaining full member (or promotes a viewer when no member remains),
    and the departing person's membership disappears through the person FK.
    Their revision author references become ``NULL`` through ``ON DELETE SET
    NULL``. Personal and sole-member owned spaces are removed before the person.

    Object bytes cannot participate in the database transaction. Their keys
    are returned so the web response can remove them only after commit; a
    failure then leaves unreachable orphan bytes, never live metadata pointing
    at missing content.

    :param principal: authenticated person to erase
    :raises SpaceError: if a space the person owns cannot be locked
    :returns: deleted/transferred space aliases and post-commit file keys
    """
    # The person's own row is locked before anything is read. Handing them a
    # space, or admitting them to one, references this row: one under way
    # finishes first and is seen below, and a later one waits and then fails.
    # Without this, a space handed to them after the read below would be
    # deleted with them, members and all.
    await arm(principal)
    await Person.raw(
        "SELECT 1 FROM persons WHERE id = {} FOR UPDATE", principal.person_id
    )
    # accessible_spaces arms the principal; the person lookup has to come
    # after it, not before. Read first and the query runs unarmed, which once
    # persons carries a policy returns nothing -- and this function would
    # report that it deleted an account it had not touched.
    spaces = await accessible_spaces(principal)
    aliases = await alias_map(principal)
    person = await Person.objects().where(Person.id == principal.person_id).first()
    if person is None:
        return AccountDeletion([], [], [])

    deleted_spaces = []
    transferred_spaces = []

    # By id within each kind, so two deletions lock spaces in one order.
    for space in sorted(spaces, key=lambda space: (space.kind, str(space.id))):
        if space.kind == SpaceKind.PERSONAL.value:
            deleted_spaces.append(space)
            continue
        # Read after the person lock above, so this cannot become true later:
        # handing a space to this person needs a lock on their row.
        if space.owner_person_id != principal.person_id:
            continue
        # The space lock, before its members are read: nobody is admitted
        # or removed, and the space is not handed on, until this commits.
        # Only for spaces this person owns: locking a space somebody else
        # owns would wait for its owner, who may be waiting for this person.
        if await lock_space(space.id) != principal.person_id:
            # Skipping it would let the person delete below take the space
            # and its members with it.
            raise SpaceError(
                f"could not lock {aliases[space.id]!r} to hand it on; "
                "nothing was changed"
            )

        # A member's own account deletion takes no space lock, so a chosen
        # successor can still vanish. Choose again then: falling through
        # would delete the space with the person, and the others' memory.
        while remaining := await Membership.objects().where(
            Membership.space_id == space.id,
            Membership.person_id != principal.person_id,
        ):
            # Prefer a full member, then the lowest id, so the choice is
            # stable rather than dependent on row order.
            successor = min(
                remaining,
                key=lambda membership: (
                    membership.role != MemberRole.MEMBER.value,
                    str(membership.person_id),
                ),
            )
            # Both writes happen inside the database. Promoting a viewer
            # changes somebody else's membership row and reassigning the
            # space changes its owner away from the caller -- neither is
            # expressible as a row policy without permitting a great deal
            # more, so the authority check lives one line above the writes
            # instead.
            handed_over = await Space.raw(
                "SELECT reef_transfer_space_ownership({}, {}) AS ok",
                space.id,
                successor.person_id,
            )
            if handed_over and handed_over[0]["ok"]:
                audit.record_after_commit(
                    audit.OWNERSHIP_TRANSFERRED,
                    actor=principal.person_id,
                    space_id=space.id,
                    successor_id=successor.person_id,
                )
                transferred_spaces.append(aliases[space.id])
                break
        else:
            deleted_spaces.append(space)

    deleted_ids = [space.id for space in deleted_spaces]
    file_keys = (
        await Attachment.select(Attachment.object_key)
        .where(Attachment.space_id.is_in(deleted_ids))
        .output(as_list=True)
        if deleted_ids
        else []
    )
    deleted_spaces = [aliases[space.id] for space in deleted_spaces]

    # Delete space content explicitly while the principal's membership still
    # arms every write policy. Relying on simultaneous cascades from Person ->
    # Space -> Engram and Person -> Revision author can make Postgres run the
    # SET NULL author trigger against a revision whose engram cascade is already
    # in flight, violating the revision's engram FK.
    engram_ids = (
        await Engram.select(Engram.id)
        .where(Engram.space_id.is_in(deleted_ids))
        .output(as_list=True)
        if deleted_ids
        else []
    )
    if engram_ids:
        await Revision.delete().where(Revision.engram_id.is_in(engram_ids))
    if deleted_ids:
        # Takes its versions and their sources with it.
        await Artifact.delete().where(Artifact.space_id.is_in(deleted_ids))
        await Attachment.delete().where(Attachment.space_id.is_in(deleted_ids))
        await Folder.delete().where(Folder.space_id.is_in(deleted_ids))
        await Engram.delete().where(Engram.space_id.is_in(deleted_ids))
        await Space.delete().where(Space.id.is_in(deleted_ids))

    # Foreign-key actions now do the rest: surviving shared revisions
    # anonymize, invites retain their invitees, and memberships/promotions
    # belonging to this person disappear.
    await Person.delete().where(Person.id == principal.person_id)
    audit.record_after_commit(
        audit.ACCOUNT_ERASED,
        actor=principal.person_id,
        spaces_deleted=len(deleted_spaces),
        spaces_transferred=len(transferred_spaces),
    )

    return AccountDeletion(
        deleted_spaces=deleted_spaces,
        transferred_spaces=transferred_spaces,
        file_keys=file_keys,
    )
