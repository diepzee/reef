"""Synthetic acquisition cohorts, boundaries, privacy and optional-write isolation."""

from datetime import timedelta
from io import StringIO
from pathlib import Path
from runpy import run_path
from uuid import uuid4

import asyncpg
import pytest
from conftest import caller_for

from reef import onboarding
from reef.access import arm
from reef.account import delete_account_rows
from reef.acquisition import ENTRIES, entry_from_return_path
from reef.config import get_settings
from reef.db import transaction_scope
from reef.models import Onboarding
from reef.piccolo_migrations.reef_2026_12_30t16_00_00_000000 import (
    BACKWARDS,
    STATEMENTS,
)


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (None, "direct"),
        ("", "direct"),
        ("/app", "direct"),
        ("/app/connect?other=private", "direct"),
        ("/app/connect?entry=home", "home"),
        ("/app/connect?entry=invitation&token=private", "invitation"),
        ("/app?%65ntry=guide-pdf", "guide-pdf"),
        ("/app?entry=directory-claude", "directory-claude"),
        ("/app?entry=home&entry=home", "unknown"),
        ("/app?entry=home&%65ntry=guide-pdf", "unknown"),
        ("/app?entry=private-email", "unknown"),
        ("/app?entry=", "unknown"),
        ("/app?entry=HOME", "unknown"),
        ("/app?entry=direct", "unknown"),
        ("/app?entry=unknown", "unknown"),
        ("/app?entry=%2568ome", "unknown"),
        ("https://example.test/app?entry=home", "unknown"),
        ("//example.test/app?entry=home", "unknown"),
        ("/app/../private?entry=home", "unknown"),
        ("/app/%252e%252e?entry=home", "unknown"),
        ("/app?entry=home#private", "unknown"),
        ("/app?entry=home\n", "unknown"),
        ("/app?entry=home%", "unknown"),
        ("/app?" + "x=y&" * 65, "unknown"),
    ],
)
def test_entry_parser(path, expected):
    assert entry_from_return_path(path) == expected


@pytest.mark.parametrize("entry", ENTRIES)
def test_all_fixed_entries(entry):
    assert entry_from_return_path(f"/app/connect?entry={entry}") == entry


async def test_first_touch_and_bounded_retry(seed):
    attempt = await onboarding.start(None, entry="guide-pdf")
    before = dict(await seed.fetchrow("SELECT * FROM onboarding WHERE id=$1", attempt))
    for entry in ("home", "unknown", None, "invitation"):
        assert await onboarding.start(str(attempt), entry=entry) == attempt
    assert (
        dict(await seed.fetchrow("SELECT * FROM onboarding WHERE id=$1", attempt))
        == before
    )
    await seed.execute("UPDATE onboarding SET started=started-interval '31 minutes'")
    fresh = await onboarding.start(str(attempt), entry="home")
    assert fresh != attempt
    assert (
        await seed.fetchval("SELECT entry FROM onboarding WHERE id=$1", fresh) == "home"
    )
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 2


async def test_unknown_direct_legacy_and_constraints(seed):
    for entry in ("private@example.test", ["home", "home"], ""):
        await onboarding.start(None, entry=entry)
    direct = await onboarding.start("invalid cookie")
    legacy = uuid4()
    await seed.execute("INSERT INTO onboarding(id) VALUES($1)", legacy)
    assert (
        await seed.fetchval("SELECT entry FROM onboarding WHERE id=$1", direct)
        == "direct"
    )
    assert (
        await seed.fetchval("SELECT entry FROM onboarding WHERE id=$1", legacy)
        == "unknown"
    )
    assert set(await seed.fetch("SELECT DISTINCT entry FROM onboarding")) == {
        ("unknown",),
        ("direct",),
    }
    with pytest.raises(asyncpg.CheckViolationError):
        await seed.execute("UPDATE onboarding SET entry='private-url'")


async def test_link_returning_account_and_isolation(world, seed):
    alice, bob, _ = world
    first = await onboarding.start(None, entry="invitation")
    await onboarding.identify(caller_for(alice).principal, str(first), new=True)
    later = await onboarding.start(str(first), entry="home")
    assert later != first
    await onboarding.identify(caller_for(alice).principal, str(later), new=False)
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 1
    assert await seed.fetchval("SELECT entry FROM onboarding") == "invitation"
    # A second device finishing as returning must not relabel or duplicate Alice.
    other = await onboarding.start(None, entry="directory-mcp")
    await onboarding.identify(caller_for(alice).principal, str(other), new=False)
    async with transaction_scope():
        await arm(caller_for(bob).principal)
        assert await Onboarding.select() == []
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 1
    async with transaction_scope():
        await delete_account_rows(caller_for(alice).principal)
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 0


