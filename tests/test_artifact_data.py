"""Artifact storage remains separate from memory and follows live version rights."""

# ruff: noqa: F811
import pytest
from conftest import caller_for
from test_artifact_shares import app_role, shared_world  # noqa: F401


async def test_data_flag_survives_member_version_paths(shared_world):
    """Creation, replacement and correction carry the flag; undo restores its version."""
    from reef.artifacts import get_version, save_artifact
    from reef.methods.artifacts import correct_artifact, keep_artifact, undo_artifact

    alice, _, _, _, _ = shared_world
    caller = caller_for(alice)
    async with app_role():
        created = await keep_artifact(
            caller,
            "Make a tracker",
            "team",
            "Tracker",
            "html",
            "<p>one</p>",
            "An invented tracker",
            keeps_data=True,
        )
        key = created["artifact"]
        current = await get_version(key, 1)
        assert current.keeps_data is True
        await correct_artifact(caller, "team", key, "one", "two", "Changed", 1)
        assert (await get_version(key, 2)).keeps_data is True
        await keep_artifact(
            caller,
            "Disable storage",
            "team",
            "Tracker",
            "html",
            "<p>three</p>",
            "An invented tracker",
            artifact=key,
            expected_version=2,
            keeps_data=False,
        )
        assert (await get_version(key, 3)).keeps_data is False
        await undo_artifact(caller, "team", key, 1)
        assert (await get_version(key, 4)).keeps_data is True
        await save_artifact(
            caller.principal,
            "team",
            artifact=key,
            expected_version=4,
            title="Tracker",
            kind="html",
            source="<p>five</p>",
            description="An invented tracker",
            message="Edited in the app",
            channel="web",
        )
        assert (await get_version(key, 5)).keeps_data is True


@pytest.mark.parametrize("kind", ["svg", "markdown", "slides", "sheet", "mermaid"])
async def test_other_kinds_cannot_keep_data(shared_world, kind):
    """The version flag is refused for every non-executable artifact kind."""
    from reef.artifacts import ArtifactRefused, save_artifact

    alice, _, _, _, _ = shared_world
    with pytest.raises(ArtifactRefused) as refused:
        async with app_role():
            await save_artifact(
                caller_for(alice).principal,
                "team",
                title="Invalid tracker",
                kind=kind,
                source="invented",
                description="A sample",
                message="Kept",
                channel="assistant",
                keeps_data=True,
            )
    assert refused.value.code == "artifact_data_kind"


@pytest.fixture
async def tracker(shared_world):
    """Keep an invented tracker under production-equivalent rights."""
    from reef.artifacts import save_artifact

    alice, _, _, _, _ = shared_world
    async with app_role():
        item = await save_artifact(
            caller_for(alice).principal,
            "team",
            title="Tracker",
            kind="html",
            source="<p>tracker</p>",
            description="Invented tracker",
            message="Kept",
            channel="assistant",
            keeps_data=True,
        )
    return item.id


async def test_storage_consent_and_personal_isolation(shared_world, tracker):
    """Every read/write requires author consent, and personal buckets never mix."""
    from reef.artifact_data import DataRefused, consent, operate

    alice, bob, _, _, _ = shared_world
    async with app_role():
        assert await operate(
            caller_for(alice).principal,
            artifact=tracker,
            version=1,
            op="set",
            key="entry",
            value="Alice",
        ) == {"key": "entry", "value": "Alice", "shared": False}
    for op in ("get", "set", "delete", "list"):
        with pytest.raises(DataRefused) as refused:
            async with app_role():
                await operate(
                    caller_for(bob).principal,
                    artifact=tracker,
                    version=1,
                    op=op,
                    key="entry",
                    value="Bob",
                )
        assert refused.value.code == "data_consent"
    async with app_role():
        await consent(caller_for(bob).principal, artifact=tracker, version=1)
        assert (
            await operate(
                caller_for(bob).principal,
                artifact=tracker,
                version=1,
                op="get",
                key="entry",
            )
            is None
        )
        await operate(
            caller_for(bob).principal,
            artifact=tracker,
            version=1,
            op="set",
            key="entry",
            value="Bob",
        )
        assert (
            await operate(
                caller_for(alice).principal,
                artifact=tracker,
                version=1,
                op="get",
                key="entry",
            )
        )["value"] == "Alice"


