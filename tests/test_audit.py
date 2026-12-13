"""The privileged-act trail: that it records, and that it records only ids.

Some operations reach past the row policies through ``SECURITY DEFINER``
functions. That is deliberate -- no policy can express "the owner may remove
a member" without permitting much more -- and it means they carry
accountability rather than prevention. Others stay inside the policies but
destroy what would otherwise answer the question later. These assert that both
kinds leave a record, and that buying it did not quietly create a second copy
of the corpus somewhere else.
"""

import pytest
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

from reef import audit, telemetry
from reef.access import Principal
from reef.db import transaction_scope
from reef.invitations import allowlist
from reef.models import Membership
from reef.spaces import (
    SpaceError,
    create_space,
    delete_space,
    invite,
    leave_space,
    remove_member,
)


@pytest.mark.parametrize("person", ["wouter", "partner"])
async def test_rolled_back_leave_emits_no_audit(
    household, seed, recorded, person
) -> None:
    """Even a failure after leaving must not record an uncommitted departure."""
    before = await seed.fetch("SELECT * FROM memberships ORDER BY id")
    with pytest.raises(RuntimeError, match="abort"):
        async with transaction_scope():
            async with transaction_scope():
                await leave_space(principal_for(household[person]), "household")
            raise RuntimeError("abort")
    assert _actions(recorded) == []
    assert await seed.fetch("SELECT * FROM memberships ORDER BY id") == before
    assert (
        await seed.fetchval(
            "SELECT owner_person_id FROM spaces WHERE id = $1", household["shared"].id
        )
        == household["wouter"].id
    )


async def test_refused_leave_after_transfer_emits_no_audit(
    household, seed, recorded, monkeypatch
) -> None:
    """The helper's refusal rolls back ownership without announcing a transfer."""

    async def refuse(*args, **kwargs) -> list[dict]:
        """Represent a departure refused after ownership has been transferred."""
        return [{"removed": False, "person_erased": False}]

    monkeypatch.setattr(Membership, "raw", refuse)
    with pytest.raises(SpaceError, match="could not leave"):
        async with transaction_scope():
            await leave_space(principal_for(household["wouter"]), "household")
    assert _actions(recorded) == []
    assert (
        await seed.fetchval(
            "SELECT owner_person_id FROM spaces WHERE id = $1", household["shared"].id
        )
        == household["wouter"].id
    )


async def test_owner_leave_audit_waits_for_outer_commit(household, recorded) -> None:
    """A successful nested leave emits both events only after the outer commit."""
    async with transaction_scope():
        async with transaction_scope():
            await leave_space(principal_for(household["wouter"]), "household")
        assert _actions(recorded) == []
    assert _actions(recorded) == [audit.OWNERSHIP_TRANSFERRED, audit.MEMBER_LEFT]


@pytest.mark.parametrize("erased", [False, True])
async def test_leaving_records_the_person_and_erasure(
    household, seed, recorded, erased
) -> None:
    """Leaving records identifiers and reports an erased unused invitation."""
    if erased:
        await seed.execute(
            "DELETE FROM spaces WHERE id = $1", household["p_personal"].id
        )
    person = household["partner"]
    async with transaction_scope():
        result = await leave_space(principal_for(person), "household")
    assert "space.member_left" in _actions(recorded)
    event = next(
        span.attributes
        for span in recorded.spans
        if (span.attributes or {}).get("action") == "space.member_left"
    )
    assert event["actor_id"] == event["member_id"] == str(person.id)
    assert event["space_id"] == str(household["shared"].id)
    assert event["person_erased"] is erased
    assert result["person_erased"] is erased
    assert person.email not in _blob(recorded)
    assert "household" not in _blob(recorded)


def principal_for(person) -> Principal:
    """Build a principal for a seeded person.

    :param person: the person to act as
    :returns: the principal
    """
    return Principal(person_id=person.id, email=person.email)


class _Capture(SpanExporter):
    """Collects records in memory instead of shipping them anywhere."""

    def __init__(self) -> None:
        self.spans: list = []

    def export(self, spans) -> SpanExportResult:
        """Record the batch.

        :param spans: spans being exported
        :returns: always success
        """
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        """Nothing to release."""


