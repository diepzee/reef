"""Explicit shared-source measurement: privacy, attribution and bounded cohorts."""

import asyncio
import csv
import io
import json
import os
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from runpy import run_path
from uuid import uuid4
from zipfile import ZipFile

import asyncpg
import pytest
import pytest_asyncio
from conftest import _login, caller_for, save_as

from reef import shared_reuse
from reef.access import arm
from reef.account import delete_account_rows
from reef.config import get_settings
from reef.db import transaction_scope
from reef.export import build_full_dump
from reef.methods import find, staged
from reef.models import SharedNoteWeek

CSRF = {"X-Reef-Csrf": "1"}


@pytest_asyncio.fixture
async def reuse(api, world, monkeypatch):
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)
    monkeypatch.setattr(get_settings().calls, "shared_reuse", True)
    monkeypatch.setattr(staged, "_secret", lambda: "s" * 64)
    alice, bob, team = world
    note = await save_as(
        caller_for(alice),
        "team",
        "private-name.md",
        "Private source content",
        title="Private title",
    )
    _login(api, alice)
    return alice, bob, team, note


def url(reuse):
    return f"/api/invited/{reuse[2].id}/note/{reuse[3].id}"


async def offer(api, reuse):
    values = {
        "space": "team",
        "destination": "team",
        "path": reuse[3].path,
        "email": reuse[1].email,
    }
    preview = await api.post("/api/note-invitations", json=values, headers=CSRF)
    assert preview.status_code == 200, preview.text
    result = await api.post(
        "/api/note-invitations",
        json={**values, "confirm": preview.json()["token"]},
        headers=CSRF,
    )
    assert result.status_code == 200, result.text
    return values, preview.json()


async def report():
    return await SharedNoteWeek.raw("SELECT * FROM reef_shared_reuse_weeks()")


def stage(rows, week, name):
    return next(row for row in rows if row["week"] == week and row["stage"] == name)


async def test_only_explicit_owner_confirmation_and_recipient_open_count(
    api, reuse, seed
):
    _, bob, _, note = reuse
    values = {
        "space": "team",
        "destination": "team",
        "path": note.path,
        "email": bob.email,
    }
    assert (
        await api.post("/api/note-invitations", json=values, headers=CSRF)
    ).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM shared_invitations") == 0
    values, consent = await offer(api, reuse)
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM shared_invitations WHERE accepted IS NOT NULL"
        )
        == 0
    )
    # A generated link and its transport retry are neither acceptance nor delivery.
    await api.post(
        "/api/note-invitations",
        json={**values, "confirm": consent["token"]},
        headers=CSRF,
    )
    assert await seed.fetchval("SELECT count(*) FROM shared_invitations") == 1
    _login(api, bob)
    for _ in range(2):
        assert (await api.get(url(reuse))).status_code == 200
        assert (await api.get(url(reuse) + "/source")).status_code == 200
    await find.open(
        caller_for(bob), "Automated read excluded", refs=["team/private-name.md"]
    )
    await find.recall(
        caller_for(bob), "Search impression excluded", question="Private source"
    )
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0
    assert (await api.post(url(reuse), headers=CSRF)).status_code == 200
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM shared_invitations WHERE accepted IS NOT NULL AND first_reuse IS NOT NULL"
        )
        == 1
    )
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 1
    week = datetime.now(UTC).date() - timedelta(days=datetime.now(UTC).weekday())
    rows = await report()
    assert stage(rows, week, "invite_accepted")["reached"] == 1
    assert stage(rows, week, "confirmed_helpful")["reached"] == 0
    assert stage(rows, week, "invitation_delivered")["reached"] is None


