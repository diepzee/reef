"""Artifacts in the folders of their space, which files use too."""

# ruff: noqa: F811

import asyncio
import contextvars
import io
import json
import zipfile

import pytest
from asyncpg import ForeignKeyViolationError
from conftest import _login, caller_for, wait_for_a_lock
from test_artifact_methods import keep, read
from test_artifact_shares import (  # noqa: F401
    app_role,
    make,
    read_link,
    read_named,
    shared_world,
)
from test_folders import HEADERS, create, store

from reef import export
from reef.access import alias_map, arm
from reef.db import transaction_scope
from reef.export import build_json_export
from reef.folders import _lock_tree, delete_folder
from reef.methods import MethodError
from reef.methods.artifacts import keep_artifact
from reef.methods.maintain import correct, undo
from reef.models import Artifact, Folder


async def move(api, artifacts: list[str], folder: str | None):
    """Move artifacts through the website's route.

    :param api: authenticated client
    :param artifacts: artifact ids
    :param folder: folder id, or None for Unsorted
    :returns: the response
    """
    return await api.post(
        "/api/artifacts/move",
        headers=HEADERS,
        json={"artifacts": artifacts, "folder_id": folder},
    )


async def listed(api) -> dict[str, dict]:
    """Read the website's list of artifacts.

    :param api: authenticated client
    :returns: each artifact by its id
    """
    found = (await api.get("/api/artifacts")).json()["artifacts"]
    return {item["artifact"]: item for item in found}


async def test_one_folder_holds_files_and_artifacts(api, world):
    """The same folder counts both, and its own totals include subfolders."""
    alice, _, _ = world
    _login(api, alice)
    file = await store(alice, folder="Rome/Tickets")
    kept = await keep(alice, "personal", folder="rome")
    loose = await keep(alice, "personal")
    assert kept["folder"] == "Rome"
    assert "folder" not in loose

    space = (await api.get("/api/folders")).json()["spaces"][0]
    rome, tickets = space["folders"]
    assert (rome["artifact_count"], rome["total_artifact_count"]) == (1, 1)
    assert (rome["file_count"], rome["total_file_count"]) == (0, 1)
    assert tickets["id"] == str(file.folder_id)
    assert (space["total_artifacts"], space["unsorted_artifacts"]) == (2, 1)
    assert (space["total_files"], space["unsorted_files"]) == (1, 0)

    found = await listed(api)
    assert found[kept["artifact"]]["folder"] == {
        "id": rome["id"],
        "name": "Rome",
        "path": "Rome",
    }
    assert found[loose["artifact"]]["folder"] is None


async def test_moving_changes_only_the_folder(api, world):
    """Version, date, address and source stay as they are."""
    alice, _, _ = world
    _login(api, alice)
    kept = await keep(alice, "personal")
    folder = await create(api)
    before = await read(alice, kept["ref"])
    history = f"/api/artifacts/personal/{kept['artifact']}/versions"
    versions = (await api.get(history)).json()

    moved = await move(api, [kept["artifact"]], folder["id"])
    assert moved.status_code == 200, moved.text
    assert moved.json() == {
        "moved": 1,
        "folder": {"id": folder["id"], "name": "House", "path": "House"},
    }
    assert await read(alice, kept["ref"]) == before | {"folder": "House"}
    assert (await api.get(history)).json() == versions

    assert (await move(api, [kept["artifact"]], None)).json()["folder"] is None
    assert await read(alice, kept["ref"]) == before


async def test_deleting_a_folder_keeps_its_artifacts(api, world):
    """What was in it or in a subfolder goes to Unsorted."""
    alice, _, _ = world
    _login(api, alice)
    direct = await keep(alice, "personal", folder="House")
    nested = await keep(alice, "personal", folder="House/Contracts")
    root = (await listed(api))[direct["artifact"]]["folder"]["id"]
    deleted = (await api.delete(f"/api/folders/{root}", headers=HEADERS)).json()
    assert deleted["moved_to_unsorted"] == 0
    assert deleted["artifacts_moved_to_unsorted"] == 2
    found = await listed(api)
    assert found[direct["artifact"]]["folder"] is None
    assert found[nested["artifact"]]["folder"] is None


async def test_a_move_is_all_or_nothing(api, world):
    """A folder of another space, a stranger's or a made-up artifact moves none."""
    alice, bob, _ = world
    _login(api, alice)
    mine = await keep(alice, "personal")
    team = await keep(alice, "team")
    other = await keep(bob, "personal")
    folder = await create(api)
    for wrong, status in (
        (team["artifact"], 400),
        (other["artifact"], 404),
        ("00000000-0000-4000-8000-000000000000", 404),
        ("nonsense", 400),
    ):
        refused = await move(api, [mine["artifact"], wrong], folder["id"])
        assert refused.status_code == status, refused.text
    assert (await move(api, [], folder["id"])).status_code == 400
    assert (await listed(api))[mine["artifact"]]["folder"] is None

    _login(api, bob)
    assert (await move(api, [other["artifact"]], folder["id"])).status_code == 404