async def test_viewer_writes_only_personal_bucket(shared_world, tracker, seed):
    """A space reader can keep personal data but cannot change shared data."""
    from reef.artifact_data import DataRefused, consent, control, operate

    alice, bob, _, team, _ = shared_world
    await seed.execute(
        "UPDATE memberships SET role='viewer' WHERE person_id=$1 AND space_id=$2",
        bob.id,
        team.id,
    )
    async with app_role():
        await consent(caller_for(bob).principal, artifact=tracker, version=1)
        await operate(
            caller_for(alice).principal,
            artifact=tracker,
            version=1,
            op="set",
            key="shared-entry",
            value="Shared",
            shared=True,
        )
        assert (
            await operate(
                caller_for(bob).principal,
                artifact=tracker,
                version=1,
                op="get",
                key="shared-entry",
                shared=True,
            )
        )["value"] == "Shared"
    for op in ("set", "delete"):
        with pytest.raises(DataRefused) as refused:
            async with app_role():
                await operate(
                    caller_for(bob).principal,
                    artifact=tracker,
                    version=1,
                    op=op,
                    key="shared-entry",
                    value="Changed",
                    shared=True,
                )
        assert refused.value.code == "data_read_only"

    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await control(
                caller_for(bob).principal, artifact=tracker, action="erase", shared=True
            )
        assert refused.value.code == "data_read_only"


@pytest.mark.parametrize("level", ["view", "comment", "edit", "contribute"])
async def test_named_data_rights_and_shared_edits(shared_world, tracker, level):
    """Every named level has a private bucket; only contributors and editors write shared."""
    from test_artifact_shares import make

    from reef.artifact_data import DataRefused, consent, metadata, operate
    from reef.shares import edit_shared, read_shared

    alice, _, guest, _, _ = shared_world
    grant = await make(alice, tracker, email=guest.email, level=level)
    person = caller_for(guest).principal
    async with app_role():
        found = await read_shared(person, grant["id"])
        assert found["keeps_data"] is True
        assert (await metadata(person, share=grant["id"]))["author_name"] is None
        await consent(person, share=grant["id"], version=1)
        for shared in (False, True):
            args = {
                "share": grant["id"],
                "version": 1,
                "shared": shared,
                "key": "item",
                "value": "kept",
            }
            if shared and level not in {"edit", "contribute"}:
                for op in ("set", "delete"):
                    with pytest.raises(DataRefused, match="may not change"):
                        await operate(person, op=op, **args)
            else:
                await operate(person, op="set", **args)
                assert (await operate(person, op="get", **args))["value"] == "kept"
                assert (await operate(person, op="list", **args))["keys"] == ["item"]
                assert (await operate(person, op="delete", **args))["deleted"] is True
        if level == "edit":
            revised = await edit_shared(
                person,
                grant["id"],
                expected_version=1,
                title="Edited",
                description="Edited tracker",
                source="<p>New author</p>",
            )
            assert revised["keeps_data"] is True
            assert (await metadata(person, share=grant["id"]))["consent"] == "own"


async def test_link_snapshot_requires_explicit_opt_in(shared_world, tracker):
    """A link sees shared values only, only by opt-in and for its covered version."""
    from test_artifact_shares import make

    from reef.artifact_data import DataRefused, link_data, operate

    alice, _, _, _, _ = shared_world
    hidden = await make(alice, tracker)
    shown = await make(alice, tracker, shows_data=True)
    async with app_role():
        for shared in (False, True):
            await operate(
                caller_for(alice).principal,
                artifact=tracker,
                version=1,
                op="set",
                key="entry",
                value="shared" if shared else "private",
                shared=shared,
            )
        assert await link_data(shown["token"], 1) == {"items": {"entry": "shared"}}
        for token in (hidden["token"], "z" * 43):
            with pytest.raises(DataRefused) as refused:
                await link_data(token, 1)
            assert refused.value.code == "not_found"
        with pytest.raises(DataRefused) as refused:
            await link_data(shown["token"], 2)
        assert refused.value.code == "version_conflict"


