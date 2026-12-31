"""Deliberate note invitations using existing promotion and membership rules.

No new delivery or analytics store. The confirmation binds a recipient to the
exact preview, and promotion plus invitation commit in one transaction.
"""

import json
from hashlib import sha256
from uuid import UUID

from reef import shared_reuse
from reef.access import AccessDenied, Principal, resolve_space
from reef.engrams import get_engram, normalize_path
from reef.invitations import invite_link, invite_message
from reef.methods import Caller, MethodError, staged
from reef.methods.share import share
from reef.models import Engram, Membership, Revision, Space
from reef.spaces import (
    SpaceError,
    _owned_shared_space,
    display_names,
    invite,
    lock_space,
    member_roster,
)

ACTION = "invite_from_note"


def digest(value: object) -> str:
    """Bind confirmation data without putting private text in a readable token."""
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def options(principal: Principal) -> dict:
    """Only a shared-space owner can grant another person its membership."""
    rows = await Membership.select(Membership.alias, Membership.space_id).where(
        Membership.person_id == principal.person_id
    )
    owned = await Space.select(Space.id).where(
        Space.owner_person_id == principal.person_id, Space.kind == "shared"
    )
    ids = {row["id"] for row in owned}
    return {"spaces": sorted(row["alias"] for row in rows if row["space_id"] in ids)}


async def roster_stamp(space_id: UUID) -> tuple[list[dict], str]:
    rows = await member_roster(space_id)
    members = [
        {
            "id": str(row["person_id"]),
            "name": row["display_name"],
            "email": row["email"],
        }
        for row in rows
    ]
    return members, digest(sorted(members, key=lambda row: row["id"]))


async def _receipt(
    principal: Principal,
    dest: Space,
    path: str,
    email: str,
    alias: str,
    *,
    measure: bool = False,
) -> dict:
    # A retry returns a link only while the intended recipient still has access.
    # It must never resurrect membership withdrawn after the first confirmation.
    members = await member_roster(dest.id)
    if not any(row["email"] == email for row in members):
        raise MethodError("stale_token")
    note = await get_engram(principal, alias, path)
    if note is None:
        raise MethodError("not_found")
    if measure:
        recipient = next(row["person_id"] for row in members if row["email"] == email)
        await shared_reuse.offered(principal, note.id, recipient)
    base = invite_link(dest.id)
    link = f"{base}/note/{note.id}?entry=invitation" if base else ""
    return {
        "link": link,
        "message": await invite_message(principal, email, link),
        "email": email,
        "space": alias,
        "path": note.path,
    }


async def prepare_or_confirm(
    principal: Principal, values: dict, confirm: str | None
) -> dict:
    """Preview first, then atomically promote and invite after explicit consent."""
    caller = Caller(principal, "person", None)
    source_space, path = values["space"], normalize_path(values["path"])
    destination, email = values["destination"], values["email"].strip().lower()
    if (
        len(email) > 255
        or email.count("@") != 1
        or any(c.isspace() for c in email)
        or not all(email.split("@"))
    ):
        raise SpaceError("Enter a valid recipient email address.")
    section = values.get("section")
    dest_path = normalize_path(values.get("to_path") or path)
    if path.startswith("meta/") or dest_path.startswith("meta/"):
        raise MethodError("protected_path")
    dest = await _owned_shared_space(principal, destination)
    # Serialise confirmations for this destination with changes that lock its row.
    if await lock_space(dest.id) != principal.person_id:
        raise MethodError("stale_token")
    if source_space != "personal" and source_space != destination:
        raise MethodError("unknown_space")
    if source_space != "personal" and (section is not None or dest_path != path):
        raise MethodError("stale_token")
    request = digest(values)
    if confirm:
        consent = await staged.take(caller, ACTION, confirm)
        if consent.get("request") != request or consent.get("destination") != str(
            dest.id
        ):
            raise MethodError("stale_token")
        # consume is concurrency-safe and rolls back with a failed invitation.
        try:
            await staged.consume(caller, confirm)
        except MethodError as error:
            if error.code != "used_token":
                raise
            return await _receipt(principal, dest, dest_path, email, destination)
    note = await get_engram(principal, source_space, path)
    if note is None:
        raise MethodError("not_found")
    if confirm:
        note = await Engram.objects().where(Engram.id == note.id).lock_rows().first()
        if note is None:
            raise MethodError("not_found")
    members, stamp = await roster_stamp(dest.id)
    if not confirm:
        if source_space == "personal":
            preview = await share(
                caller,
                "Preview note invitation",
                path,
                destination,
                section=section,
                to_path=dest_path,
            )
        else:
            preview = {
                "text": note.body,
                "effect": "The original stays in this shared space.",
                "token": None,
            }
        token = staged.stage(
            caller,
            ACTION,
            {
                "request": request,
                "source": str(note.id),
                "version": note.version,
                "destination": str(dest.id),
                "members": stamp,
                "promotion": preview["token"],
            },
        )
        return {
            "text": preview["text"],
            "effect": preview["effect"],
            "recipient": email,
            "members": members,
            "destination": destination,
            "path": dest_path,
            "original_moves": source_space == "personal",
            "access": "A new member can read and write every note, file and artifact in this space, including future additions. Existing members keep their current role. This is not access to only the selected note.",
            **token,
        }
    if (
        consent.get("source") != str(note.id)
        or consent.get("version") != note.version
        or consent.get("members") != stamp
    ):
        raise MethodError("stale_token")
    if source_space == "personal":
        await share(
            caller,
            "Confirm note invitation",
            path,
            destination,
            section=section,
            to_path=dest_path,
            confirm=consent["promotion"],
        )
    await invite(principal, destination, email)
    return await _receipt(principal, dest, dest_path, email, destination, measure=True)


async def source(
    principal: Principal, space_id: UUID, note_id: UUID, *, body: bool
) -> dict:
    """An opaque invitation URL is never authority; every read checks membership."""
    membership = (
        await Membership.objects()
        .where(
            Membership.person_id == principal.person_id, Membership.space_id == space_id
        )
        .first()
    )
    if membership is None:
        raise AccessDenied("not found")
    space = await resolve_space(principal, membership.alias)
    if space.kind != "shared":
        raise AccessDenied("not found")
    note = (
        await Engram.objects()
        .where(Engram.id == note_id, Engram.space_id == space_id)
        .first()
    )
    if note is None or note.path.startswith("meta/"):
        raise AccessDenied("not found")
    first = (
        await Revision.objects()
        .where(Revision.engram_id == note.id)
        .order_by(Revision.created_at)
        .first()
    )
    names = await display_names([first.author_id]) if first and first.author_id else {}
    result = {
        "space": membership.alias,
        "path": note.path,
        "title": note.title,
        "contributor": names.get(first.author_id) if first else None,
        "version": note.version,
    }
    if body:
        result["body"] = note.body
    return result
