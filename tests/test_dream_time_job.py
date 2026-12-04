"""Local fake-model tests for consent, journal checks and numeric cost limits."""

import json
from datetime import date
from uuid import UUID

import httpx
import pytest
from asyncpg import InsufficientPrivilegeError
from conftest import _login, caller_for, save_as

from reef.access import arm
from reef.config import DreamSettings, get_settings
from reef.db import DB, transaction_scope
from reef.dream_model import AnthropicDreamModel, Usage
from reef.dream_time import only_selected_changed, select_clauses
from reef.dream_time_job import run_space
from reef.dreams import DreamRefused, undo_actions
from reef.engrams import get_engram
from reef.models import Attachment, Dream, DreamAction, FilePage, Revision
from reef.spaces import SpaceError, outside_model_settings


class FakeModel:
    """Change only the stale tense; no outside calls."""

    provider = "fake"
    calls = 0

    def __init__(self, settings, *, persist):
        """Keep the usage callback.

        :param settings: unused real limits
        :param persist: journal usage callback
        """
        self.persist = persist

    async def rewrite(self, request):
        """Return the narrowly changed note and numeric fake usage.

        :param request: one note and its candidate spans
        :returns: past plan wording
        """
        FakeModel.calls += 1
        await self.persist(Usage(100, 30, 250))
        return {
            "describes_present": True,
            "clauses": [
                {
                    "index": i,
                    "status": "planned",
                    "evidence_id": None,
                    "text": c["text"].replace("komt", "was gepland"),
                }
                for i, c in enumerate(request["clauses"])
            ],
        }


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    """Enable the time job without contacting any provider."""
    for key in ("enabled", "time", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    FakeModel.calls = 0


async def setup(world):
    """Prepare a consented, owned note with a known expired event.

    :param world: RLS test topology
    :returns: caller and ordinary saved note
    """
    caller = caller_for(world[0])
    note = await save_as(
        caller,
        "personal",
        "appointment",
        "Jan komt op 12 januari 2026 met code AB-42.\n",
    )
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)
    return caller, note


async def test_fake_rewrite_journal_stable_undo(world):
    """Apply through real guards, leave a record alone, repeat stably, then undo."""
    caller, note = await setup(world)
    record = await save_as(caller, "personal", "meeting-2026-01-01", note.body)
    async with transaction_scope():
        await arm(caller.principal)
        file = Attachment(
            space_id=note.space_id,
            engram_id=note.id,
            object_key="dream-test-file",
            filename="plan.txt",
            mime="text/plain",
            byte_size=10,
            description="A stored plan",
            status="ready",
        )
        await file.save()
        await FilePage(
            attachment_id=file.id, number=1, text=note.body, reader="plain"
        ).save()
        file_before = await Attachment.select().where(Attachment.id == file.id)
        pages_before = await FilePage.select().where(FilePage.attachment_id == file.id)
    first = await run_space(
        caller.principal, "personal", today=date(2027, 3, 15), model_factory=FakeModel
    )
    assert first["status"] == "applied"
    async with transaction_scope():
        await arm(caller.principal)
        assert (
            await get_engram(caller.principal, "personal", record.path)
        ).body == record.body
        actions = await DreamAction.objects().where(
            DreamAction.dream_id == UUID(first["dream"])
        )
        assert len(actions) == 1
        revision = await Revision.objects().get(
            Revision.id == actions[0].revision_after
        )
        assert revision.channel == "dream"
        assert await Attachment.select().where(Attachment.id == file.id) == file_before
        assert (
            await FilePage.select().where(FilePage.attachment_id == file.id)
            == pages_before
        )
        dream = await Dream.objects().get(Dream.id == UUID(first["dream"]))
        assert (dream.input_tokens, dream.output_tokens, dream.cost_microusd) == (
            100,
            30,
            250,
        )
    await run_space(
        caller.principal, "personal", today=date(2027, 3, 15), model_factory=FakeModel
    )
    assert FakeModel.calls == 1
    await undo_actions(caller.principal, UUID(first["dream"]))
    async with transaction_scope():
        assert (
            await get_engram(caller.principal, "personal", note.path)
        ).body == note.body


@pytest.mark.parametrize("switch", ["enabled", "time", "outside_model", "space"])
async def test_all_switches(world, monkeypatch, switch):
    """Every switch prevents the first model call."""
    caller, note = await setup(world)
    if switch == "space":
        async with transaction_scope():
            await outside_model_settings(caller.principal, "personal", False)
    else:
        monkeypatch.setattr(get_settings().dream, switch, False)
    await run_space(caller.principal, "personal", model_factory=FakeModel)
    assert FakeModel.calls == 0
    async with transaction_scope():
        assert (
            await get_engram(caller.principal, "personal", note.path)
        ).body == note.body


