"""The usage log, and the activation computed from it.

**What is recorded.** Real use only: an engram, a file or an artifact was
opened, or written. One that merely appeared in a search result or in the
index was not used, and recording it would teach the system that whatever it
shows is what matters.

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

Files and artifacts have the same log, weights and formula as engrams. Only
their stored snapshot is left out, because search computes activation from the
log and nothing else reads the snapshot.

Everything here assumes it runs inside :func:`reef.db.transaction_scope`.
"""

import hashlib
import logging
from datetime import timedelta
from uuid import UUID, uuid4

from reef.access import Principal, arm
from reef.config import get_settings
from reef.db import DB
from reef.jobs import REFRESH_ACTIVATION, enqueue
from reef.models import AccessKind, EngramAccess
from reef.onboarding import client_family

log = logging.getLogger(__name__)

#: How much each kind of use counts. A correction or something a person
#: explicitly asked to have remembered counts three times a routine read or write.
WEIGHTS: dict[AccessKind, float] = {
    AccessKind.READ: 1.0,
    AccessKind.WRITE: 1.0,
    AccessKind.CORRECT: 3.0,
    AccessKind.WEB: 1.0,
    AccessKind.REMEMBER: 3.0,
}

#: Where an app puts its own id for the chat in what it sends with a call:
#: ChatGPT and Codex.
_CHAT_IDS = ("openai/session", "threadId")

#: What the label of a conversation starts with when it comes from such an id.
#: Any other label is of a connection, and an app can open one for every call.
CHAT_LABEL = "chat-"

#: What a use can be of: its column in the log and its table.
SUBJECTS: dict[str, tuple[str, str]] = {
    "engram": ("engram_id", "engrams"),
    "file": ("attachment_id", "attachments"),
    "artifact": ("artifact_id", "artifacts"),
}

#: The formula of the module docstring, over the rows of :data:`_USES_SQL`.
#: Takes the youngest age in hours, minus the decay, and the window.
_ACTIVATION_SQL = (
    "ln(sum(weight * power(greatest("
    "extract(epoch FROM (LOCALTIMESTAMP - accessed_at)) / 3600.0, {}), {})) "
    "FILTER (WHERE recency <= {}))"
)


#: What a use was of, whichever of the three it is.
_ANY_SUBJECT = "coalesce(engram_id, attachment_id, artifact_id)"


def _uses_sql(column: str) -> str:
    """Select one person's uses, each numbered from its subject's latest one.

    The SQL takes the person; a caller may add a condition before closing the
    subquery.

    :param column: a column of :data:`SUBJECTS` or :data:`_ANY_SUBJECT`, never
        a caller's text
    :returns: an open subquery with the subject as ``subject_id``
    """
    return (
        f"(SELECT {column} AS subject_id, weight, accessed_at, row_number() OVER "
        f"(PARTITION BY {column} ORDER BY accessed_at DESC) AS recency "
        f"FROM engram_access WHERE {column} IS NOT NULL AND person_id = {{}}"
    )


def current_session_id() -> str | None:
    """Return a stable label for the current conversation, if there is one.

    The app's own id for the chat when it sends one with the call, because
    somebody who returns to a chat gets a new transport session. Otherwise
    the transport's session id.

    A digest rather than the id itself: the transport's id is what a client
    presents to continue a session, and there is no reason to keep either in
    a table. An app could send any chat id, but it only ever groups the rows
    of the person it is signed in for.

    The digest is cut to 32 characters to keep the column short. That is a
    label for grouping, not a security measure.

    :returns: 32 characters, starting with :data:`CHAT_LABEL` when the app
        named the chat, or None outside an assistant
        session -- the web interface, the worker, a test
    """
    try:
        from fastmcp.server.dependencies import get_context

        context = get_context()
        request = context.request_context
        sent = (request.meta and request.meta.model_extra) if request else None
        chats = [sent[key] for key in _CHAT_IDS if sent and sent.get(key)]
        raw = str(chats[0]) if chats else context.session_id
    except RuntimeError:
        return None
    label = hashlib.sha256(raw.encode()).hexdigest()
    return (CHAT_LABEL + label if chats else label)[:32]