async def test_week_two_retrieval_is_only_a_proxy(world, seed):
    alice, _, _ = world
    principal = caller_for(alice).principal
    key = await onboarding.start(None)
    await onboarding.identify(principal, str(key), new=True)
    await onboarding.successful_call(principal, True)
    assert await onboarding.respond(principal, True)
    await seed.execute("UPDATE onboarding SET started=started-interval '8 days'")
    await onboarding.successful_call(principal, False)
    assert await seed.fetchval("SELECT returned FROM onboarding")
    assert await seed.fetchval("SELECT returned_recall FROM onboarding") is None
    await onboarding.successful_call(principal, True)
    stamp = await seed.fetchval("SELECT returned_recall FROM onboarding")
    assert stamp
    await onboarding.successful_call(principal, True)
    assert await seed.fetchval("SELECT returned_recall FROM onboarding") == stamp
    rows = {
        r["stage"]: r
        for r in await Onboarding.raw(
            "SELECT * FROM reef_onboarding_weeks(false) WHERE starts>0"
        )
    }
    assert rows["confirmed_and_returned"]["reached"] == 1
    assert rows["confirmed_then_week_two_recall"]["reached"] == 1
    assert rows["week_two_recall"]["evidence"] == "proxy"
    assert rows["subsequent_confirmed_useful"]["reached"] is None


async def test_first_ever_recall_in_week_two_is_not_subsequent(world, seed):
    alice, _, _ = world
    principal = caller_for(alice).principal
    key = await onboarding.start(None)
    await onboarding.identify(principal, str(key), new=True)
    await seed.execute("UPDATE onboarding SET started=started-interval '8 days'")
    await onboarding.successful_call(principal, True)
    assert await seed.fetchval("SELECT returned_recall FROM onboarding") is None


@pytest.mark.parametrize(
    ("age", "returned"),
    [
        ("6 days 23 hours", False),
        ("7 days", True),
        ("13 days 23 hours", True),
        ("14 days", False),
    ],
)
async def test_measurement_window(world, seed, age, returned):
    alice, _, _ = world
    principal = caller_for(alice).principal
    key = await onboarding.start(None)
    await onboarding.identify(principal, str(key), new=True)
    await onboarding.successful_call(principal, True)
    await seed.execute(
        "UPDATE onboarding SET started=(clock_timestamp() AT TIME ZONE 'UTC')-$1::interval",
        timedelta(days=7)
        if age == "7 days"
        else {
            "6 days 23 hours": timedelta(days=6, hours=23),
            "13 days 23 hours": timedelta(days=13, hours=23),
            "14 days": timedelta(days=14),
        }[age],
    )
    await onboarding.successful_call(principal, True)
    row = await seed.fetchrow("SELECT returned, returned_recall FROM onboarding")
    assert bool(row["returned"]) is returned
    assert bool(row["returned_recall"]) is returned


async def test_partial_cohorts_and_synthetic_baseline(world, seed):
    alice, bob, _ = world
    for person in (alice, bob):
        key = await onboarding.start(None, entry="guide-pdf")
        await onboarding.identify(caller_for(person).principal, str(key), new=True)
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES($1)", bob.id)
    await seed.execute("""UPDATE onboarding SET
      started=date_trunc('week', now() AT TIME ZONE 'UTC')-interval '21 days',
      verified=date_trunc('week', now() AT TIME ZONE 'UTC')-interval '21 days'+interval '1 minute',
      confirmed=date_trunc('week', now() AT TIME ZONE 'UTC')-interval '21 days'+interval '3 minutes',
      returned=date_trunc('week', now() AT TIME ZONE 'UTC')-interval '13 days'
    """)
    abandoned = await onboarding.start(None, entry="guide-pdf")
    await seed.execute(
        "UPDATE onboarding SET started=date_trunc('week', now() AT TIME ZONE 'UTC')-interval '21 days' WHERE id=$1",
        abandoned,
    )
    await onboarding.start(None, entry="home")
    rows = await Onboarding.raw("SELECT * FROM reef_onboarding_weeks(true)")
    old = next(
        r
        for r in rows
        if r["entry"] == "guide-pdf"
        and r["stage"] == "confirmed_and_returned"
        and r["starts"]
    )
    assert old["complete"] is True
    assert (
        old["starts"],
        old["verified_users"],
        old["reached"],
        old["denominator"],
        old["pct"],
    ) == (2, 1, 1, 2, 50)
    assert (old["matured_starts"], old["pending_starts"]) == (2, 0)
    home = next(
        r
        for r in rows
        if r["entry"] == "home" and r["stage"] == "starts" and r["starts"]
    )
    assert home["complete"] is False
    assert (home["matured_starts"], home["pending_starts"]) == (0, 1)
    assert all(
        r["reached"] is None and r["denominator"] is None
        for r in rows
        if r["availability"] != "available"
    )
    no_traffic = next(
        r
        for r in rows
        if r["week"] == old["week"]
        and r["entry"] == "directory-mcp"
        and r["stage"] == "starts"
    )
    assert no_traffic["starts"] == no_traffic["reached"] == 0
    assert no_traffic["pct"] is None
    # The original report remains numerically identical for its existing stages.
    legacy = await Onboarding.raw("SELECT * FROM reef_onboarding_weeks()")
    for row in legacy:
        current = next(
            r
            for r in rows
            if r["week"] == row["week"]
            and r["entry"] == "all"
            and r["stage"] == row["stage"]
        )
        for field in ("starts", "reached", "pct", "median_seconds"):
            assert current[field] == row[field]
    write_report = run_path(
        str(Path(__file__).parents[1] / "scripts/onboarding_report.py")
    )["write_report"]

    output = StringIO()
    write_report([old, home, no_traffic], output)
    assert "denominator" in output.getvalue()
    assert "explicit_and_return_proxy" in output.getvalue()