async def test_fact_drop_refused(world):
    """A model dropping a code never reaches memory, despite changing a valid span."""
    caller, note = await setup(world)

    class DroppingModel(FakeModel):
        async def rewrite(self, request):
            """Return a deliberately unsafe rewrite.

            :param request: test note
            :returns: text missing the code
            """
            output = await super().rewrite(request)
            output["clauses"][0]["text"] = output["clauses"][0]["text"].replace(
                "AB-42", ""
            )
            return output

    result = await run_space(caller.principal, "personal", model_factory=DroppingModel)
    assert result["reason_code"] == "facts_lost"
    async with transaction_scope():
        assert (await get_engram(caller.principal, "personal", note.path)).version == 1


async def test_only_owner_can_consent(world):
    """A shared-space member can read the switch but cannot set it."""
    caller = caller_for(world[1])
    async with transaction_scope():
        settings = await outside_model_settings(caller.principal, "team")
        assert settings == {"allow_outside_model": False, "is_owner": False}
        with pytest.raises(SpaceError):
            await outside_model_settings(caller.principal, "team", True)


async def test_client_cap_retry_usage_and_no_text(monkeypatch, caplog):
    """Unknown requests retain a reservation, and logs never include inputs or errors."""
    monkeypatch.setenv("REEF_DREAM_ANTHROPIC_API_KEY", "fake-test-key")
    stored = []

    async def persist(usage):
        """Record independent numeric budget snapshots."""
        stored.append((usage.input_tokens, usage.output_tokens, usage.cost_microusd))

    calls = []

    async def failing(request):
        """Simulate a provider returning private text in its error."""
        calls.append(1)
        return httpx.Response(503, text="PRIVATE NOTE ERROR")

    client = AnthropicDreamModel(
        DreamSettings(
            cost_cap_usd=0.000001, input_usd_per_million=5, output_usd_per_million=25
        ),
        persist=persist,
        transport=httpx.MockTransport(failing),
    )
    with pytest.raises(DreamRefused, match="cost_cap"):
        await client.rewrite({"note": "PRIVATE NOTE"})
    assert calls == []
    client.settings.cost_cap_usd = 0.2
    with pytest.raises(DreamRefused, match="cost_cap"):
        await client.rewrite({"note": "PRIVATE NOTE"})
    assert len(calls) == 1
    assert stored[-1][2] > 0
    assert "PRIVATE NOTE" not in caplog.text
    assert "fake-test-key" not in caplog.text


async def test_client_records_tokens(monkeypatch):
    """Use Messages usage numbers without saving response text in the journal."""
    monkeypatch.setenv("REEF_DREAM_ANTHROPIC_API_KEY", "fake-test-key")
    stored = []

    async def persist(usage):
        """Store numeric state for inspection."""
        stored.append((usage.input_tokens, usage.output_tokens, usage.cost_microusd))

    async def answer(request):
        """Return a valid Messages envelope."""
        return httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 100, "output_tokens": 20},
                "stop_reason": "end_turn",
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps({"describes_present": False, "clauses": []}),
                    }
                ],
            },
        )

    client = AnthropicDreamModel(
        DreamSettings(), persist=persist, transport=httpx.MockTransport(answer)
    )
    assert await client.rewrite({"note": "Before"}) == {
        "describes_present": False,
        "clauses": [],
    }
    assert stored[-1] == (100, 20, 20)


def test_unchosen_text_cannot_change():
    """An otherwise good rewrite cannot alter a historical paragraph."""
    before = "Jan komt op 12 januari 2026.\n\nCode XY-98 blijft.\n"
    clauses = select_clauses("plan", "Plan", before, date(2027, 3, 15))
    assert only_selected_changed(before, before.replace("komt", "was gepland"), clauses)
    assert not only_selected_changed(before, before.replace("XY-98", "XY-99"), clauses)


async def test_consent_database_boundary(world, probe):
    """The ordinary SQL role cannot bypass the owner's permission helper."""
    owner, member, space = world
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(member.id)
        )
        assert (
            await probe.fetchval("SELECT reef_allow_outside_model($1, true)", space.id)
            is None
        )
        with pytest.raises(InsufficientPrivilegeError):
            async with probe.transaction():
                await probe.execute(
                    "UPDATE spaces SET allow_outside_model = true WHERE id = $1",
                    space.id,
                )
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(owner.id)
        )
        assert (
            await probe.fetchval("SELECT reef_allow_outside_model($1, true)", space.id)
            is True
        )


