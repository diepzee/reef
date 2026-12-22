"""Regression cases from the independent review, including unseen note shapes."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from functools import partial

import httpx
import pytest
from conftest import caller_for, save_as
from test_dream_gemini import quota_body

from reef.access import arm
from reef.config import DreamSettings, get_settings
from reef.db import transaction_scope
from reef.dream_model import GeminiDreamModel, Usage
from reef.dream_time import Clause, select_clauses
from reef.dream_time_job import _pause, run_person, run_space
from reef.dream_time_output import validate_output
from reef.dreams import DreamReader, DreamRefused
from reef.models import Dream, Space
from reef.spaces import outside_model_settings

TODAY = date(2027, 3, 15)
# Written independently of the dream world: ten records, then ten current notes.
HELD_OUT = [
    ("notulen", "Notulen", "De elektricien komt op 14 februari 2026.", False),
    ("vergadering", "Vergadering", "Mara zal op 2 maart 2026 bellen.", False),
    ("overleg", "Overleg", "De schilder komt op 3 januari 2026.", False),
    ("gesprek", "Gesprek", "De levering staat gepland op 7 juni 2026.", False),
    ("dagboek", "Dagboek", "Ik zal op 8 juli 2026 vertrekken.", False),
    ("minutes", "Minutes", "The surveyor will visit on 4 April 2026.", False),
    ("journal", "Journal", "The ferry is scheduled for 9 May 2026.", False),
    ("standup/12-01-2026", "Standup", "We will ship on 13 January 2026.", False),
    ("planning/2026_01", "Plan", "Bo comes on 10 January 2026.", False),
    ("planning/januari-2026", "Plan", "Bo komt op 10 januari 2026.", False),
    (
        "huis/elektricien",
        "Elektricien",
        "De elektricien komt op 14 februari 2026.",
        True,
    ),
    ("werk/telefoon", "Telefoon", "Mara zal op 2 maart 2026 bellen.", True),
    ("huis/schilder", "Schilder", "De schilder komt op 3 januari 2026.", True),
    ("bestelling", "Bestelling", "De levering staat gepland op 7 juni 2026.", True),
    ("reis", "Reis", "Ik zal op 8 juli 2026 vertrekken.", True),
    ("house/surveyor", "Surveyor", "The surveyor will visit on 4 April 2026.", True),
    ("travel/ferry", "Ferry", "The ferry is scheduled for 9 May 2026.", True),
    ("work/shipment", "Shipment", "We will ship on 13 January 2026.", True),
    ("visitor", "Visitor", "Bo comes on 10 January 2026.", True),
    ("bezoeker", "Bezoeker", "Bo komt op 10 januari 2026.", True),
]


def test_held_out_selection():
    """Report recall and record hits on twenty previously unseen notes."""
    selected = [bool(select_clauses(p, t, b, TODAY)) for p, t, b, _ in HELD_OUT]
    print(
        {
            "current_found": sum(selected[10:]),
            "current_total": 10,
            "records_touched": sum(selected[:10]),
            "records_total": 10,
        }
    )
    assert selected == [True] * 7 + [False] * 3 + [True] * 10


def test_label_outside_its_clause_is_refused():
    """A label can only land inside the clause it belongs to."""
    body = "Bo comes on 10 January 2026.\n\nKeep this.\n"
    clause = Clause(0, 29, body[:29], date(2026, 1, 10), insert_at=35)
    answer = {
        "describes_present": True,
        "changes": [
            {"index": 0, "status": "planned", "evidence_id": None, "outcome": None}
        ],
    }
    with pytest.raises(DreamRefused, match="unselected_change") as refused:
        validate_output(body, [clause], [[]], answer)
    assert (refused.value.clause, refused.value.check) == (0, "position")


def test_expired_validity_gets_its_own_label():
    """A validity date that passed is labelled expired, not planned."""
    body = "Passport valid until 4 March 2027."
    clauses = select_clauses("documents", "Documents", body, TODAY)
    answer = {
        "describes_present": True,
        "changes": [],
    }
    assert validate_output(body, clauses, [[]], answer) == body
    answer["changes"] = [
        {"index": 0, "status": "expired", "evidence_id": None, "outcome": None}
    ]
    assert (
        validate_output(body, clauses, [[]], answer)
        == "Passport valid until 4 March 2027 (expired)."
    )


@pytest.mark.parametrize(
    "answer",
    [
        {"describes_present": False, "changes": [{"index": 0}]},
        {"describes_present": True, "clauses": []},
        {"describes_present": True, "changes": [{"index": 3, "status": "planned"}]},
        {
            "describes_present": True,
            "changes": [
                {"index": 0, "status": "planned", "evidence_id": None, "outcome": None},
                {"index": 0, "status": "planned", "evidence_id": None, "outcome": None},
            ],
        },
    ],
)
def test_malformed_decisions_are_invalid(answer):
    """A record with changes, a missing list, a bad or repeated index all refuse."""
    body = "Bo comes on 10 January 2026."
    clauses = select_clauses("visitor", "Visitor", body, TODAY)
    with pytest.raises(DreamRefused, match="model_invalid"):
        validate_output(body, clauses, [[]], answer)


async def test_transfer_resets_consent(world):
    """An owner's consent never survives transfer, including transfer back."""
    owner, member, space = world
    async with transaction_scope():
        caller = caller_for(owner)
        await outside_model_settings(caller.principal, "team", True)
        await Space.raw(
            "SELECT reef_transfer_space_ownership({}, {})", space.id, member.id
        )
        assert not (await Space.objects().get(Space.id == space.id)).allow_outside_model
        await arm(caller_for(member).principal)
        await Space.raw("SELECT reef_allow_outside_model({}, true)", space.id)
        await Space.raw(
            "SELECT reef_transfer_space_ownership({}, {})", space.id, owner.id
        )
        assert not (await Space.objects().get(Space.id == space.id)).allow_outside_model