async def test_controls_and_version_author_changes(shared_world, tracker, seed):
    """New authors ask again; controls work without consent after data is disabled."""
    from reef.artifact_data import DataRefused, consent, control, metadata, operate
    from reef.artifacts import save_artifact

    alice, bob, _, _, _ = shared_world
    a, b = caller_for(alice).principal, caller_for(bob).principal
    async with app_role():
        await consent(b, artifact=tracker, version=1)
        await operate(
            b, artifact=tracker, version=1, op="set", key="entry", value="kept"
        )
        await save_artifact(
            b,
            "team",
            artifact=str(tracker),
            expected_version=1,
            title="New author",
            kind="html",
            source="<p>New author</p>",
            description="New author",
            message="Change",
            channel="web",
        )
        assert (await metadata(a, artifact=tracker))["consent"] == "ask"
        assert (await metadata(b, artifact=tracker))["consent"] == "own"
        assert (await operate(b, artifact=tracker, version=2, op="get", key="entry"))[
            "value"
        ] == "kept"
        with pytest.raises(DataRefused) as refused:
            await operate(a, artifact=tracker, version=1, op="get", key="entry")
        assert refused.value.code == "version_conflict"
        await save_artifact(
            a,
            "team",
            artifact=str(tracker),
            expected_version=2,
            title="Off",
            kind="html",
            source="<p>Off</p>",
            description="Off",
            message="Off",
            channel="web",
            keeps_data=False,
        )
        assert await metadata(b, artifact=tracker) is None
        await control(b, artifact=tracker, action="revoke")
        await control(b, artifact=tracker, action="erase")
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM artifact_data WHERE artifact_id=$1", tracker
        )
        == 0
    )


@pytest.mark.parametrize(
    "key", ["", "a b", "a/b", "a\\b", "a'b", 'a"b', "a\u2003b", "x" * 201]
)
async def test_invalid_keys_have_fixed_words(shared_world, tracker, key):
    """Invalid keys are refused in words without reflecting any input."""
    from reef.artifact_data import DataRefused, operate

    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await operate(
                caller_for(shared_world[0]).principal,
                artifact=tracker,
                version=1,
                op="set",
                key=key,
                value="SECRET",
            )
        assert refused.value.code == "data_key"
        assert "SECRET" not in str(refused.value)


async def test_utf8_quotas_and_refused_calls_count(shared_world, tracker, seed):
    """Value and bucket limits count UTF-8 bytes and rejected attempts consume budget."""
    from reef.artifact_data import DataRefused, operate

    person = caller_for(shared_world[0]).principal
    async with app_role():
        await operate(
            person,
            artifact=tracker,
            version=1,
            op="set",
            key="entry",
            value="é" * 50000,
        )
        with pytest.raises(DataRefused) as refused:
            await operate(
                person,
                artifact=tracker,
                version=1,
                op="set",
                key="entry",
                value="é" * 50001,
            )
        assert refused.value.code == "data_value"
    assert (
        await seed.fetchval(
            "SELECT calls FROM artifact_data_rates WHERE person_id=$1", person.person_id
        )
        == 2
    )
    await seed.execute(
        "UPDATE artifact_data_rates SET calls=300 WHERE person_id=$1", person.person_id
    )
    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await operate(person, artifact=tracker, version=1, op="get", key="entry")
        assert refused.value.code == "rate_limited"


async def test_direct_tables_and_kind_switch_are_closed(shared_world, tracker, probe):
    """Production rights cannot read raw buckets or bypass the executable-kind guard."""
    from asyncpg import InsufficientPrivilegeError, PostgresError

    for table in ("artifact_data", "artifact_data_consents", "artifact_data_rates"):
        async with probe.transaction():
            with pytest.raises(InsufficientPrivilegeError):
                await probe.fetch("SELECT * FROM " + table)
    # The ordinary version INSERT policy still applies, with the extra kind guard.
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id',$1,true)", str(shared_world[0].id)
        )
        with pytest.raises(PostgresError):
            await probe.execute(
                "UPDATE artifacts SET kind='markdown' WHERE id=$1", tracker
            )