async def test_concurrent_person_change_wins(world):
    """The model cannot overwrite a note changed while its request was pending."""
    caller, note = await setup(world)

    class RacingModel(FakeModel):
        async def rewrite(self, request):
            """Save a person's update before returning an obsolete model answer.

            :param request: stale model input
            :returns: the proposed obsolete rewrite
            """
            await save_as(
                caller, "personal", note.path, "Jan cancelled; code AB-42 remains."
            )
            return await super().rewrite(request)

    result = await run_space(caller.principal, "personal", model_factory=RacingModel)
    assert result["skipped"] == 1
    async with transaction_scope():
        assert (
            await get_engram(caller.principal, "personal", note.path)
        ).body.startswith("Jan cancelled")


async def test_outcome_input_stays_in_space(world):
    """A shared note never sends matching evidence from the owner's private space."""
    caller, _ = await setup(world)
    await save_as(
        caller,
        "personal",
        "private",
        "Private secret: Jan delivered project ZX-42 on 14 January 2026.",
    )
    await save_as(
        caller, "team", "plan", "Jan comes on 12 January 2026 with project ZX-42.\n"
    )
    async with transaction_scope():
        await outside_model_settings(caller.principal, "team", True)

    class InspectModel(FakeModel):
        async def rewrite(self, request):
            """Inspect exactly what the shared rewrite sends.

            :param request: shared note and same-space evidence
            :returns: a valid planned wording
            """
            assert "Private secret" not in str(request)
            return {
                "describes_present": True,
                "clauses": [
                    {
                        "index": i,
                        "status": "planned",
                        "evidence_id": None,
                        "text": c["text"].replace("comes", "was planned"),
                    }
                    for i, c in enumerate(request["clauses"])
                ],
            }

    assert (await run_space(caller.principal, "team", model_factory=InspectModel))[
        "status"
    ] == "applied"


async def test_space_consent_api(api, world):
    """The web route requires boolean consent, CSRF and the current owner."""
    _login(api, world[0])
    path = "/api/spaces/team/settings"
    assert (await api.get(path)).json() == {
        "allow_outside_model": False,
        "is_owner": True,
    }
    assert (await api.put(path, json={"allow_outside_model": True})).status_code == 403
    headers = {"X-Reef-Csrf": "1"}
    assert (
        await api.put(path, json={"allow_outside_model": "yes"}, headers=headers)
    ).status_code == 400
    assert (
        await api.put(path, json={"allow_outside_model": True}, headers=headers)
    ).json()["allow_outside_model"] is True
    _login(api, world[1])
    assert (await api.get(path)).json() == {
        "allow_outside_model": True,
        "is_owner": False,
    }
    assert (
        await api.put(path, json={"allow_outside_model": False}, headers=headers)
    ).status_code == 400


async def test_worker_keeps_job_lease_but_not_apply_transaction(world, monkeypatch):
    """Model work has an independent transaction while the worker keeps its lease."""
    from reef import dream_time_job
    from reef.jobs import DREAM_TIME, claim, enqueue
    from reef.worker import run_job

    caller = caller_for(world[0])
    async with transaction_scope():
        await enqueue(caller.principal, DREAM_TIME)
    job = await claim("dream-test-worker")

    async def run(principal):
        """Assert the planner runs independently of the queue lock transaction."""
        assert principal.person_id == caller.principal.person_id
        assert DB.current_transaction.get() is None
        assert await claim("other-worker") is None
        return []

    monkeypatch.setattr(dream_time_job, "run_person", run)
    assert await run_job(job, "dream-test-worker") == "done"


async def test_unsupported_outcome_refused(world):
    """A completion claim without any record is not a valid past-plan rewrite."""
    caller, note = await setup(world)

    class InventingModel(FakeModel):
        async def rewrite(self, request):
            """Invent an outcome to exercise the conservative outcome check."""
            output = await super().rewrite(request)
            output["clauses"][0]["text"] = output["clauses"][0]["text"].replace(
                "AB-42.", "AB-42. Delivered."
            )
            return output

    result = await run_space(caller.principal, "personal", model_factory=InventingModel)
    assert result["reason_code"] == "unsupported_outcome"
    async with transaction_scope():
        assert (await get_engram(caller.principal, "personal", note.path)).version == 1