@pytest.fixture
async def consented(world, monkeypatch):
    """Prepare two stale notes and enable all consent gates."""
    for key in ("enabled", "time", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    caller = caller_for(world[0])
    for path in ("a", "b"):
        await save_as(caller, "personal", path, "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)
    return caller


class StructuredFake:
    """Return a conservative, structured past plan."""

    calls = 0

    def __init__(self, settings, *, persist):
        """Bind the usage recorder supplied by the job."""
        self.persist = persist

    async def rewrite(self, request):
        """Confirm current intent and mark each supplied span as planned."""
        type(self).calls += 1
        return {
            "describes_present": True,
            "changes": [
                {
                    "index": c["index"],
                    "status": "planned",
                    "evidence_id": None,
                    "outcome": None,
                }
                for c in request["clauses"]
            ],
        }


async def test_bad_note_does_not_discard_good_note(consented):
    """A refused first note must not prevent the second note being applied."""

    class Mixed(StructuredFake):
        async def rewrite(self, request):
            """Refuse the first request only."""
            if not self.calls:
                type(self).calls += 1
                raise DreamRefused("model_invalid")
            return await super().rewrite(request)

    result = await run_space(
        consented.principal, "personal", today=TODAY, model_factory=Mixed
    )
    assert result["status"] == "applied"
    assert Mixed.calls == 2
    await run_space(consented.principal, "personal", today=TODAY, model_factory=Mixed)
    assert Mixed.calls == 2


@pytest.mark.parametrize("method", ["read", "replaced_ids"])
async def test_reader_failure_never_leaves_planning(consented, monkeypatch, method):
    """Read failures are terminal, and never reach the provider."""

    async def fail(self):
        """Raise a sanitized test failure."""
        raise RuntimeError("private error")

    monkeypatch.setattr(DreamReader, method, fail)
    result = await run_space(
        consented.principal, "personal", model_factory=StructuredFake
    )
    assert result["reason_code"] == "planner_failed"
    async with transaction_scope():
        await arm(consented.principal)
        assert not await Dream.exists().where(Dream.status == "planning")


async def test_no_candidates_no_journal(world, monkeypatch):
    """Empty spaces do not accumulate dream journal rows."""
    for key in ("enabled", "time", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    caller = caller_for(world[0])
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)
    result = await run_space(caller.principal, "personal", model_factory=StructuredFake)
    assert result["reason_code"] == "no_candidates"
    async with transaction_scope():
        await arm(caller.principal)
        assert await Dream.count() == 0


@pytest.mark.parametrize(
    "status,evidence_id,outcome",
    [
        ("planned", None, "De loodgieter kwam."),
        ("planned", "e1", None),
        ("expired", None, "De loodgieter kwam."),
        ("happened", "invented", "De loodgieter kwam."),
        ("happened", None, "De loodgieter kwam."),
        ("unknown", None, None),
    ],
)
def test_unrecorded_outcomes_are_refused(status, evidence_id, outcome):
    """Neither a status nor an outcome text licenses a claim without evidence."""
    body = "De loodgieter komt op 12 januari 2026."
    clauses = select_clauses("huis", "Huis", body, TODAY)
    with pytest.raises(DreamRefused):
        validate_output(
            body,
            clauses,
            [[]],
            {
                "describes_present": True,
                "changes": [
                    {
                        "index": 0,
                        "status": status,
                        "evidence_id": evidence_id,
                        "outcome": outcome,
                    }
                ],
            },
        )


async def test_whole_note_record_veto_and_no_retry(consented):
    """A model's historical-record decision leaves the note alone on later runs."""

    class Record(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Identify a record missed by the lexical filter."""
            type(self).calls += 1
            return {"describes_present": False, "changes": []}

    await run_space(consented.principal, "personal", model_factory=Record)
    assert Record.calls == 2
    await run_space(consented.principal, "personal", model_factory=Record)
    assert Record.calls == 2
    await save_as(consented, "personal", "a", "Bo comes on 11 January 2026.")
    await run_space(consented.principal, "personal", model_factory=Record)
    assert Record.calls == 3


async def test_daily_budget_survives_jobs_and_preserves_completed_work(consented):
    """A stopped batch applies prepared work, and later jobs share its spend."""

    class Costly(StructuredFake):
        sent = 0

        async def rewrite(self, request):
            """Reserve a costly call before simulating a provider response."""
            await self.persist(Usage(10, 10, 600_000 * (self.sent + 1)))
            type(self).sent += 1
            return await super().rewrite(request)

    result = await run_space(consented.principal, "personal", model_factory=Costly)
    assert result["status"] == "applied"
    assert result["note_refusals"] == ["daily_cost_cap"]
    assert Costly.sent == 1
    await save_as(consented, "personal", "c", "Bo comes on 11 January 2026.")
    result = await run_space(consented.principal, "personal", model_factory=Costly)
    assert result["reason_code"] == "daily_cost_cap"
    assert Costly.sent == 1


async def test_switch_off_during_model_closes_row(consented, monkeypatch):
    """Turning dreaming off after planning refuses the durable header."""

    class Off(StructuredFake):
        async def rewrite(self, request):
            """Turn off the switch after preparing valid output."""
            output = await super().rewrite(request)
            monkeypatch.setattr(get_settings().dream, "enabled", False)
            return output

    result = await run_space(consented.principal, "personal", model_factory=Off)
    assert result["status"] == "refused"
    assert result["reason_code"] == "dream_disabled"
    async with transaction_scope():
        await arm(consented.principal)
        assert not await Dream.exists().where(Dream.status == "planning")


async def test_apply_refusal_is_per_note(consented, monkeypatch):
    """A late per-note guard cannot discard another valid prepared action."""
    from reef import dreams

    original = dreams._apply_one
    calls = []

    async def fail_one(*args):
        """Refuse the second action, after the first has been written."""
        calls.append(1)
        if len(calls) == 2:
            raise DreamRefused("facts_lost")
        return await original(*args)

    monkeypatch.setattr(dreams, "_apply_one", fail_one)
    result = await run_space(
        consented.principal, "personal", model_factory=StructuredFake
    )
    assert result["status"] == "applied"
    assert result["skipped"] == 1


def test_happened_requires_this_clauses_evidence():
    """Evidence for another clause cannot authorize the target's outcome."""
    body = "Bo comes on 10 January 2026."
    clauses = select_clauses("visitor", "Visitor", body, TODAY)
    record = {
        "id": "e1",
        "path": "receipt",
        "own": False,
        "text": "Bo delivered the parcel on 10 January 2026.",
    }
    output = {
        "describes_present": True,
        "changes": [
            {
                "index": 0,
                "status": "happened",
                "evidence_id": "e1",
                "outcome": "Bo delivered the parcel",
            }
        ],
    }
    assert validate_output(body, clauses, [[record]], output) == (
        "Bo comes on 10 January 2026"
        " (planned; outcome: Bo delivered the parcel, see [[receipt]])."
    )
    with pytest.raises(DreamRefused, match="unsupported_outcome"):
        validate_output(body, clauses, [[]], output)
    output["changes"][0]["outcome"] = "Bo delivered the parcel and paid"
    with pytest.raises(DreamRefused, match="unsupported_outcome") as refused:
        validate_output(body, clauses, [[record]], output)
    assert refused.value.check == "outcome_not_quoted"


@pytest.mark.parametrize(
    ("record", "outcome", "accepted"),
    [
        ("The visit was cancelled on 12 January 2026.", "went ahead", False),
        ("The parcel was not delivered on 12 January 2026.", "delivered", False),
        ("The parcel was not delivered on 12 January 2026.", "parcel was", True),
        ("The parcel was delivered on 12 January 2026.", "Parcel  was delivered", True),
        ("The parcel was delivered on 12 January 2026.", "cel was", False),
        ("The parcel was not yet delivered on 12 January 2026.", "delivered", False),
        ("The parcel wasn't delivered on 12 January 2026.", "delivered", False),
        ("The parcel never got delivered on 12 January 2026.", "delivered", False),
        ("Het pakje is niet op tijd geleverd op 12 januari 2026.", "geleverd", False),
        (
            "Not on Monday. The parcel was delivered on 12 January 2026.",
            "delivered",
            True,
        ),
        (
            "The parcel was supposed to be delivered on 12 January 2026.",
            "delivered",
            False,
        ),
        ("Het pakje zou geleverd worden op 12 januari 2026.", "geleverd", False),
    ],
)
def test_outcome_is_a_verbatim_quote(record, outcome, accepted):
    """An outcome is a whole-word span of its record, never after a negation."""
    body = "The parcel comes on 10 January 2026."
    clauses = select_clauses("parcel", "Parcel", body, TODAY)
    evidence = [[{"id": "e1", "path": "log", "own": False, "text": record}]]
    output = {
        "describes_present": True,
        "changes": [
            {"index": 0, "status": "happened", "evidence_id": "e1", "outcome": outcome}
        ],
    }
    if accepted:
        assert "see [[log]]" in validate_output(body, clauses, evidence, output)
    else:
        with pytest.raises(DreamRefused, match="unsupported_outcome"):
            validate_output(body, clauses, evidence, output)


def _quoted_outcome(outcome):
    """Validate one outcome quoted exactly from its evidence record."""
    body = "The parcel comes on 10 January 2026."
    clauses = select_clauses("parcel", "Parcel", body, TODAY)
    text = f"Note: {outcome} on 12 January 2026."
    evidence = [[{"id": "e1", "path": "log", "own": False, "text": text}]]
    output = {
        "describes_present": True,
        "changes": [
            {"index": 0, "status": "happened", "evidence_id": "e1", "outcome": outcome}
        ],
    }
    return validate_output(body, clauses, evidence, output)


@pytest.mark.parametrize(
    "outcome",
    [
        "[[x]] delivered",
        "[x](y) delivered",
        "**delivered**",
        "_delivered_",
        "`delivered`",
        "<b>delivered</b>",
        "~~not~~ delivered",
        "delivered | late",
        "delivered\\",
        "delivered\nlate",
        "delivered\u200blate",
    ],
)
def test_outcome_carries_no_markup(outcome):
    """Markup, control characters and line breaks may not enter a label."""
    with pytest.raises(DreamRefused, match="model_invalid") as refused:
        _quoted_outcome(outcome)
    assert refused.value.check == "outcome_shape"


@pytest.mark.parametrize(
    "outcome",
    [
        "delivered for ~45 euro",
        "paid € 45",
        "paid 50% up front",
        "done (late)",
        'marked "delivered"',
        "marked “delivered” and ‘signed’",
        "delivered + signed, order #12 & 13",
    ],
)
def test_outcome_keeps_ordinary_symbols(outcome):
    """An exact quote passes with punctuation, currency, percent and brackets."""
    assert f"outcome: {outcome}, see [[log]]" in _quoted_outcome(outcome)


async def test_hard_exclusions_are_not_sent_as_evidence(consented):
    """Stored-file notes and dated paths never appear in provider inputs."""
    for path in ("file/receipt", "archive/2026_01", "archive/januari-2026"):
        await save_as(consented, "personal", path, "Bo delivered on 10 January 2026.")

    class Inspect(StructuredFake):
        async def rewrite(self, request):
            """Check the request's evidence before answering."""
            assert not request["evidence"]
            return await super().rewrite(request)

    assert (await run_space(consented.principal, "personal", model_factory=Inspect))[
        "status"
    ] == "applied"


async def test_daily_budget_is_shared_by_spaces_not_people(consented, world):
    """Two spaces share an owner's cap, while another owner has their own cap."""

    class Charged(StructuredFake):
        sent = 0

        def __init__(self, settings, *, persist):
            """Start cumulative usage for this dream."""
            super().__init__(settings, persist=persist)
            self.cost = 0

        async def rewrite(self, request):
            """Reserve half the daily allowance per request."""
            self.cost += 500_000
            await self.persist(Usage(10, 10, self.cost))
            type(self).sent += 1
            return await super().rewrite(request)

    assert (await run_space(consented.principal, "personal", model_factory=Charged))[
        "status"
    ] == "applied"
    await save_as(consented, "team", "a", "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(consented.principal, "team", True)
    result = await run_space(consented.principal, "team", model_factory=Charged)
    assert result["reason_code"] == "daily_cost_cap"
    assert Charged.sent == 2
    member = caller_for(world[1])
    await save_as(member, "personal", "a", "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(member.principal, "personal", True)
    assert (await run_space(member.principal, "personal", model_factory=Charged))[
        "status"
    ] == "applied"
    assert Charged.sent == 3


async def test_concurrent_jobs_claim_each_version_once(consented):
    """Concurrent planners cannot both send the same note version."""

    class Concurrent(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Yield while another planner has the same source snapshot."""
            await asyncio.sleep(0)
            return await super().rewrite(request)

    await asyncio.gather(
        *(
            run_space(consented.principal, "personal", model_factory=Concurrent)
            for _ in range(2)
        )
    )
    assert Concurrent.calls == 2


def test_prices_cover_every_prompt_size():
    """The regular Gemini rate applies to every prompt size, even during discounts."""
    model = GeminiDreamModel(DreamSettings(), persist=None)
    assert model.prices(100_000) == (1.50, 7.50)
    assert model.prices(100_001) == (1.50, 7.50)


async def test_per_dream_cap_keeps_prepared_rewrite(consented):
    """The per-dream cap stops sending without losing completed work."""

    class Capped(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Let one note finish, then refuse the next reservation."""
            if self.calls:
                raise DreamRefused("cost_cap")
            return await super().rewrite(request)

    result = await run_space(consented.principal, "personal", model_factory=Capped)
    assert result["status"] == "applied"
    assert result["note_refusals"] == ["cost_cap"]


async def test_cancelled_request_closes_planning_row(consented):
    """An interrupted provider call leaves a terminal row and a durable attempt."""

    class Cancelled(StructuredFake):
        async def rewrite(self, request):
            """Simulate cancellation while a request is in flight."""
            raise asyncio.CancelledError

    result = await run_space(consented.principal, "personal", model_factory=Cancelled)
    assert result["reason_code"] == "planner_cancelled"
    async with transaction_scope():
        await arm(consented.principal)
        assert not await Dream.exists().where(Dream.status == "planning")


async def test_unissued_cap_refusal_does_not_consume_note_version(consented):
    """A budget refusal before any request leaves the note eligible later."""

    class NoBudget(StructuredFake):
        async def rewrite(self, request):
            """Stop before reserving or sending anything."""
            raise DreamRefused("daily_cost_cap")

    await run_space(consented.principal, "personal", model_factory=NoBudget)

    class Later(StructuredFake):
        calls = 0

    await run_space(consented.principal, "personal", model_factory=Later)
    assert Later.calls == 2


@pytest.mark.parametrize(
    "code", ["model_config", "model_free_tier", "model_quota", "model_unreachable"]
)
async def test_config_error_stops_run_and_keeps_versions_eligible(consented, code):
    """A bad model id, revoked or free-tier key, or spent quota consumes no notes."""

    class Misconfigured(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Reserve, release on the error status, then refuse."""
            type(self).calls += 1
            await self.persist(Usage(0, 0, 1000))
            await self.persist(Usage(0, 0, 0), settle=True)
            raise DreamRefused(code)

    result = await run_space(
        consented.principal, "personal", model_factory=Misconfigured
    )
    assert result["note_refusals"] == [code]
    assert result["reason_code"] == code
    assert Misconfigured.calls == 1

    class Later(StructuredFake):
        calls = 0

    # A quota or reachability stop pauses dreaming first; end the pause.
    await _end_pause(consented.principal)
    await run_space(consented.principal, "personal", model_factory=Later)
    assert Later.calls == 2


async def test_missing_key_stops_run_and_keeps_versions_eligible(
    consented, monkeypatch
):
    """A missing API key stops the run at the first note and consumes none."""
    monkeypatch.delenv("REEF_DREAM_GEMINI_API_KEY", raising=False)
    result = await run_space(consented.principal, "personal")
    assert result["note_refusals"] == ["model_key_missing"]

    class Later(StructuredFake):
        calls = 0

    await run_space(consented.principal, "personal", model_factory=Later)
    assert Later.calls == 2


async def test_note_specific_bad_request_marks_note_and_continues(consented):
    """A 400 caused by one note refuses that note only; the run goes on."""

    class TooLong(StructuredFake):
        sent = 0

        async def rewrite(self, request):
            """Refuse the first note, answer the second."""
            type(self).sent += 1
            if type(self).sent == 1:
                raise DreamRefused("model_failed")
            return await super().rewrite(request)

    result = await run_space(consented.principal, "personal", model_factory=TooLong)
    assert result["status"] == "applied"
    assert result["note_refusals"] == ["model_failed"]
    assert TooLong.sent == 2

    class Later(StructuredFake):
        calls = 0

    await run_space(consented.principal, "personal", model_factory=Later)
    assert Later.calls == 0


async def test_settled_cost_is_recorded_above_daily_cap(consented):
    """Recording a finished request never fails on the cap; the next one stops."""

    class Overrun(StructuredFake):
        sent = 0

        async def rewrite(self, request):
            """Reserve a small amount, then settle above the daily cap."""
            await self.persist(Usage(0, 0, 1_300_000 * self.sent + 1000))
            type(self).sent += 1
            await self.persist(Usage(10, 10, 1_300_000 * self.sent), settle=True)
            return await super().rewrite(request)

    result = await run_space(consented.principal, "personal", model_factory=Overrun)
    assert result["note_refusals"] == ["daily_cost_cap"]
    assert Overrun.sent == 1
    async with transaction_scope():
        await arm(consented.principal)
        row = await Dream.objects().get(Dream.id == result["dream"])
    assert row.cost_microusd == 1_300_000


async def test_mixed_clause_decisions_are_applied_and_remembered(world, monkeypatch):
    """A fine clause stays exact beside a repair, with no second paid pass."""
    from reef.engrams import get_engram

    for key in ("enabled", "time", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    caller = caller_for(world[0])
    body = "Bo comes on 10 January 2026.\n\nPassport valid until 4 March 2027.\n"
    original = await save_as(caller, "personal", "current", body)
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)

    class Mixed(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Change the stale plan and explicitly preserve the validity fact."""
            answer = await super().rewrite(request)
            del answer["changes"][1]
            return answer

    result = await run_space(
        caller.principal, "personal", today=TODAY, model_factory=Mixed
    )
    assert result["status"] == "applied"
    async with transaction_scope():
        note = await get_engram(caller.principal, "personal", original.path)
        assert note.body == body.replace(
            "2026.", "2026 (planned; outcome not recorded here)."
        )
    await run_space(caller.principal, "personal", today=TODAY, model_factory=Mixed)
    assert Mixed.calls == 1


async def test_all_clauses_unchanged_are_remembered(consented):
    """Current notes whose individual clauses are fine are assessed only once."""

    class Fine(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Return an explicit unchanged decision for every candidate."""
            type(self).calls += 1
            return {"describes_present": True, "changes": []}

    for _ in range(2):
        await run_space(consented.principal, "personal", model_factory=Fine)
    assert Fine.calls == 2


async def _end_pause(principal):
    """Move every pause of this person into the past.

    :param principal: the person whose dreams are paused
    """
    async with transaction_scope():
        await arm(principal)
        await Dream.update(
            {Dream.paused_until: datetime.now(UTC).replace(tzinfo=None)}
        ).where(Dream.paused_until.is_not_null())


@pytest.mark.parametrize(
    ("body", "code", "sent", "pause"),
    [
        (
            quota_body("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "20s"),
            "model_free_tier",
            1,
            timedelta(hours=24),
        ),
        (
            quota_body("GenerateRequestsPerMinutePerProjectPerModel", "20s"),
            "model_quota",
            3,
            timedelta(hours=1),
        ),
        (
            quota_body("GenerateRequestsPerDayPerProjectPerModel", "7200s"),
            "model_quota",
            1,
            timedelta(hours=2),
        ),
    ],
)
async def test_quota_stops_every_space_pauses_and_keeps_notes(
    consented, body, code, sent, pause, monkeypatch
):
    """A real 429 body stops all spaces, pauses the person and consumes no note."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")

    async def no_sleep(seconds):
        """Skip retry back-off."""

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    await save_as(consented, "team", "a", "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(consented.principal, "team", True)
    calls = []
    transport = httpx.MockTransport(
        lambda r: calls.append(r) or httpx.Response(429, json=body)
    )
    before = datetime.now(UTC).replace(tzinfo=None)
    results = await run_person(
        consented.principal,
        model_factory=partial(GeminiDreamModel, transport=transport),
    )
    assert len(results) == 1  # The second space never ran.
    assert results[0]["note_refusals"] == [code]
    assert results[0]["reason_code"] == code
    assert len(calls) == sent
    async with transaction_scope():
        await arm(consented.principal)
        (dream,) = await Dream.objects()
        assert dream.cost_microusd == 0
        assert before + pause <= dream.paused_until
        assert dream.paused_until <= before + pause + timedelta(minutes=1)

    # Activity during the pause does not reach the model again.
    StructuredFake.calls = 0
    assert await run_person(consented.principal, model_factory=StructuredFake) == [
        {"status": "skipped", "reason_code": "model_paused"}
    ]
    assert StructuredFake.calls == 0

    # After the pause every note is still eligible, in both spaces.
    await _end_pause(consented.principal)
    results = await run_person(consented.principal, model_factory=StructuredFake)
    assert [r["status"] for r in results] == ["applied", "applied"]
    assert StructuredFake.calls == 3


async def test_note_level_refusal_does_not_stop_other_spaces(consented):
    """Only refusals about the model account stop the remaining spaces."""
    await save_as(consented, "team", "a", "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(consented.principal, "team", True)

    class Invalid(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Refuse every note for a note-specific reason."""
            type(self).calls += 1
            raise DreamRefused("model_invalid")

    results = await run_person(consented.principal, model_factory=Invalid)
    assert len(results) == 2
    assert Invalid.calls == 3


@pytest.mark.parametrize(
    ("code", "wait", "pause"),
    [
        ("model_quota", 1e9, timedelta(hours=24)),
        ("model_quota", float("inf"), timedelta(hours=1)),
        ("model_quota", float("nan"), timedelta(hours=1)),
        ("model_quota", -5, timedelta(hours=1)),
        ("model_quota", 7200, timedelta(hours=2)),
        ("model_free_tier", 1e9, timedelta(hours=24)),
        ("model_config", None, timedelta(minutes=15)),
        ("model_unreachable", None, timedelta(minutes=15)),
    ],
)
def test_pause_is_bounded(code, wait, pause):
    """A requested wait never pauses dreaming past a day, and bad waits never raise."""
    assert _pause(DreamRefused(code, retry_after=wait)) == pause


async def test_wrong_model_pauses_dreaming(consented):
    """A wrong model id or revoked key does not send a request on every burst."""

    class Misconfigured(StructuredFake):
        calls = 0

        async def rewrite(self, request):
            """Refuse like a 404 for an unknown model."""
            type(self).calls += 1
            raise DreamRefused("model_config")

    await run_person(consented.principal, model_factory=Misconfigured)
    assert await run_person(consented.principal, model_factory=Misconfigured) == [
        {"status": "skipped", "reason_code": "model_paused"}
    ]
    assert Misconfigured.calls == 1


async def test_each_space_gets_an_equal_share_of_the_daily_cap(consented):
    """One space cannot use the whole day: the other still has its share."""
    await save_as(consented, "team", "a", "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(consented.principal, "team", True)

    class Charged(StructuredFake):
        sent = 0

        def __init__(self, settings, *, persist):
            """Start cumulative usage for this dream."""
            super().__init__(settings, persist=persist)
            self.cost = 0

        async def rewrite(self, request):
            """Reserve 0.3 of the daily allowance per request."""
            self.cost += 300_000
            await self.persist(Usage(10, 10, self.cost))
            type(self).sent += 1
            return await super().rewrite(request)

    personal = await run_space(consented.principal, "personal", model_factory=Charged)
    # The second note would take personal to 0.6, over its half.
    assert personal["note_refusals"] == ["daily_cost_cap"]
    assert Charged.sent == 1
    team = await run_space(consented.principal, "team", model_factory=Charged)
    assert team["status"] == "applied"
    assert Charged.sent == 2


async def test_refusals_name_the_note_and_check_without_text(consented):
    """A refused note is recorded by id, version, clause and check, never text."""

    class Inventing(StructuredFake):
        async def rewrite(self, request):
            """Claim an outcome with no evidence for it."""
            answer = await super().rewrite(request)
            answer["changes"][0].update(status="happened", outcome="Bo came")
            return answer

    result = await run_space(consented.principal, "personal", model_factory=Inventing)
    assert len(result["refusals"]) == 2
    first = result["refusals"][0]
    assert set(first) == {"engram", "version", "code", "clause", "check"}
    assert (first["version"], first["code"], first["clause"], first["check"]) == (
        1,
        "unsupported_outcome",
        0,
        "evidence_unknown",
    )
    async with transaction_scope():
        await arm(consented.principal)
        row = await Dream.objects().get(Dream.id == result["dream"])
    assert row.refusals == [
        f"{r['engram']}:1:0:unsupported_outcome:evidence_unknown"
        for r in result["refusals"]
    ]
    assert not any("Bo" in r for r in row.refusals)


async def test_request_cap_leaves_the_rest_for_the_next_dream(consented, monkeypatch):
    """At most max_requests notes go out per dream; the others stay eligible."""
    monkeypatch.setattr(get_settings().dream, "max_requests", 1)

    class Counted(StructuredFake):
        calls = 0

    await run_space(consented.principal, "personal", model_factory=Counted)
    assert Counted.calls == 1
    await run_space(consented.principal, "personal", model_factory=Counted)
    assert Counted.calls == 2
    await run_space(consented.principal, "personal", model_factory=Counted)
    assert Counted.calls == 2


async def test_dream_records_its_space_thinking_and_requests(consented):
    """The journal row holds the space id and numeric usage, including thinking."""

    class Thinking(StructuredFake):
        async def rewrite(self, request):
            """Report usage with thinking tokens."""
            await self.persist(Usage(10, 40, 100, thought_tokens=30, requests=1))
            return await super().rewrite(request)

    result = await run_space(consented.principal, "personal", model_factory=Thinking)
    async with transaction_scope():
        await arm(consented.principal)
        row = await Dream.objects().get(Dream.id == result["dream"])
        space = await Space.objects().get(Space.id == row.space_id)
    assert (row.thought_tokens, row.requests) == (30, 1)
    assert space.owner_person_id == consented.principal.person_id


async def test_share_counts_only_spaces_that_will_dream(consented, monkeypatch):
    """A consenting space without an alias does not shrink the others' share."""
    from reef import dream_time_job

    await save_as(consented, "team", "a", "Bo comes on 10 January 2026.")
    async with transaction_scope():
        await outside_model_settings(consented.principal, "team", True)
        await arm(consented.principal)
        team = (await dream_time_job.alias_map(consented.principal)).copy()
    original = dream_time_job.alias_map

    async def without_team(principal):
        """Hide the team space, as if it could not be reached."""
        aliases = await original(principal)
        return {k: v for k, v in aliases.items() if v != "team"}

    monkeypatch.setattr(dream_time_job, "alias_map", without_team)
    assert "team" in team.values()

    class Charged(StructuredFake):
        def __init__(self, settings, *, persist):
            """Start cumulative usage for this dream."""
            super().__init__(settings, persist=persist)
            self.cost = 0

        async def rewrite(self, request):
            """Reserve 0.4 of the daily allowance per request."""
            self.cost += 400_000
            await self.persist(Usage(10, 10, self.cost))
            return await super().rewrite(request)

    result = await run_space(consented.principal, "personal", model_factory=Charged)
    # 0.8 fits: personal is the only space that will dream.
    assert result["status"] == "applied"
    assert "daily_cost_cap" not in result["note_refusals"]
