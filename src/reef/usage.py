"""The usage log, and the activation computed from it.

**What is recorded.** Real use only: an engram was opened, or written. An engram
that merely appeared in a search result or in the index was not used, and
recording it would teach the system that whatever it shows is what matters.

**Whose it is.** One person's. The log and the activation are private to
the person they describe, also for engrams in a shared space. Row security
enforces that, and nothing here looks across people.

**Activation.** How readily an engram comes to mind for one person, from how
often and how recently they used it. It is the base-level term of ACT-R,
a model of human memory::

    activation = ln( sum over recent uses of  weight * age ** -0.5 )

Each use adds to it, and each contribution fades with the square root of
its age, so ten uses last month count for about as much as two today. Only
the most recent ``REEF_USAGE_WINDOW`` uses of an engram are counted.

Activation changes as time passes, without any new use. The stored value
is therefore a snapshot, refreshed by a job a little after each use. It is
good for ordering one person's engrams against each other, which is what it
is for. It is not comparable between people.

Everything here assumes it runs inside :func:`reef.db.transaction_scope`.
"""

import hashlib
from datetime import timedelta
from uuid import UUID, uuid4

from reef.access import Principal, arm
from reef.config import get_settings
from reef.jobs import REFRESH_ACTIVATION, enqueue
from reef.models import AccessKind, EngramAccess

#: How much each kind of use counts. A correction or something a person
#: explicitly asked to have remembered counts three times a routine read or write.
WEIGHTS: dict[AccessKind, float] = {
    AccessKind.READ: 1.0,
    AccessKind.WRITE: 1.0,
    AccessKind.CORRECT: 3.0,
    AccessKind.WEB: 1.0,
    AccessKind.REMEMBER: 3.0,
}

#: The formula of the module docstring, over the rows of :data:`_USES_SQL`.
#: Takes the youngest age in hours, minus the decay, and the window.
_ACTIVATION_SQL = (
    "ln(sum(weight * power(greatest("
    "extract(epoch FROM (LOCALTIMESTAMP - accessed_at)) / 3600.0, {}), {})) "
    "FILTER (WHERE recency <= {}))"
)

#: One person's uses, each numbered from the engram's most recent one. Takes
#: the person; a caller may add a condition before closing the subquery.
_USES_SQL = (
    "(SELECT engram_id, weight, accessed_at, row_number() OVER "
    "(PARTITION BY engram_id ORDER BY accessed_at DESC) AS recency "
    "FROM engram_access WHERE person_id = {}"
)


def current_session_id() -> str | None:
    """Return a stable label for the current assistant session, if there is one.

    A digest of the transport's session id rather than the id itself: the
    id is what a client presents to continue a session, and there is no
    reason to keep it in a table.

    The digest is cut to 32 characters to keep the column short. That is a
    label for grouping, not a security measure.

    :returns: 32 hexadecimal characters, or None outside an assistant
        session -- the web interface, the worker, a test
    """
    try:
        from fastmcp.server.dependencies import get_context

        raw = get_context().session_id
    except RuntimeError:
        return None
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