async def test_purge_at_90_days_includes_attribution(seed):
    keep, remove = uuid4(), uuid4()
    for key, offset in ((keep, 1), (remove, -1)):
        await seed.execute(
            "INSERT INTO onboarding(id,entry,started) VALUES($1,'invitation',(now() AT TIME ZONE 'UTC')-interval '90 days'+make_interval(hours=>$2))",
            key,
            offset,
        )
    await onboarding.purge()
    assert [r["id"] for r in await seed.fetch("SELECT id FROM onboarding")] == [keep]


async def test_matured_early_starts_do_not_complete_a_week(seed):
    await seed.execute("""INSERT INTO onboarding(id,entry,started)
      VALUES(gen_random_uuid(),'home',date_trunc('week',now() AT TIME ZONE 'UTC')-interval '14 days')""")
    row = (
        await Onboarding.raw("""SELECT * FROM reef_onboarding_weeks(true)
      WHERE entry='home' AND stage='starts' AND starts=1""")
    )[0]
    assert row["complete"] is False
    assert (row["matured_starts"], row["pending_starts"]) == (1, 0)


@pytest.mark.parametrize("setting", ["log", "onboarding"])
async def test_opt_out_covers_start_and_new_milestones(
    world, seed, monkeypatch, setting
):
    alice, _, _ = world
    principal = caller_for(alice).principal
    monkeypatch.setattr(get_settings().calls, setting, False)
    key = await onboarding.start(None, entry="home")
    await onboarding.identify(principal, str(key), new=True)
    await onboarding.saved(principal)
    await onboarding.successful_call(principal, True)
    assert await onboarding.feedback_status(principal) == {}
    assert not await onboarding.respond(principal, True)
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 0


async def test_analytics_failure_keeps_outer_transaction_usable(
    world, monkeypatch, caplog
):
    alice, _, _ = world
    principal = caller_for(alice).principal
    raw = Onboarding.raw

    def broken(query, *args):
        if "onboarding" in query.lower():
            return raw("SELECT 1/0 /* private-text-must-not-be-logged */")
        return raw(query, *args)

    monkeypatch.setattr(Onboarding, "raw", broken)
    async with transaction_scope():
        key = await onboarding.start(None, entry="home")
        await onboarding.identify(principal, str(key), new=True)
        await onboarding.saved(principal)
        await onboarding.successful_call(principal, True)
        assert await onboarding.feedback_status(principal) == {}
        assert not await onboarding.respond(principal, True)
        assert (await raw("SELECT 42 AS alive"))[0]["alive"] == 42
    assert "Skipped onboarding measurement" in caplog.text
    assert "private-text-must-not-be-logged" not in caplog.text


async def test_migration_round_trip_and_rights(seed):
    """Use this dedicated test DB only; preserve legacy rows through upgrade."""
    async with seed.transaction():
        key = uuid4()
        await seed.execute("INSERT INTO onboarding(id) VALUES($1)", key)
        await seed.execute("SET LOCAL ROLE reef")
        for statement in BACKWARDS:
            await seed.execute(statement)
        for statement in STATEMENTS * 2:
            await seed.execute(statement)
        await seed.execute("RESET ROLE")
        row = await seed.fetchrow(
            "SELECT entry,returned_recall FROM onboarding WHERE id=$1", key
        )
        assert tuple(row) == ("unknown", None)
        rights = await seed.fetchrow("""SELECT prosecdef,proconfig,pg_get_userbyid(proowner) AS owner
          FROM pg_proc WHERE oid='reef_onboarding_weeks(boolean)'::regprocedure""")
        assert rights["prosecdef"]
        assert rights["owner"] == "reef_authz"
        assert rights["proconfig"] == ["search_path=pg_catalog, pg_temp"]
        assert not await seed.fetchval("""SELECT EXISTS(
          SELECT 1 FROM pg_proc p, aclexplode(p.proacl) a
          WHERE p.oid='reef_onboarding_weeks(boolean)'::regprocedure
          AND a.grantee=0 AND a.privilege_type='EXECUTE')""")
        await seed.execute("SET LOCAL ROLE reef_probe")
        assert await seed.fetch("SELECT * FROM onboarding") == []
        assert (
            await seed.fetchval("SELECT count(*) FROM reef_onboarding_weeks(true)") > 0
        )
        await seed.execute("RESET ROLE")