async def test_export_and_deletion_cover_data_after_leaving(
    shared_world, tracker, seed
):
    """Exports include the reader's lost-access personal data, and no other reader's."""
    import json

    from reef.artifact_data import consent, operate
    from reef.export import build_json_export

    alice, bob, _, team, _ = shared_world
    a, b = caller_for(alice).principal, caller_for(bob).principal
    async with app_role():
        await consent(b, artifact=tracker, version=1)
        await operate(
            a, artifact=tracker, version=1, op="set", key="entry", value="alice-private"
        )
        await operate(
            b, artifact=tracker, version=1, op="set", key="entry", value="bob-private"
        )
        await operate(
            b,
            artifact=tracker,
            version=1,
            op="set",
            key="entry",
            value="team-data",
            shared=True,
        )
    await seed.execute(
        "DELETE FROM memberships WHERE person_id=$1 AND space_id=$2", bob.id, team.id
    )
    async with app_role():
        dumped = json.loads(await build_json_export(b))
        assert [row["value"] for row in dumped["artifact_data"]] == ["bob-private"]
        dumped = json.loads(await build_json_export(a))
        assert {row["value"] for row in dumped["artifact_data"]} == {
            "alice-private",
            "team-data",
        }
    from reef.account import delete_account_rows

    async with app_role():
        await delete_account_rows(b)
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM artifact_data WHERE person_id=$1", bob.id
        )
        == 0
    )
    row = await seed.fetchrow(
        "SELECT value,written_by FROM artifact_data WHERE artifact_id=$1 AND person_id IS NULL",
        tracker,
    )
    assert row["value"] == "team-data" and row["written_by"] is None
    await seed.execute("DELETE FROM artifacts WHERE id=$1", tracker)
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM artifact_data WHERE artifact_id=$1", tracker
        )
        == 0
    )


@pytest.mark.parametrize("limit", ["keys", "bytes"])
async def test_concurrent_bucket_limits(shared_world, tracker, seed, limit):
    """Two independent production-role transactions cannot pass one remaining slot."""
    import asyncio
    import json

    import asyncpg
    from conftest import probe_dsn

    alice, bob, _, _, _ = shared_world
    from reef.artifact_data import consent

    async with app_role():
        await consent(caller_for(bob).principal, artifact=tracker, version=1)
    if limit == "keys":
        await seed.execute(
            "INSERT INTO artifact_data(id,artifact_id,key,value,updated_at) SELECT gen_random_uuid(),$1,'k'||n,'',now() FROM generate_series(1,999)n",
            tracker,
        )
        value = "x"
    else:
        await seed.execute(
            "INSERT INTO artifact_data(id,artifact_id,key,value,updated_at) SELECT gen_random_uuid(),$1,'k'||n,repeat('x',100000),now() FROM generate_series(1,49)n",
            tracker,
        )
        value = "x" * 60000

    async def write(person, key):
        """Commit one request on its own constrained connection."""
        connection = await asyncpg.connect(probe_dsn())
        try:
            async with connection.transaction():
                await connection.execute(
                    "SELECT set_config('app.person_id',$1,true)", str(person.id)
                )
                return json.loads(
                    await connection.fetchval(
                        "SELECT reef_data_operation($1,NULL,1,'set',$2,$3,NULL,true)",
                        tracker,
                        key,
                        value,
                    )
                )
        finally:
            await connection.close()

    results = await asyncio.gather(write(alice, "first"), write(bob, "second"))
    assert sum("result" in result for result in results) == 1
    assert sum(result.get("error") == "data_full" for result in results) == 1


async def test_fixed_share_stays_on_its_author_and_controls_close(
    shared_world, tracker, seed
):
    """Fixed grants keep their author; stopped, blocked and departed grants lose data access."""
    from test_artifact_shares import make

    from reef.artifact_data import DataRefused, consent, control, operate
    from reef.artifacts import save_artifact
    from reef.shares import stop_share

    alice, bob, guest, team, _ = shared_world
    fixed = await make(alice, tracker, email=guest.email, version=1)
    following = await make(alice, tracker, email=guest.email)
    reader = caller_for(guest).principal
    async with app_role():
        await consent(reader, share=fixed["id"], version=1)
        await save_artifact(
            caller_for(bob).principal,
            "team",
            artifact=str(tracker),
            expected_version=1,
            title="Bob",
            kind="html",
            source="<p>Bob</p>",
            description="Bob",
            message="Bob",
            channel="web",
        )
        assert (
            await operate(reader, share=fixed["id"], version=1, op="get", key="entry")
            is None
        )
        with pytest.raises(DataRefused) as refused:
            await operate(
                reader, share=following["id"], version=2, op="get", key="entry"
            )
        assert refused.value.code == "data_consent"
        await stop_share(caller_for(alice).principal, fixed["id"])
        with pytest.raises(DataRefused) as refused:
            await control(reader, share=fixed["id"], action="erase")
        assert refused.value.code == "not_found"
    await seed.execute(
        "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", tracker
    )
    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await consent(reader, share=following["id"], version=2)
        assert refused.value.code == "not_found"
    await seed.execute(
        "UPDATE artifacts SET shares_blocked_at=NULL WHERE id=$1", tracker
    )
    await seed.execute(
        "DELETE FROM memberships WHERE person_id=$1 AND space_id=$2", alice.id, team.id
    )
    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await consent(reader, share=following["id"], version=2)
        assert refused.value.code == "not_found"


