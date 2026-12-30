"""First-use measurement counts people, never the contents of calls."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from conftest import _login, caller_for, save_as

from reef import onboarding
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.export import build_full_dump
from reef.methods import find
from reef.models import Onboarding

CSRF = {"X-Reef-Csrf": "1"}
URL = "/api/connect/feedback"


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    """Exercise the opt-in path."""
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)


async def signup(person, *, entry=None):
    """Link a web signup to the first verification."""
    caller = caller_for(person)
    attempt = await onboarding.start(None, entry=entry)
    await onboarding.identify(caller.principal, str(attempt), new=True)
    return caller


async def report():
    """Index the report for a single cohort."""
    return {
        r["stage"]: r
        for r in await Onboarding.raw("SELECT * FROM reef_onboarding_weeks()")
    }


async def test_confirmed(api, world, monkeypatch, seed):
    """A search hit alone never confirms a useful answer."""
    alice, bob, _ = world
    _login(api, alice)
    caller = await signup(alice)
    monkeypatch.setattr(onboarding, "client_family", lambda: "claude")
    await find.load_index(caller, "private reason")
    assert (await api.get("/api/connect")).json()["feedback"] == "waiting"
    assert not (await api.post(URL, json={"useful": True}, headers=CSRF)).json()[
        "recorded"
    ]
    await save_as(caller, "personal", "drinks", "peppermint tea")
    assert (await find.load_index(caller, "private reason", question="peppermint"))[
        "recall"
    ]
    assert (await api.get("/api/connect")).json()["feedback"] == "ask"
    before = await report()
    assert before["recall_hit"]["reached"] == 1
    assert before["confirmed"]["reached"] == before["second_client"]["reached"] == 0
    assert (await api.post(URL, json={"useful": True})).status_code == 403
    assert (
        await api.post(URL, json={"useful": "yes"}, headers=CSRF)
    ).status_code == 400
    _login(api, bob)
    assert not (await api.post(URL, json={"useful": True}, headers=CSRF)).json()[
        "recorded"
    ]
    _login(api, alice)
    assert (await api.post(URL, json={"useful": True}, headers=CSRF)).json()["recorded"]
    assert not (await api.post(URL, json={"useful": False}, headers=CSRF)).json()[
        "recorded"
    ]
    monkeypatch.setattr(onboarding, "client_family", lambda: "codex")
    await find.load_index(caller, "again")
    assert (await api.get("/api/connect")).json()["confirmed"] is True
    after = await report()
    for stage in (
        "verified",
        "connected",
        "saved",
        "confirmed",
        "within_5m",
        "second_client",
    ):
        assert after[stage]["reached"] == 1
        assert 0 <= after[stage]["median_seconds"] < 300
    row = str(await seed.fetchrow("SELECT * FROM onboarding"))
    assert all(value not in row for value in ("private reason", "peppermint", "drinks"))


async def test_abandoned_and_staff(world, seed):
    """Count one anonymous start across retries and omit test accounts."""
    alice, bob, _ = world
    await signup(alice)
    await signup(bob)
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES ($1)", bob.id)
    key = await onboarding.start(None)
    assert await onboarding.start(str(key)) == key
    rows = await report()
    assert rows["verified"]["starts"] == 2
    assert rows["verified"]["pct"] == 50
    await seed.execute("UPDATE onboarding SET started = started - interval '91 days'")
    await onboarding.purge()
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 0


async def test_return(world, seed):
    """Repeated use in week two counts once, with a negative answer separate."""
    alice, _, _ = world
    caller = await signup(alice)
    await seed.execute("UPDATE onboarding SET started = started - interval '8 days'")
    for _ in range(2):
        await onboarding.successful_call(caller.principal, True)

    async with transaction_scope():
        await arm(caller.principal)
        assert await onboarding.respond(caller.principal, False)
    rows = await report()
    assert rows["week_two"]["reached"] == rows["not_helpful"]["reached"] == 1
    assert rows["confirmed"]["reached"] == 0


async def test_later_recall_export(world, seed):
    """The five-minute metric excludes later confirmations and exports omit IDs."""
    alice, bob, _ = world
    caller = await signup(alice, entry="guide-pdf")
    await seed.execute("UPDATE onboarding SET started = started - interval '6 minutes'")
    await save_as(caller, "personal", "drinks", "peppermint tea")
    assert await find.recall(caller, "private reason", question="peppermint")
    async with transaction_scope():
        await arm(caller.principal)
        assert await onboarding.respond(caller.principal, True)
        with ZipFile(BytesIO(await build_full_dump(caller.principal))) as archive:
            milestones = json.loads(archive.read("data/onboarding.json"))
            assert milestones["confirmed"]
            assert milestones["entry"] == "guide-pdf"
            assert milestones["returned_recall"] is None
            assert "id" not in milestones and "person_id" not in milestones
        await arm(caller_for(bob).principal)
        assert not await Onboarding.select()
    await seed.execute("UPDATE onboarding SET started = started - interval '8 days'")
    assert await find.recall(caller, "later retrieval", question="peppermint")
    async with transaction_scope():
        await arm(caller.principal)
        with ZipFile(BytesIO(await build_full_dump(caller.principal))) as archive:
            milestones = json.loads(archive.read("data/onboarding.json"))
            assert milestones["entry"] == "guide-pdf"
            assert milestones["returned_recall"]
            assert "id" not in milestones and "person_id" not in milestones
    rows = await report()
    assert rows["confirmed"]["reached"] == 1
    assert rows["within_5m"]["reached"] == 0
