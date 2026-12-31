"""One reviewed public example, never a lookup into somebody's stored content.

Withdraw by setting PUBLISHED to False; revoke copying alone with COPYABLE.
Already confirmed private copies remain ordinary owner-controlled notes.
Change REVISION whenever the reviewed copy changes, so stale previews refuse.
"""

from uuid import UUID, uuid5

from reef.access import Principal, resolve_writable_space
from reef.engrams import save_engram
from reef.models import Engram

PUBLISHED = True
COPYABLE = True
REVISION = "north-quay-v1"
TITLE = "A quiet afternoon at North Quay"
QUESTION = "In the synthetic North Quay trip, where do we meet if it is windy?"
PLAN = """This is an invented trip, not travel advice or a real booking.

## The plan

- **13:00 — Meet at the blue bench** beside North Quay's clock.
- **13:15 — Walk the harbour loop.** Leave an hour for stops.
- **14:30 — Visit the map room.** Keep the rest of the afternoon open.

## Decisions and why

- Meet outside so the group can find one clear landmark.
- If it is windy, meet **inside the map room by the west door** instead.
- Bring a packed lunch. Nothing in this example is a reservation.

## Still to decide

Choose a real date, check actual opening hours and agree the plan with your group
before using it for a real trip.
"""
SOURCE = """## Sample source: invented visitor note

“The blue bench is beside the quay clock. On windy afternoons, visitors can
meet inside the map room by the west door.”

Written for this Reef example. No venue, timetable, person or booking is real.
The source is included in full; there is no private file behind this excerpt.
"""
BODY = PLAN + "\n" + SOURCE
_COPY_NAMESPACE = UUID("1317f0a3-4f15-435b-ae8b-1e13c6b7cd57")


def copy_id(principal: Principal) -> UUID:
    """A per-owner, per-edition identity for retries, not an access credential."""
    return uuid5(_COPY_NAMESPACE, f"{principal.person_id}:{REVISION}")


async def existing_copy(principal: Principal) -> Engram | None:
    """Resolve only this owner's Personal note, including after a rename."""
    space = await resolve_writable_space(principal, "personal")
    return (
        await Engram.objects()
        .where(Engram.id == copy_id(principal), Engram.space_id == space.id)
        .first()
    )


async def make_copy(principal: Principal) -> Engram:
    """Create once in the surrounding API transaction; never overwrite edits.

    The advisory lock serializes two confirmations even before the note exists.
    No collaborator, link, grant or client-supplied content enters this write.
    """
    await Engram.raw(
        "SELECT pg_advisory_xact_lock(hashtextextended({}, 0))",
        f"trip-example:{copy_id(principal)}",
    )
    note = await existing_copy(principal)
    if note:
        return note
    return await save_engram(
        principal,
        "personal",
        f"trip-example-{copy_id(principal)}.md",
        BODY,
        title=TITLE,
        message=f"Confirmed private copy of synthetic example {REVISION}",
        tags=["example-trip"],
        expected_version=0,
        new_id=copy_id(principal),
        channel="person",
    )