async def test_deleted_author_requires_version_specific_consent(
    shared_world, tracker, seed
):
    """Deleting an author removes prior consent; each unknown version asks anew."""
    from reef.artifact_data import DataRefused, consent, metadata, operate
    from reef.artifacts import save_artifact

    alice, bob, _, _, _ = shared_world
    a, b = caller_for(alice).principal, caller_for(bob).principal
    async with app_role():
        for version in (1, 2):
            await save_artifact(
                b,
                "team",
                artifact=str(tracker),
                expected_version=version,
                title="Bob",
                kind="html",
                source="<p>Bob</p>",
                description="Bob",
                message="Bob",
                channel="web",
            )
        await consent(a, artifact=tracker, version=3)
    from reef.account import delete_account_rows

    async with app_role():
        await delete_account_rows(b)
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM artifact_data_consents WHERE author_id=$1", bob.id
        )
        == 0
    )
    async with app_role():
        assert (await metadata(a, artifact=tracker))["consent"] == "ask"
        await consent(a, artifact=tracker, version=3)
        assert (await metadata(a, artifact=tracker))["consent"] == "allowed"
    await seed.execute("UPDATE artifacts SET version=2 WHERE id=$1", tracker)
    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await operate(a, artifact=tracker, version=2, op="get", key="entry")
        assert refused.value.code == "data_consent"


async def test_data_never_reaches_assistant_discovery(
    shared_world, tracker, caplog, captured, seed
):
    """Only source and flags reach assistant reads, never bucket keys or values."""
    import json

    from reef.artifact_data import operate
    from reef.methods import find

    alice = shared_world[0]
    caller = caller_for(alice)
    key = "hidden-storage-key-sentinel"
    value = "hidden-storage-value-sentinel"
    async with app_role():
        await operate(
            caller.principal,
            artifact=tracker,
            version=1,
            op="set",
            key=key,
            value=value,
        )
        opened = await find.open(caller, "look", [f"artifact:team/{tracker}"])
        index = await find.load_index(caller, "start")
        recalled = await find.recall(caller, "look", question="Tracker")
    replies = json.dumps([opened, index, recalled])
    assert key not in replies and value not in replies
    logs = str(await seed.fetch("SELECT * FROM call_log WHERE method='open'"))
    assert key not in logs and value not in logs


async def test_contribute_keeps_comments_while_data_disabled(shared_world, tracker):
    """Existing contributors retain comments; new contributors require data enabled."""
    from test_artifact_shares import make

    from reef.artifact_data import DataRefused, consent, operate
    from reef.artifacts import save_artifact
    from reef.comments import add_comment
    from reef.shares import ShareRefused, make_share

    alice, _, guest, _, _ = shared_world
    grant = await make(alice, tracker, email=guest.email, level="contribute")
    a, g = caller_for(alice).principal, caller_for(guest).principal
    async with app_role():
        await consent(g, share=grant["id"], version=1)
        await save_artifact(
            a,
            "team",
            artifact=str(tracker),
            expected_version=1,
            title="Off",
            kind="html",
            source="<p>Off</p>",
            description="Off",
            message="Off",
            channel="web",
            keeps_data=False,
        )
        comment = await add_comment(
            g, "share:" + grant["id"], version=2, text="Still reviewable"
        )
        assert comment["text"] == "Still reviewable"
        with pytest.raises(DataRefused) as refused:
            await operate(g, share=grant["id"], version=2, op="get", key="entry")
        assert refused.value.code == "not_found"
    with pytest.raises(ShareRefused) as refused:
        async with app_role():
            await make_share(
                a, "team", str(tracker), email=guest.email, level="contribute"
            )
    assert refused.value.code == "share_data"


