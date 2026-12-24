"""Consent covers every author whose source may survive in the version in use."""

# ruff: noqa: F811
import pytest
from conftest import _login, caller_for
from test_artifact_data import tracker  # noqa: F401
from test_artifact_shares import app_role, make, shared_world  # noqa: F401

from reef.artifact_data import DataRefused, consent, metadata, operate
from reef.artifacts import save_artifact

CSRF = {"X-Reef-Csrf": "1"}


async def replace(person, artifact, version, *, keeps_data=None):
    """Append a version with the chosen author's name.

    :param person: its author
    :param artifact: the artifact id
    :param version: the expected current version
    :param keeps_data: an optional flag change
    :returns: the updated artifact
    """
    return await save_artifact(
        caller_for(person).principal,
        "team",
        artifact=str(artifact),
        expected_version=version,
        title="Tracker",
        kind="html",
        source=f"<p>version {version + 1}</p>",
        description="Invented tracker",
        message="Edited",
        channel="web",
        keeps_data=keeps_data,
    )


@pytest.mark.parametrize("path", ["replacement", "correction", "undo", "shared_edit"])
async def test_editing_does_not_hide_an_earlier_author(shared_world, tracker, path):
    """A typo, undo or shared edit cannot turn another person's source into own code."""
    from reef.methods.artifacts import correct_artifact, undo_artifact
    from reef.shares import edit_shared

    alice, bob, _, _, _ = shared_world
    a, b = caller_for(alice).principal, caller_for(bob).principal
    async with app_role():
        assert await metadata(a, artifact=tracker) == {
            "consent": "own",
            "may_write_shared": True,
            "authors": [],
        }
        await replace(bob, tracker, 1)
        if path == "replacement":
            await replace(alice, tracker, 2)
        elif path == "correction":
            await correct_artifact(
                caller_for(alice), "team", str(tracker), "2", "3", "Typo", 2
            )
        elif path == "undo":
            await undo_artifact(caller_for(alice), "team", str(tracker), 1)
        else:
            grant = await make(bob, tracker, email=alice.email, level="edit")
            await edit_shared(
                a,
                grant["id"],
                expected_version=2,
                title="Tracker",
                description="Invented",
                source="<p>typo fixed</p>",
            )
        status = await metadata(a, artifact=tracker)
        assert status["consent"] == "ask"
        assert status["authors"] == [bob.display_name]
        for op in ("get", "set", "delete", "list"):
            with pytest.raises(DataRefused) as refused:
                await operate(
                    a, artifact=tracker, version=3, op=op, key="entry", value="secret"
                )
            assert refused.value.code == "data_consent"
        await consent(a, artifact=tracker, version=3)
        assert (await metadata(a, artifact=tracker))["consent"] == "allowed"
        assert (
            await operate(a, artifact=tracker, version=3, op="get", key="entry") is None
        )
        # Accepting Alice alone does not accept Bob's intervening source.
        assert (await metadata(b, artifact=tracker))["consent"] == "ask"


@pytest.mark.parametrize("named", [False, True])
async def test_wire_consent_accepts_all_authors_and_can_be_revoked(
    api, shared_world, tracker, named
):
    """Both routes show pending authors, accept them together and enforce revocation."""
    alice, bob, guest, _, _ = shared_world
    reader = guest if named else bob
    async with app_role():
        await replace(bob, tracker, 1)
        await replace(alice, tracker, 2)
    grant = await make(alice, tracker, email=guest.email) if named else None
    path = f"/api/shared/{grant['id']}" if named else f"/api/artifacts/team/{tracker}"
    _login(api, reader)
    async with app_role():
        data = (await api.get(path)).json()["data"]
        assert data["consent"] == "ask"
        assert data["authors"] == (None if named else [alice.display_name])
        assert "author_name" not in data
        for op in ("get", "set", "delete", "list"):
            response = await api.post(
                path + "/data",
                json={"version": 3, "op": op, "key": "entry", "value": "secret"},
                headers=CSRF,
            )
            assert response.status_code == 403
        assert (
            await api.put(path + "/data/consent", json={"version": 2}, headers=CSRF)
        ).status_code == 409
        assert (
            await api.put(path + "/data/consent", json={"version": 3}, headers=CSRF)
        ).status_code == 204
        data = (await api.get(path)).json()["data"]
        assert data["consent"] == "allowed" and data["authors"] == (
            None if named else []
        )
        assert (
            await api.post(
                path + "/data",
                json={"version": 3, "op": "get", "key": "entry"},
                headers=CSRF,
            )
        ).status_code == 200
        assert (
            await api.delete(path + "/data/consent", headers=CSRF)
        ).status_code == 204
        assert (
            await api.post(
                path + "/data",
                json={"version": 3, "op": "get", "key": "entry"},
                headers=CSRF,
            )
        ).status_code == 403