async def test_the_database_refuses_a_folder_of_another_space(api, world):
    """The rule holds even for code that forgets to check it."""
    alice, _, _ = world
    _login(api, alice)
    kept = await keep(alice, "personal")
    folder = await create(api, space="team")
    with pytest.raises(ForeignKeyViolationError):
        async with transaction_scope():
            await arm(caller_for(alice).principal)
            await Artifact.update({Artifact.folder_id: folder["id"]}).where(
                Artifact.id == kept["artifact"]
            )


async def test_a_viewer_sees_folders_but_moves_nothing(api, world, graph):
    """The right to write decides, as for files."""
    alice, bob, team = world
    kept = await keep(alice, "team", folder="House")
    await graph.set_role(bob, team, "viewer")
    _login(api, bob)
    assert (await listed(api))[kept["artifact"]]["folder"]["path"] == "House"
    assert (await move(api, [kept["artifact"]], None)).status_code == 403
    with pytest.raises(MethodError) as refused:
        await keep(bob, "team", folder="Garden")
    assert refused.value.code == "read_only"


async def test_later_versions_keep_the_folder_unless_told(world):
    """Leaving it out keeps it, a path moves it and an empty one unsorts it."""
    alice, _, _ = world
    kept = await keep(alice, folder="House")
    ref, artifact = kept["ref"], kept["artifact"]
    caller = caller_for(alice)
    again = await keep(
        alice, artifact=artifact, expected_version=1, source="<p>two</p>"
    )
    assert again["folder"] == "House"
    await correct(
        caller, "fix", "team", None, "two", "three", "typo", artifact=artifact
    )
    await undo(caller, "back", "team", None, artifact=artifact)
    assert (await read(alice, ref))["folder"] == "House"
    moved = await keep(
        alice, artifact=artifact, expected_version=4, folder="Garden/Shed"
    )
    assert moved["folder"] == "Garden/Shed"
    loose = await keep(alice, artifact=artifact, expected_version=5, folder="")
    assert "folder" not in loose
    assert "folder" not in await read(alice, ref)


async def test_a_refused_keep_makes_no_folder(world):
    """A bad path is explained, and a refusal leaves no empty folder behind."""
    alice, _, _ = world
    with pytest.raises(MethodError) as refused:
        await keep(alice, folder="/House")
    assert refused.value.code == "invalid_folder"
    kept = await keep(alice)
    with pytest.raises(MethodError) as refused:
        await keep(alice, artifact=kept["artifact"], expected_version=9, folder="House")
    assert refused.value.code == "version_conflict"
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        assert await Folder.count() == 0


async def test_a_folder_cannot_be_given_with_a_share(world):
    """Who receives a share has no say over the folders of its space."""
    alice, _, _ = world
    with pytest.raises(MethodError) as refused:
        await keep_artifact(
            caller_for(alice),
            "edit",
            None,
            title="Chart",
            kind="html",
            source="<p>x</p>",
            description="A chart",
            artifact="share:00000000-0000-4000-8000-000000000000",
            expected_version=1,
            folder="House",
        )
    assert refused.value.code == "artifact_folder_shared"


async def test_the_exports_name_the_folder(world):
    """The JSON export and the full archive say where everything is."""
    alice, _, _ = world
    await keep(alice, "personal", folder="House/Charts")
    await store(alice, folder="House")
    async with transaction_scope():
        principal = caller_for(alice).principal
        await arm(principal)
        [space] = json.loads(await build_json_export(principal, "personal"))["spaces"]
        assert space["artifacts"][0]["folder"] == "House/Charts"
        assert space["files"][0]["folder"] == "House"
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as archive:
            aliases = await alias_map(principal)
            [entry] = await export._dump_artifacts(principal, aliases, archive)
        assert entry["folder"] == "House/Charts"


async def test_filing_and_deleting_the_folder_at_once_do_not_block_each_other(
    api, world, seed
):
    """Both take the folders first and the artifact after, so one just waits."""
    alice, _, _ = world
    _login(api, alice)
    kept = await keep(alice, "personal", folder="House")
    folder = (await listed(api))[kept["artifact"]]["folder"]["id"]
    async with transaction_scope():
        principal = caller_for(alice).principal
        await arm(principal)
        row = await Folder.objects().where(Folder.id == folder).first()
        await _lock_tree(row.space_id)
        filing = asyncio.create_task(
            keep(
                alice,
                "personal",
                artifact=kept["artifact"],
                expected_version=1,
                folder="House/Charts",
            ),
            # Its own context, so that it opens a transaction of its own.
            context=contextvars.Context(),
        )
        await wait_for_a_lock(seed)
        await delete_folder(principal, row.id)
    assert (await filing)["folder"] == "House/Charts"


async def test_a_share_never_shows_the_folder(shared_world):
    """Neither a link nor a named share says where the artifact is filed."""
    alice, _, guest, _, ids = shared_world
    artifact = str(ids["artifact"])
    await keep(alice, artifact=artifact, expected_version=2, folder="Divorce papers")
    link = await make(alice, artifact)
    named = await make(alice, artifact, email=guest.email, level="edit")
    for seen in (
        await read_link(link["token"]),
        await read_named(guest, named["id"]),
    ):
        assert seen
        assert "Divorce" not in json.dumps(seen, default=str)
        assert "folder" not in json.dumps(seen, default=str)
