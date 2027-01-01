"""Bounded self-serve admission into a personal account.

The existing seat count and closing date remain the emergency brakes. An
explicit exact-email cohort (or deliberate ``*``) and rolling-hour ceiling
bound the rollout further. Defaults admit nobody; existing accounts and
invitations continue through the ordinary subject-binding flow.

The database serializes seat/rate checks with identity creation. Admission
never grants shared-space membership; that still requires an invitation.
"""

from dataclasses import dataclass
from datetime import date

from reef.config import get_settings
from reef.identity import IdentityRow, _one
from reef.models import Person


@dataclass(frozen=True)
class DoorPolicy:
    """Whether the door admits anybody right now, and why not when it doesn't.

    ``reason`` is for the operator, never the visitor. A door that is shut
    because of a typo in a date looks exactly like one shut on purpose, and
    the difference is the sort of thing worth finding in a log on launch day
    rather than by reading this file.
    """

    is_open: bool
    seats: int
    reason: str


def door_policy(today: date | None = None) -> DoorPolicy:
    """Return whether the open door is admitting, from the environment.

    Every bound must be present. Requiring each is the fail-closed choice:
    a missing one means the door never opens, which is loud and gets noticed
    on launch day, where the opposite failure -- a door left open because a
    boolean was never flipped back -- is silent and gets noticed in December.

    :param today: clock override for tests; defaults to the local date
    :returns: the policy, carrying the seat ceiling when open
    """
    settings = get_settings()
    seats = settings.door.seats
    until = settings.door.until.strip()
    if seats <= 0:
        return DoorPolicy(False, 0, "REEF_OPEN_SEATS is unset or zero")
    if not until:
        return DoorPolicy(False, 0, "REEF_OPEN_UNTIL is unset")
    try:
        closes = date.fromisoformat(until)
    except ValueError:
        # A misspelled date must not read as "no limit". Failing closed here
        # costs a launch morning; failing open costs an unbounded one.
        return DoorPolicy(
            False, 0, f"REEF_OPEN_UNTIL is not a YYYY-MM-DD date: {until}"
        )
    # Inclusive: the door closes when that day ends, so an operator setting
    # today's date gets today, which is what naming a day means.
    if (today or date.today()) > closes:  # noqa: DTZ011
        return DoorPolicy(False, 0, f"the open door closed after {closes.isoformat()}")
    if settings.door.per_hour <= 0:
        return DoorPolicy(False, 0, "REEF_OPEN_PER_HOUR is unset or zero")
    if not settings.door.cohort.strip():
        return DoorPolicy(False, 0, "REEF_OPEN_COHORT is unset")
    return DoorPolicy(True, seats, "")


def in_cohort(email: str) -> bool:
    """Match exact verified addresses; a domain match never grants anything."""
    cohort = get_settings().door.cohort.strip().lower()
    return cohort == "*" or email.strip().lower() in {
        value.strip() for value in cohort.split(",") if "@" in value
    }


async def admit(email: str, subject: str, display_name: str) -> IdentityRow | None:
    """Admit a verified stranger against the seat count, or refuse.

    The mirror image of :func:`reef.invitations.allowlist`, which refuses to
    run unarmed because nobody would be accountable for the row. Here nobody
    *is* accountable, by design, and the ``joined_open_door`` flag is what
    keeps those rows distinguishable from the founding person's -- who also
    has no inviter -- and countable against the ceiling.

    Minting and binding happen together, so the row never exists in an
    unbound state and no half-made account is left sitting on the allowlist.

    :param email: the verified address from the OIDC claims
    :param subject: the provider's durable subject claim
    :param display_name: how members will see them
    :returns: the admitted identity, or None if the door is shut or full
    """
    policy = door_policy()
    if not policy.is_open or not in_cohort(email):
        return None
    return _one(
        await Person.raw(
            "SELECT * FROM reef_open_door_admit({}, {}, {}, {}, {})",
            email.strip().lower(),
            subject,
            display_name,
            policy.seats,
            get_settings().door.per_hour,
        )
    )