async def record(
    principal: Principal,
    engram_id: UUID,
    via: AccessKind,
    *,
    weight: float | None = None,
) -> None:
    """Record that the principal used an engram, and ask for a refresh.

    :param principal: the person who used the engram
    :param engram_id: the engram
    :param via: how it was used
    :param weight: explicit share of a read, or the existing kind's weight
    """
    await arm(principal)
    # Recording must never be what makes a read or a write fail. The insert
    # policy refuses a row about an engram the person cannot read, and a
    # refusal would abort the caller's whole transaction -- which can happen
    # to a legitimate caller whose membership is removed between their read
    # and this line. So the statement checks for itself and, when the engram
    # is not readable, inserts nothing. It answers the same way for an engram
    # that does not exist, so it tells the caller nothing either.
    #
    # The check also locks the person's own membership of the engram's space
    # (FOR KEY SHARE) until this transaction ends. Removing the member deletes
    # that row, so the removal waits for this transaction and then erases the
    # row written here; without the lock it could not see a row that is not
    # committed yet, and the row would stay behind, hidden. SKIP LOCKED means
    # a read never waits: if the membership is being removed right now,
    # nothing is recorded. The lock is shared, so a person's other reads do
    # not wait for each other either.
    recorded = await EngramAccess.raw(
        "WITH member AS MATERIALIZED ("
        "SELECT 1 FROM memberships m JOIN engrams e ON e.space_id = m.space_id "
        "WHERE e.id = {} AND m.person_id = {} FOR KEY SHARE OF m SKIP LOCKED) "
        "INSERT INTO engram_access (id, person_id, engram_id, via, weight, session_id) "
        "SELECT {}, {}, {}, {}, {}, {} "
        "WHERE EXISTS (SELECT 1 FROM member) RETURNING id",
        engram_id,
        principal.person_id,
        uuid4(),
        principal.person_id,
        engram_id,
        via.value,
        WEIGHTS[via] if weight is None else weight,
        current_session_id(),
    )
    if recorded:
        settings = get_settings().dream
        if settings.can_run:
            from reef.jobs import DREAM_GATHER, DREAM_TIME

            for kind, enabled in (
                (DREAM_TIME, settings.time),
                (DREAM_GATHER, settings.gather),
            ):
                if enabled:
                    await enqueue(
                        principal, kind, delay=timedelta(seconds=settings.delay_seconds)
                    )
        await enqueue(
            principal,
            REFRESH_ACTIVATION,
            delay=timedelta(seconds=get_settings().usage.refresh_delay_seconds),
        )


async def refresh_activation(principal: Principal) -> int:
    """Recompute the principal's activation for every engram they have used.

    Replaces what was stored. An engram the person can no longer read drops
    out: row security hides its log rows, so nothing is computed for it.
    Membership departure removes the old value along with that space's log
    rows. The person's membership rows are locked first, for the reason
    :func:`record` gives: a removal then waits and erases what is stored
    here, or has finished and its space is left out.

    :param principal: the person to recompute for
    :returns: how many engrams now carry an activation
    """
    await arm(principal)
    await EngramAccess.raw(
        "SELECT 1 FROM memberships WHERE person_id = {} FOR KEY SHARE",
        principal.person_id,
    )
    await EngramAccess.raw(
        "DELETE FROM engram_heat WHERE person_id = {}", principal.person_id
    )
    stored = await EngramAccess.raw(
        "INSERT INTO engram_heat "
        "(id, person_id, engram_id, activation, accesses, last_access) "
        "SELECT gen_random_uuid(), {}, engram_id, "
        + _ACTIVATION_SQL
        + ", count(*), max(accessed_at) FROM "
        + _USES_SQL
        + ") AS uses GROUP BY engram_id RETURNING engram_id",
        principal.person_id,
        get_settings().usage.min_age_hours,
        -get_settings().usage.decay,
        get_settings().usage.window,
        principal.person_id,
    )
    return len(stored)


async def activations(principal: Principal) -> dict[UUID, float]:
    """Return the principal's stored activation per engram.

    :param principal: the person whose activation to read
    :returns: engram id to activation; engrams never used are absent
    """
    await arm(principal)
    rows = await EngramAccess.raw(
        "SELECT engram_id, activation FROM engram_heat WHERE person_id = {}",
        principal.person_id,
    )
    return {row["engram_id"]: row["activation"] for row in rows}


async def current_activations(
    principal: Principal, engram_ids: list[UUID]
) -> dict[UUID, float]:
    """Compute the principal's activation of some engrams as it is now.

    The same formula and settings as :func:`refresh_activation`, read from
    the usage log rather than from the stored snapshot, so a use counts at
    once and an old use has faded. Runs in the caller's armed transaction:
    row security leaves only the person's own rows.

    :param principal: the person whose use counts
    :param engram_ids: the engrams to compute for
    :returns: engram id to activation; engrams the person never used are absent
    """
    if not engram_ids:
        return {}
    rows = await EngramAccess.raw(
        "SELECT engram_id, "
        + _ACTIVATION_SQL
        + " AS activation FROM "
        + _USES_SQL
        + " AND engram_id = ANY({}::uuid[])) AS uses GROUP BY engram_id",
        get_settings().usage.min_age_hours,
        -get_settings().usage.decay,
        get_settings().usage.window,
        principal.person_id,
        engram_ids,
    )
    return {row["engram_id"]: float(row["activation"]) for row in rows}