async def test_fixed_share_uses_only_covered_author_history(shared_world, tracker):
    """A fixed share accepts its earlier authors, never later ones."""
    alice, bob, guest, _, _ = shared_world
    reader = caller_for(guest).principal
    async with app_role():
        await replace(bob, tracker, 1)
        await replace(alice, tracker, 2)
    fixed = await make(alice, tracker, email=guest.email, version=1)
    following = await make(alice, tracker, email=guest.email)
    async with app_role():
        await consent(reader, share=fixed["id"], version=1)
        assert (await metadata(reader, share=fixed["id"]))["consent"] == "allowed"
        assert (await metadata(reader, share=following["id"]))["consent"] == "ask"
        await consent(reader, share=following["id"], version=3)
        assert (await metadata(reader, share=following["id"]))["consent"] == "allowed"


@pytest.mark.parametrize("named", [False, True])
async def test_off_state_keeps_erase_and_revoke_available(
    api, shared_world, tracker, named
):
    """Disabling saving leaves controls while the reader has data or consent."""
    alice, bob, guest, _, _ = shared_world
    reader = guest if named else bob
    grant = await make(alice, tracker, email=guest.email) if named else None
    where = {"share": grant["id"]} if named else {"artifact": tracker}
    path = f"/api/shared/{grant['id']}" if named else f"/api/artifacts/team/{tracker}"
    principal = caller_for(reader).principal
    async with app_role():
        await consent(principal, **where, version=1)
        await operate(
            principal, **where, version=1, op="set", key="entry", value="retained"
        )
        await replace(alice, tracker, 1, keeps_data=False)
    _login(api, reader)
    async with app_role():
        data = (await api.get(path)).json()["data"]
        assert data["consent"] == "off"
        assert data["authors"] == (None if named else [])
        assert (
            await api.post(
                path + "/data",
                json={"version": 2, "op": "get", "key": "entry"},
                headers=CSRF,
            )
        ).status_code == 404
        assert (
            await api.delete(path + "/data/consent", headers=CSRF)
        ).status_code == 204
        assert (await api.get(path)).json()["data"]["consent"] == "off"
        assert (await api.delete(path + "/data", headers=CSRF)).status_code == 204
        assert (await api.get(path)).json()["data"] is None


async def test_off_shared_controls_require_write_rights(shared_world, tracker, seed):
    """Only a writer gets controls for shared values when there is no personal state."""
    alice, bob, _, team, _ = shared_world
    a, b = caller_for(alice).principal, caller_for(bob).principal
    async with app_role():
        await operate(
            a,
            artifact=tracker,
            version=1,
            op="set",
            key="team",
            value="kept",
            shared=True,
        )
        await replace(alice, tracker, 1, keeps_data=False)
        assert (await metadata(b, artifact=tracker))["consent"] == "off"
    await seed.execute(
        "UPDATE memberships SET role='viewer' WHERE space_id=$1 AND person_id=$2",
        team.id,
        bob.id,
    )
    async with app_role():
        assert await metadata(b, artifact=tracker) is None


async def test_deleting_another_author_invalidates_earlier_unknown_consent(
    shared_world, tracker, seed
):
    """A later deletion cannot borrow consent previously given to a different unknown author."""
    from reef.account import delete_account_rows

    alice, bob, guest, team, _ = shared_world
    await seed.execute(
        "INSERT INTO memberships (person_id,space_id,alias,role) VALUES ($1,$2,'team','member')",
        guest.id,
        team.id,
    )
    a = caller_for(alice).principal
    async with app_role():
        await replace(bob, tracker, 1)
        await replace(guest, tracker, 2)
        await delete_account_rows(caller_for(guest).principal)
        await consent(a, artifact=tracker, version=3)
        assert (await metadata(a, artifact=tracker))["consent"] == "allowed"
        await replace(alice, tracker, 3)
        assert (await metadata(a, artifact=tracker))["consent"] == "allowed"
    fixed = await make(alice, tracker, email=bob.email, version=3)
    async with app_role():
        # Unknown acceptance at 4 also covers an earlier fixed version.
        await consent(caller_for(bob).principal, artifact=tracker, version=4)
        assert (await metadata(caller_for(bob).principal, share=fixed["id"]))[
            "consent"
        ] == "allowed"
        await delete_account_rows(caller_for(bob).principal)
        status = await metadata(a, artifact=tracker)
        assert status["consent"] == "ask" and status["authors"] == [None]
        await consent(a, artifact=tracker, version=4)
        assert (await metadata(a, artifact=tracker))["consent"] == "allowed"


@pytest.mark.parametrize("level", ["view", "comment", "edit", "contribute"])
async def test_named_share_effect_discloses_shared_data(
    shared_world, tracker, monkeypatch, level
):
    """The confirmation names saved data access for each named permission."""
    from reef.config import get_settings
    from reef.methods.artifact_sharing import share_artifact

    monkeypatch.setattr(get_settings().web, "session_secret", "s" * 64)
    alice, _, guest, _, _ = shared_world
    async with app_role():
        staged = await share_artifact(
            caller_for(alice),
            "Share",
            "team",
            str(tracker),
            email=guest.email,
            level=level,
        )
    assert "read its saved shared data" in staged["effect"]
    assert ("change that data" in staged["effect"]) == (level in {"edit", "contribute"})