async def record(
    principal: Principal,
    subject_id: UUID,
    via: AccessKind,
    *,
    kind: str = "engram",
    weight: float | None = None,
) -> None:
    """Record that the principal used something, and for an engram ask for a refresh.

    :param principal: the person who used it
    :param subject_id: the engram, file or artifact
    :param via: how it was used
    :param kind: which of the three, a key of :data:`SUBJECTS`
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
    #
    # What can still go wrong is that the thing itself is being deleted. The
    # insert then waits for that and is refused, so it runs in a savepoint:
    # the use is dropped and the caller goes on.
    column, table = SUBJECTS[kind]
    savepoint = await DB.current_transaction.get().savepoint()
    try:
        recorded = await EngramAccess.raw(
            "WITH member AS MATERIALIZED ("
            f"SELECT 1 FROM memberships m JOIN {table} e ON e.space_id = m.space_id "
            "WHERE e.id = {} AND m.person_id = {} FOR KEY SHARE OF m SKIP LOCKED) "
            f"INSERT INTO engram_access (id, person_id, {column}, via, weight, session_id, client) "
            "SELECT {}, {}, {}, {}, {}, {}, {} "
            "WHERE EXISTS (SELECT 1 FROM member) RETURNING id",
            subject_id,
            principal.person_id,
            uuid4(),
            principal.person_id,
            subject_id,
            via.value,
            WEIGHTS[via] if weight is None else weight,
            current_session_id(),
            client_family(),
        )
    # Broad on purpose: whatever went wrong, the read or write must go on.
    except Exception as error:  # noqa: BLE001
        await savepoint.rollback_to()
        log.warning("usage: a use was not recorded (%s)", type(error).__name__)
        return
    await savepoint.release()
    # Dreams and the stored snapshot are about engrams only.
    if recorded and kind == "engram":
        settings = get_settings().dream
        if settings.can_run:
            from reef.jobs import DREAM_GATHER, DREAM_TIME

            for job, enabled in (
                (DREAM_TIME, settings.time),
                (DREAM_GATHER, settings.gather),
            ):
                if enabled:
                    await enqueue(
                        principal, job, delay=timedelta(seconds=settings.delay_seconds)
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
        "SELECT gen_random_uuid(), {}, subject_id, "
        + _ACTIVATION_SQL
        + ", count(*), max(accessed_at) FROM "
        + _uses_sql("engram_id")
        + ") AS uses GROUP BY subject_id RETURNING engram_id",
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
    principal: Principal, subject_ids: list[UUID], kind: str = "engram"
) -> dict[UUID, float]:
    """Compute the principal's activation of some things as it is now.

    The same formula and settings as :func:`refresh_activation`, read from
    the usage log rather than from the stored snapshot, so a use counts at
    once and an old use has faded. Runs in the caller's armed transaction:
    row security leaves only the person's own rows.

    :param principal: the person whose use counts
    :param subject_ids: the engrams, files or artifacts to compute for
    :param kind: which of the three, a key of :data:`SUBJECTS`
    :returns: id to activation; what the person never used is absent
    """
    if not subject_ids:
        return {}
    column, _ = SUBJECTS[kind]
    rows = await EngramAccess.raw(
        "SELECT subject_id, "
        + _ACTIVATION_SQL
        + " AS activation FROM "
        + _uses_sql(column)
        + f" AND {column} = ANY({{}}::uuid[])) AS uses GROUP BY subject_id",
        get_settings().usage.min_age_hours,
        -get_settings().usage.decay,
        get_settings().usage.window,
        principal.person_id,
        subject_ids,
    )
    return {row["subject_id"]: float(row["activation"]) for row in rows}


async def used_lately(principal: Principal, limit: int) -> list[dict]:
    """List what the principal used most and most recently, of all three kinds.

    Leaves out Reef's own engrams, which an assistant reads in every
    conversation, and files that never arrived.

    :param principal: the person whose use counts
    :param limit: how many at most
    :returns: what each is, where it is and what it is called, the most active
        first
    """
    await arm(principal)
    return await EngramAccess.raw(
        "SELECT i.kind, i.space_id, i.id, e.path, coalesce(e.title, a.title) AS title, "
        "a.kind AS artifact_kind, f.object_key, f.filename, f.mime "
        "FROM (SELECT subject_id, "
        + _ACTIVATION_SQL
        + " AS activation FROM "
        + _uses_sql(_ANY_SUBJECT)
        + ") AS uses GROUP BY subject_id) AS used "
        "JOIN items i ON i.id = used.subject_id "
        "LEFT JOIN engrams e ON e.id = i.id "
        "LEFT JOIN attachments f ON f.id = i.id "
        "LEFT JOIN artifacts a ON a.id = i.id "
        "WHERE e.path NOT LIKE 'meta/%' OR f.status = 'ready' OR a.id IS NOT NULL "
        "ORDER BY used.activation DESC, i.id LIMIT {}",
        get_settings().usage.min_age_hours,
        -get_settings().usage.decay,
        get_settings().usage.window,
        principal.person_id,
        limit,
    )