async def test_test_account_reset_clears_lost_access_storage(
    shared_world, tracker, seed
):
    """Reset removes private values and consents even outside the account's spaces."""
    from test_artifact_shares import make

    from reef.access import arm
    from reef.artifact_data import consent, operate
    from reef.models import TestAccount

    alice, _, guest, _, _ = shared_world
    grant = await make(alice, tracker, email=guest.email)
    person = caller_for(guest).principal
    await seed.execute("INSERT INTO test_accounts(person_id) VALUES($1)", guest.id)
    async with app_role():
        await consent(person, share=grant["id"], version=1)
        await operate(
            person,
            share=grant["id"],
            version=1,
            op="set",
            key="entry",
            value="Reset me",
        )
        await arm(person)
        await TestAccount.raw("SELECT reef_data_reset()")
    for table in ("artifact_data", "artifact_data_consents", "artifact_data_rates"):
        assert (
            await seed.fetchval(
                "SELECT count(*) FROM " + table + " WHERE person_id=$1", guest.id
            )
            == 0
        )


async def test_space_viewer_all_personal_calls_and_shared_list(
    shared_world, tracker, seed
):
    """A space viewer has all four personal calls and read-only shared listing."""
    from reef.artifact_data import consent, operate

    _, bob, _, team, _ = shared_world
    await seed.execute(
        "UPDATE memberships SET role='viewer' WHERE person_id=$1 AND space_id=$2",
        bob.id,
        team.id,
    )
    person = caller_for(bob).principal
    async with app_role():
        await consent(person, artifact=tracker, version=1)
        args = {"artifact": tracker, "version": 1, "key": "entry"}
        await operate(person, op="set", value="Private", **args)
        assert (await operate(person, op="get", **args))["value"] == "Private"
        assert (await operate(person, op="list", **args))["keys"] == ["entry"]
        assert (await operate(person, op="delete", **args))["deleted"]
        assert (await operate(person, op="list", shared=True, **args))["keys"] == []


async def test_storage_helpers_are_closed_and_fixed_path(seed, probe):
    """Raw scope metadata is private and public operations use the trusted search path."""
    from asyncpg import InsufficientPrivilegeError

    with pytest.raises(InsufficientPrivilegeError):
        await probe.fetch("SELECT * FROM reef_data_access(NULL,NULL,NULL)")
    rows = await seed.fetch(
        "SELECT oid,proname,prosecdef,proconfig,pg_get_userbyid(proowner) AS owner FROM pg_proc WHERE proname LIKE 'reef_data_%' OR proname='reef_link_data'"
    )
    assert len(rows) == 8
    for row in rows:
        assert row["prosecdef"] and row["owner"] == "reef_authz"
        assert row["proconfig"] == ["search_path=pg_catalog, pg_temp"]
        assert not await seed.fetchval(
            "SELECT EXISTS(SELECT 1 FROM pg_proc,LATERAL aclexplode(proacl) a WHERE oid=$1 AND grantee=0 AND privilege_type='EXECUTE')",
            row["oid"],
        )


async def test_waiting_data_call_rechecks_replaced_version(shared_world, tracker, seed):
    """A blocked data write checks the version after acquiring the artifact lock."""
    import asyncio
    import json

    import asyncpg
    from conftest import probe_dsn, wait_for_a_lock

    person = shared_world[0]
    writer = await asyncpg.connect(probe_dsn())
    pending = None
    try:
        async with writer.transaction():
            await writer.execute(
                "SELECT set_config('app.person_id',$1,true)", str(person.id)
            )
            async with seed.transaction():
                await seed.execute(
                    "SELECT id FROM artifacts WHERE id=$1 FOR UPDATE", tracker
                )
                pending = asyncio.create_task(
                    writer.fetchval(
                        "SELECT reef_data_operation($1,NULL,1,'set','entry','old version',NULL,false)",
                        tracker,
                    )
                )
                await wait_for_a_lock(seed)
                await seed.execute(
                    "INSERT INTO artifact_versions(id,artifact_id,number,title,description,source,message,author_id,keeps_data) SELECT gen_random_uuid(),artifact_id,2,title,description,source,'Replaced',author_id,keeps_data FROM artifact_versions WHERE artifact_id=$1 AND number=1",
                    tracker,
                )
                await seed.execute(
                    "UPDATE artifacts SET version=2 WHERE id=$1", tracker
                )
            result = json.loads(await pending)
            assert result == {"error": "version_conflict"}
        assert (
            await seed.fetchval(
                "SELECT count(*) FROM artifact_data WHERE artifact_id=$1", tracker
            )
            == 0
        )
    finally:
        if pending and not pending.done():
            pending.cancel()
        await writer.close()