async def test_repeat_and_concurrent_opens_count_one_note_per_space_week(
    api, reuse, graph, seed
):
    _, bob, team, _ = reuse
    _login(api, bob)
    responses = await asyncio.gather(
        *[api.post(url(reuse), headers=CSRF) for _ in range(3)]
    )
    assert all(r.status_code == 200 for r in responses)
    carol = await graph.person("carol@example.test", "Carol")
    await seed.execute(
        "INSERT INTO memberships(person_id,space_id,alias,role) VALUES($1,$2,'another-name','member')",
        carol.id,
        team.id,
    )
    _login(api, carol)
    assert (await api.post(url(reuse) + "/open", headers=CSRF)).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 2
    opened = next(
        r
        for r in await report()
        if r["stage"] == "deliberate_reopen" and r["reached"] is not None
    )
    assert opened["reached"] == 1
    assert opened["denominator"] is None


@pytest.mark.parametrize("switch", ["log", "onboarding", "shared_reuse"])
async def test_each_opt_out_keeps_functional_invitation_and_open_working(
    api, reuse, seed, monkeypatch, switch
):
    monkeypatch.setattr(get_settings().calls, switch, False)
    await offer(api, reuse)
    _login(api, reuse[1])
    assert (await api.post(url(reuse), headers=CSRF)).json()[
        "body"
    ] == "Private source content"
    assert await seed.fetchval("SELECT count(*) FROM shared_invitations") == 0
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0


async def test_self_test_accounts_and_unknown_contributors_are_excluded(
    api, reuse, seed
):
    alice, bob, _, note = reuse
    assert (await api.post(url(reuse), headers=CSRF)).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES($1)", bob.id)
    await offer(api, reuse)
    _login(api, bob)
    assert (await api.post(url(reuse), headers=CSRF)).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0
    assert await seed.fetchval("SELECT count(*) FROM shared_invitations") == 0
    await seed.execute("DELETE FROM test_accounts WHERE person_id=$1", bob.id)
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES($1)", alice.id)
    assert (await api.post(url(reuse), headers=CSRF)).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0
    await seed.execute("DELETE FROM test_accounts WHERE person_id=$1", alice.id)
    await seed.execute(
        "UPDATE revisions SET author_id=NULL WHERE engram_id=$1", note.id
    )
    assert (await api.post(url(reuse), headers=CSRF)).status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0


async def test_edits_do_not_change_contributor_and_feedback_is_version_bound(
    api, reuse, seed
):
    alice, bob, _, note = reuse
    await save_as(caller_for(bob), "team", note.path, "Edited by recipient")
    _login(api, bob)
    assert (await api.post(url(reuse), headers=CSRF)).status_code == 200
    assert (
        await seed.fetchval("SELECT contributor_id FROM shared_note_weeks") == alice.id
    )
    feedback = url(reuse) + "/feedback"
    assert not (
        await api.post(feedback, json={"useful": True, "version": 1}, headers=CSRF)
    ).json()["recorded"]
    assert (
        await api.post(feedback, json={"useful": True, "version": 2}, headers=CSRF)
    ).json()["recorded"]
    assert not (
        await api.post(feedback, json={"useful": False, "version": 2}, headers=CSRF)
    ).json()["recorded"]
    await save_as(caller_for(bob), "team", note.path, "A later version")
    await api.post(url(reuse) + "/open", headers=CSRF)
    # The export must not relabel an earlier confirmation with the newer version.
    assert await seed.fetchval("SELECT version FROM shared_note_weeks") == 2
    _login(api, alice)
    await api.post(url(reuse), headers=CSRF)
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 1


async def test_helpfulness_requires_deliberate_open_and_csrf(api, reuse):
    _login(api, reuse[1])
    feedback = url(reuse) + "/feedback"
    assert not (
        await api.post(feedback, json={"useful": True, "version": 1}, headers=CSRF)
    ).json()["recorded"]
    assert (await api.post(url(reuse))).status_code == 403
    await api.post(url(reuse), headers=CSRF)
    assert (
        await api.post(feedback, json={"useful": "yes", "version": 1}, headers=CSRF)
    ).status_code == 400
    assert (
        await api.post(feedback, json={"useful": False, "version": 1}, headers=CSRF)
    ).json()["recorded"]
    row = next(
        r
        for r in await report()
        if r["stage"] == "not_helpful" and r["reached"] is not None
    )
    assert row["reached"] == row["denominator"] == 1