def test_storage_guidance_and_refusals_use_plain_words():
    """Every author-facing guide explains the storage result and failure handling."""
    from pathlib import Path

    from reef.artifact_data import MESSAGES
    from reef.server import keep_artifact

    for text in (
        keep_artifact.__doc__,
        Path("src/reef/protocol.md").read_text(),
        Path("skills/reef/SKILL.md").read_text(),
    ):
        assert "{key, value, shared}" in text and ".value" in text
        assert "JSON value" in text and "reject" in text
        assert "spaces" in text and "slashes" in text and "quotes" in text
    assert "bucket" not in MESSAGES["data_full"]
    assert "data calls" not in MESSAGES["rate_limited"]


async def test_author_deletion_locks_artifacts_in_id_order(shared_world, tracker, seed):
    """Deleting an author waits on the lowest artifact before locking another."""
    import asyncio

    import asyncpg
    from conftest import probe_dsn, wait_for_a_lock

    alice, bob, _, _, _ = shared_world
    async with app_role():
        other = await save_artifact(
            caller_for(alice).principal,
            "team",
            title="Second",
            kind="html",
            source="<p>second</p>",
            description="Invented",
            message="Kept",
            channel="web",
            keeps_data=True,
        )
        await replace(bob, tracker, 1)
        await replace(bob, other.id, 1)
    # The account service removes owned spaces before it deletes the person.
    await seed.execute("DELETE FROM spaces WHERE owner_person_id=$1", bob.id)
    low, high = sorted([tracker, other.id])
    deleting = await asyncpg.connect(probe_dsn())
    observer = await asyncpg.connect(probe_dsn())
    pending = None
    try:
        async with deleting.transaction():
            await deleting.execute(
                "SELECT set_config('app.person_id',$1,true)", str(bob.id)
            )
            async with observer.transaction():
                await observer.execute(
                    "SELECT set_config('app.person_id',$1,true)", str(alice.id)
                )
                async with seed.transaction():
                    await seed.execute(
                        "SELECT id FROM artifacts WHERE id=$1 FOR UPDATE", low
                    )
                    pending = asyncio.create_task(
                        deleting.execute("DELETE FROM persons WHERE id=$1", bob.id)
                    )
                    await wait_for_a_lock(seed)
                    # No higher artifact is locked ahead of the blocked lower one.
                    await observer.fetchval(
                        "SELECT id FROM artifacts WHERE id=$1 FOR UPDATE NOWAIT", high
                    )
            await pending
    finally:
        if pending and not pending.done():
            pending.cancel()
        await deleting.close()
        await observer.close()


@pytest.mark.parametrize("named", [False, True])
async def test_http_edit_cannot_hide_previous_authors(
    api, shared_world, tracker, named
):
    """Both source-edit routes retain the need to accept intervening authors."""
    alice, bob, _, _, _ = shared_world
    async with app_role():
        await replace(bob, tracker, 1)
    grant = await make(bob, tracker, email=alice.email, level="edit") if named else None
    path = f"/api/shared/{grant['id']}" if named else f"/api/artifacts/team/{tracker}"
    _login(api, alice)
    async with app_role():
        response = await api.put(
            path,
            json={
                "expected_version": 2,
                "title": "Tracker",
                "description": "Invented",
                "source": "<p>fixed typo</p>",
            },
            headers=CSRF,
        )
        assert response.status_code == 200
        assert (await api.get(path)).json()["data"]["consent"] == "ask"
        response = await api.post(
            path + "/data",
            json={"version": 3, "op": "get", "key": "entry"},
            headers=CSRF,
        )
        assert response.status_code == 403


@pytest.mark.parametrize("call", ["operate", "control"])
async def test_a_deadlock_with_account_deletion_is_retried(
    shared_world, tracker, monkeypatch, call
):
    """A save or an answer that meets a deletion runs again, and counts once."""
    import asyncpg

    from reef import artifact_data

    alice, _, _, _, _ = shared_world
    principal = caller_for(alice).principal
    real = artifact_data._query
    tries = 0

    async def flaky(sql, *values):
        """Run the statement, then lose the first attempt as a victim does."""
        nonlocal tries
        tries += 1
        answer = await real(sql, *values)
        if tries == 1:
            raise asyncpg.DeadlockDetectedError("forced deadlock")
        return answer

    monkeypatch.setattr(artifact_data, "_query", flaky)
    async with app_role():
        if call == "operate":
            saved = await operate(
                principal, artifact=tracker, version=1, op="set", key="k", value="v"
            )
            assert saved == {"key": "k", "value": "v", "shared": False}
        else:
            await artifact_data.control(
                principal, artifact=tracker, action="erase", shared=False
            )
    assert tries == 2