async def test_full_export_keeps_buckets_and_ordinary_engram_links(
    shared_world, tracker
):
    """The portable archive includes data without changing ordinary link metadata."""
    import json
    from io import BytesIO
    from zipfile import ZipFile

    from reef.artifact_data import operate
    from reef.engrams import save_engram
    from reef.export import build_full_dump

    person = caller_for(shared_world[0]).principal
    async with app_role():
        await save_engram(person, "team", "one.md", "First", message="Kept")
        await save_engram(person, "team", "two.md", "See [[one.md]]", message="Kept")
        await operate(
            person, artifact=tracker, version=1, op="set", key="entry", value="Portable"
        )
        archive = await build_full_dump(person)
    with ZipFile(BytesIO(archive)) as files:
        assert (
            json.loads(files.read("data/artifact-data.json"))[0]["value"] == "Portable"
        )
        assert json.loads(files.read("data/links.json"))


async def test_scoped_export_includes_personal_values_of_that_space(
    shared_world, tracker
):
    """Choosing a space for export still includes the caller's own bucket there."""
    import json

    from reef.artifact_data import operate
    from reef.export import build_json_export

    person = caller_for(shared_world[0]).principal
    async with app_role():
        await operate(
            person, artifact=tracker, version=1, op="set", key="entry", value="Scoped"
        )
        data = json.loads(await build_json_export(person, alias="team"))
    assert [row["value"] for row in data["artifact_data"]] == ["Scoped"]


async def test_shared_method_replacements_preserve_data_and_cannot_toggle_it(
    shared_world, tracker
):
    """Both assistant edit methods keep the version flag and reject switching it."""
    from test_artifact_shares import make

    from reef.artifact_data import metadata
    from reef.methods import MethodError
    from reef.methods.artifact_sharing import correct_shared
    from reef.methods.artifacts import keep_artifact
    from reef.shares import read_shared

    alice, _, guest, _, _ = shared_world
    grant = await make(alice, tracker, email=guest.email, level="edit")
    caller = caller_for(guest)
    ref = "share:" + grant["id"]
    async with app_role():
        await correct_shared(caller, ref, "tracker", "corrected", 1)
        assert (await read_shared(caller.principal, grant["id"]))["keeps_data"] is True
        await keep_artifact(
            caller,
            "Replace",
            None,
            "Tracker",
            "html",
            "<p>Replaced</p>",
            "Tracker",
            artifact=ref,
            expected_version=2,
        )
        assert (await read_shared(caller.principal, grant["id"]))["keeps_data"] is True
        assert (await metadata(caller.principal, share=grant["id"]))["consent"] == "own"
        with pytest.raises(MethodError) as refused:
            await keep_artifact(
                caller,
                "Disable",
                None,
                "Tracker",
                "html",
                "<p>Replaced</p>",
                "Tracker",
                artifact=ref,
                expected_version=3,
                keeps_data=False,
            )
        assert refused.value.code == "artifact_data_shared"
        assert (await read_shared(caller.principal, grant["id"]))["version"] == 3


@pytest.mark.parametrize("ending", ["stop", "expire", "block", "leave"])
async def test_public_data_closes_with_the_live_grant(
    shared_world, tracker, seed, ending
):
    """A held token loses saved data immediately with every kind of grant ending."""
    from test_artifact_shares import make

    from reef.artifact_data import DataRefused, link_data

    alice, _, _, team, _ = shared_world
    grant = await make(alice, tracker, shows_data=True)
    async with app_role():
        assert await link_data(grant["token"], 1) == {"items": {}}
    from uuid import UUID

    if ending == "stop":
        await seed.execute(
            "UPDATE artifact_shares SET stopped_at=now() WHERE id=$1", UUID(grant["id"])
        )
    elif ending == "expire":
        await seed.execute(
            "UPDATE artifact_shares SET expires_at=now()-interval '1 second' WHERE id=$1",
            UUID(grant["id"]),
        )
    elif ending == "block":
        await seed.execute(
            "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", tracker
        )
    else:
        await seed.execute(
            "DELETE FROM memberships WHERE person_id=$1 AND space_id=$2",
            alice.id,
            team.id,
        )
    async with app_role():
        with pytest.raises(DataRefused) as refused:
            await link_data(grant["token"], 1)
        assert refused.value.code == "not_found"