async def test_removed_membership_denies_new_measurements_without_rewriting_history(
    api, reuse, seed
):
    alice, bob, _, note = reuse
    await offer(api, reuse)
    _login(api, bob)
    await api.post(url(reuse), headers=CSRF)
    _login(api, alice)
    assert (
        await api.delete("/api/spaces/team/members/bob@x.com", headers=CSRF)
    ).status_code == 200
    _login(api, bob)
    for suffix in ("", "/open", "/feedback"):
        assert (
            await api.post(
                url(reuse) + suffix, json={"useful": True, "version": 1}, headers=CSRF
            )
        ).status_code == 404
    assert not await shared_reuse.action(caller_for(bob).principal, note.id, "open")
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 1
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM shared_note_weeks WHERE confirmed IS NOT NULL"
        )
        == 0
    )


async def test_rls_hides_history_from_owner_and_export_is_personal(api, reuse, probe):
    alice, bob, _, note = reuse
    await offer(api, reuse)
    _login(api, bob)
    await api.post(url(reuse), headers=CSRF)
    async with probe.transaction():
        await probe.execute("SELECT set_config('app.person_id',$1,true)", str(alice.id))
        assert await probe.fetch("SELECT * FROM shared_note_weeks") == []
        assert await probe.fetch("SELECT * FROM shared_invitations") == []
        assert not await probe.fetchval(
            "SELECT reef_shared_action($1,'open',NULL)", note.id
        )
    async with probe.transaction():
        await probe.execute("SELECT set_config('app.person_id',$1,true)", str(bob.id))
        assert len(await probe.fetch("SELECT * FROM shared_note_weeks")) == 1
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await probe.execute("DELETE FROM shared_note_weeks")
    for person, expected in ((alice, False), (bob, True)):
        async with transaction_scope():
            await arm(caller_for(person).principal)
            with ZipFile(
                BytesIO(await build_full_dump(caller_for(person).principal))
            ) as archive:
                assert ("data/shared-reuse.json" in archive.namelist()) is expected
                if expected:
                    payload = archive.read("data/shared-reuse.json").decode()
                    assert all(
                        value not in payload
                        for value in (
                            "Private",
                            "private-name",
                            "bob@",
                            "alice@",
                            "inviter_id",
                            "person_id",
                            "contributor_id",
                        )
                    )
                    assert len(json.loads(payload)["note_weeks"]) == 1


@pytest.mark.parametrize("target", ["recipient", "contributor", "note", "space"])
async def test_deletion_cascades_measurements(api, reuse, seed, target):
    alice, bob, team, note = reuse
    await offer(api, reuse)
    _login(api, bob)
    await api.post(url(reuse), headers=CSRF)
    table, key = {
        "recipient": ("persons", bob.id),
        "contributor": ("persons", alice.id),
        "note": ("engrams", note.id),
        "space": ("spaces", team.id),
    }[target]
    if table == "persons":
        person = bob if target == "recipient" else alice
        async with transaction_scope():
            await delete_account_rows(caller_for(person).principal)
    else:
        await seed.execute(f"DELETE FROM {table} WHERE id=$1", key)
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0
    assert await seed.fetchval("SELECT count(*) FROM shared_invitations") == 0


async def test_retention_runs_after_opt_out(api, reuse, seed, monkeypatch):
    await offer(api, reuse)
    _login(api, reuse[1])
    await api.post(url(reuse), headers=CSRF)
    await seed.execute(
        "UPDATE shared_invitations SET offered=offered-interval '91 days'"
    )
    await seed.execute("UPDATE shared_note_weeks SET week=week-interval '91 days'")
    monkeypatch.setattr(get_settings().calls, "shared_reuse", False)
    await shared_reuse.purge()
    assert await seed.fetchval("SELECT count(*) FROM shared_note_weeks") == 0
    assert await seed.fetchval("SELECT count(*) FROM shared_invitations") == 0