@pytest.fixture
def recorded(monkeypatch):
    """Capture what the trail emits, offline.

    ``is_configured`` is forced true so :func:`reef.audit.record` runs, while
    ``send_to_logfire=False`` keeps the suite off the network.

    :param monkeypatch: pytest's monkeypatch fixture
    :returns: the exporter holding whatever was recorded
    """
    import logfire

    sink = _Capture()
    logfire.configure(
        service_name="reef-test",
        send_to_logfire=False,
        console=False,
        scrubbing=logfire.ScrubbingOptions(extra_patterns=telemetry.SCRUB_PATTERNS),
        additional_span_processors=[SimpleSpanProcessor(sink)],
    )
    monkeypatch.setattr(telemetry, "_configured", True)
    return sink


def _actions(sink: _Capture) -> list[str]:
    """Return the action name of every recorded privileged act.

    :param sink: the capturing exporter
    :returns: action names, in order
    """
    return [
        (span.attributes or {}).get("action")
        for span in sink.spans
        if (span.attributes or {}).get("action")
    ]


def _blob(sink: _Capture) -> str:
    """Flatten every recorded attribute into one searchable string.

    :param sink: the capturing exporter
    :returns: all attributes of all records, as text
    """
    return "".join(str(dict(span.attributes or {})) for span in sink.spans)


async def test_minting_an_invitation_is_recorded(household, recorded):
    """Spending budget on somebody is an act with an accountable actor."""
    me = principal_for(household["wouter"])
    async with transaction_scope():
        await allowlist(me, "recorded@example.test")
        assert _actions(recorded) == []

    assert audit.INVITE_MINTED in _actions(recorded)
    assert str(household["wouter"].id) in _blob(recorded)


async def test_admitting_and_removing_a_member_are_both_recorded(household, recorded):
    """The two acts that change who can read a space."""
    me = principal_for(household["wouter"])
    async with transaction_scope():
        await invite(me, "household", "joiner@example.test", display_name="Joiner")
        await remove_member(me, "household", "joiner@example.test")
        assert _actions(recorded) == []

    actions = _actions(recorded)
    assert audit.MEMBER_ADMITTED in actions
    assert audit.MEMBER_REMOVED in actions


async def test_the_trail_carries_no_addresses_or_content(household, recorded):
    """A trail holding the corpus would be the leak this work exists to close.

    The addresses below are supplied to the operations under test, so if any
    of them reached a record it would be through a field somebody added
    without thinking. Checked against the serialized attributes rather than
    named keys, which is what catches that.
    """
    me = principal_for(household["wouter"])
    async with transaction_scope():
        await invite(
            me, "household", "Secret-Person@example.test", display_name="Secret"
        )

    blob = _blob(recorded)
    for leaked in ("secret-person@example.test", "Secret-Person", "Secret"):
        assert leaked not in blob, f"{leaked!r} reached the trail"


async def test_erasing_an_account_is_recorded(graph, recorded):
    """The most consequential act of the four, and the least reversible."""
    from reef.account import delete_account_rows

    alice = await graph.person("erased@example.test", "Alice")
    await graph.personal_space(alice)
    async with transaction_scope():
        await delete_account_rows(principal_for(alice))

    assert audit.ACCOUNT_ERASED in _actions(recorded)


async def test_the_trail_is_inert_when_telemetry_is_off(monkeypatch):
    """A telemetry outage must never be able to fail the act being recorded."""
    monkeypatch.setattr(telemetry, "_configured", False)
    audit.record(audit.INVITE_MINTED, actor=__import__("uuid").uuid4())


async def test_destroying_a_space_is_recorded(tx, household, recorded):
    """The one act that leaves nothing behind to read afterwards.

    Unlike the acts above this stays inside the policies -- an owner deleting
    their own space is exactly what ``spaces_owner_delete`` permits. It is
    recorded because the rows are gone: without an entry made at the time,
    nothing can say the space existed or who ended it.
    """
    me = principal_for(household["wouter"])
    space_id = household["shared"].id
    await remove_member(me, "household", "partner@example.test")
    await delete_space(me, "household")

    assert audit.SPACE_DELETED in _actions(recorded)
    assert str(space_id) in _blob(recorded)


async def test_the_trail_never_carries_a_space_name(tx, household, recorded):
    """A slug is the user's words, so it stays out of the record like an engram would.

    Worth its own test because the deletion path is the one place a slug is
    the natural thing to reach for -- the id it records identifies a row that
    no longer exists, which is precisely the trade the trail makes.
    """
    me = principal_for(household["wouter"])
    await create_space(me, "sailing-holiday")
    await delete_space(me, "sailing-holiday")

    assert audit.SPACE_DELETED in _actions(recorded)
    assert "sailing-holiday" not in _blob(recorded)