async def test_measurement_failure_does_not_abort_content_or_acceptance(
    api, reuse, monkeypatch
):
    original = SharedNoteWeek.raw
    monkeypatch.setattr(
        SharedNoteWeek, "raw", lambda *args, **kw: original("SELECT 1/0 AS recorded")
    )
    await offer(api, reuse)
    _login(api, reuse[1])
    assert (await api.post(url(reuse), headers=CSRF)).json()[
        "body"
    ] == "Private source content"
    # The outer request is still usable after the failed measurement statement.
    assert (await api.get("/api/engrams/team/private-name.md")).status_code == 200


async def test_week_is_utc_even_for_a_different_connection_timezone(api, reuse, seed):
    async with transaction_scope():
        await SharedNoteWeek.raw("SET LOCAL TIME ZONE 'Pacific/Kiritimati'")
        assert await shared_reuse.action(
            caller_for(reuse[1]).principal, reuse[3].id, "open"
        )
    row = await seed.fetchrow("SELECT week,opened FROM shared_note_weeks")
    now = datetime.now(UTC).replace(tzinfo=None)
    monday = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    assert row["week"] == monday
    assert abs((now - row["opened"]).total_seconds()) < 10


async def test_return_requires_a_later_utc_day_and_is_strictly_inside_28_days(
    api, reuse, seed
):
    await offer(api, reuse)
    _login(api, reuse[1])
    await api.post(url(reuse), headers=CSRF)
    await api.post(url(reuse), headers=CSRF)
    assert await seed.fetchval("SELECT returned FROM shared_invitations") is None
    await seed.execute(
        "UPDATE shared_invitations SET offered=(now() AT TIME ZONE 'UTC')-interval '2 days', first_reuse=(now() AT TIME ZONE 'UTC')-interval '1 day'"
    )
    await api.post(url(reuse) + "/open", headers=CSRF)
    assert await seed.fetchval("SELECT returned IS NOT NULL FROM shared_invitations")
    await seed.execute(
        "UPDATE shared_invitations SET offered=(now() AT TIME ZONE 'UTC')-interval '29 days', first_reuse=(now() AT TIME ZONE 'UTC')-interval '28 days', returned=NULL"
    )
    await api.post(url(reuse) + "/open", headers=CSRF)
    assert await seed.fetchval("SELECT returned FROM shared_invitations") is None


async def test_week_boundary_counts_same_note_once_on_each_side(api, reuse, seed):
    alice, bob, team, note = reuse
    now = datetime.now(UTC).replace(tzinfo=None)
    monday = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    for stamp in (monday - timedelta(microseconds=1), monday):
        await seed.execute(
            "INSERT INTO shared_note_weeks(id,person_id,contributor_id,space_id,note_id,week,opened,version) VALUES($1,$2,$3,$4,$5,date_trunc('week',$6::timestamp),$6,1)",
            uuid4(),
            bob.id,
            alice.id,
            team.id,
            note.id,
            stamp,
        )
    rows = await report()
    assert stage(rows, monday.date(), "deliberate_reopen")["reached"] == 1
    assert (
        stage(rows, (monday - timedelta(days=7)).date(), "deliberate_reopen")["reached"]
        == 1
    )
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES($1)", bob.id)
    assert all(row["reached"] is None for row in await report())


async def test_synthetic_report_denominators_and_privacy(api, reuse, seed, graph):
    """Reproducible real-SQL report; optional output contains synthetic aggregates only."""
    write_report = run_path(
        str(Path(__file__).parents[1] / "scripts/shared_reuse_report.py")
    )["write_report"]

    alice, bob, team, note = reuse
    now = datetime.now(UTC).replace(tzinfo=None)
    monday = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    old = monday - timedelta(weeks=8) + timedelta(hours=1)
    for person, offered, first, returned in (
        (bob, old, old + timedelta(hours=2), old + timedelta(days=7)),
        (
            await graph.person("synthetic-2@example.test", "Second"),
            old,
            old + timedelta(days=1),
            None,
        ),
        (
            await graph.person("synthetic-3@example.test", "Pending"),
            monday,
            monday + timedelta(hours=1),
            None,
        ),
    ):
        await seed.execute(
            "INSERT INTO shared_invitations(id,person_id,inviter_id,contributor_id,space_id,note_id,offered,accepted,first_reuse,returned) VALUES($1,$2,$3,$3,$4,$5,$6,$7,$7,$8)",
            uuid4(),
            person.id,
            alice.id,
            team.id,
            note.id,
            offered,
            first,
            returned,
        )
    await seed.execute(
        "INSERT INTO shared_note_weeks(id,person_id,contributor_id,space_id,note_id,week,opened,version,confirmed) VALUES($1,$2,$3,$4,$5,$6,$7,1,$7)",
        uuid4(),
        bob.id,
        alice.id,
        team.id,
        note.id,
        old.replace(hour=0),
        old + timedelta(hours=2),
    )
    rows = await report()
    assert stage(rows, old.date(), "invite_accepted")["reached"] == 2
    retained = stage(rows, old.date(), "retained_recipient")
    assert (
        retained["reached"],
        retained["denominator"],
        retained["pending"],
        retained["pct"],
    ) == (1, 2, 0, 50)
    first = stage(rows, old.date(), "first_reuse")
    assert first["median_seconds"] == (7200 + 86400) / 2
    pending = stage(rows, monday.date(), "retained_recipient")
    assert (
        pending["reached"],
        pending["denominator"],
        pending["pending"],
        pending["pct"],
        pending["complete"],
    ) == (0, 0, 1, None, False)
    missing = stage(rows, (monday - timedelta(weeks=5)).date(), "deliberate_reopen")
    assert missing["reached"] is None and missing["availability"] == "no_observations"
    stream = io.StringIO()
    write_report(rows, stream)
    csv_text = stream.getvalue()
    assert all(
        value not in csv_text
        for value in (
            str(alice.id),
            str(bob.id),
            str(team.id),
            str(note.id),
            "Private",
            "private-name",
            "example.test",
        )
    )
    parsed = list(csv.DictReader(io.StringIO(csv_text)))
    assert all(
        r["reached"] == "" for r in parsed if r["availability"] == "not_instrumented"
    )
    if output := os.environ.get("REEF_SYNTHETIC_REPORT"):
        assert get_settings().database.test_url.endswith("/reef_plg_signup_test")
        Path(output).write_text(csv_text)


async def test_migration_round_trip_matches_fixture_and_has_no_public_execute(seed):
    from reef.db import run_ddl_atomically
    from reef.piccolo_migrations.reef_2026_12_30t17_00_00_000000 import (
        BACKWARDS,
        STATEMENTS,
    )

    async def shape():
        rows = await seed.fetch(
            "SELECT table_name,column_name,data_type,is_nullable FROM information_schema.columns WHERE table_name IN ('shared_note_weeks','shared_invitations') ORDER BY 1,2"
        )
        return [tuple(row) for row in rows]

    before = await shape()
    await run_ddl_atomically(BACKWARDS)
    assert await shape() == []
    await run_ddl_atomically(STATEMENTS)
    assert await shape() == before
    functions = await seed.fetch(
        "SELECT p.proname,p.prosecdef,pg_get_userbyid(p.proowner) AS owner,p.proconfig FROM pg_proc p WHERE p.proname IN ('reef_shared_offer','reef_shared_action','reef_purge_shared_reuse','reef_shared_reuse_weeks')"
    )
    assert len(functions) == 4
    for function in functions:
        assert function["prosecdef"] and function["owner"] == "reef_authz"
        assert function["proconfig"] == ["search_path=pg_catalog, pg_temp"]
    public_grants = await seed.fetch(
        "SELECT p.proname FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) a WHERE p.proname IN ('reef_shared_offer','reef_shared_action','reef_purge_shared_reuse','reef_shared_reuse_weeks') AND a.grantee=0 AND a.privilege_type='EXECUTE'"
    )
    assert not public_grants
    if output := os.environ.get("REEF_SHARED_SCHEMA_SNAPSHOT"):
        Path(output).write_text(json.dumps(before))
