"""The files and artifacts in the graph, as `GET /api/graph` gives them."""

from conftest import _login, caller_for
from test_one_list import artifact, engram, file

from reef.access import arm
from reef.attachments import S3ObjectStore
from reef.db import transaction_scope
from reef.methods import find
from reef.methods.artifacts import keep_artifact
from reef.models import Attachment


async def graph(api) -> dict:
    """Ask for the graph.

    :param api: the web client, signed in
    :returns: the answer
    """
    answer = await api.get("/api/graph")
    assert answer.status_code == 200, answer.text
    return answer.json()


async def made_from(person, title: str, *paths: str, **more):
    """Keep an artifact that names engrams as its sources.

    :param person: who keeps it
    :param title: its title
    :param paths: the engrams in "team" it was made from
    :param more: other arguments of the tool
    :returns: its id
    """
    kept = await keep_artifact(
        caller_for(person),
        "",
        "team",
        kind="html",
        title=title,
        description="-",
        source=f"<p>{title}</p>",
        based_on=[{"engram": path} for path in paths],
        **more,
    )
    return kept["artifact"]


async def attach(person, stored, saved) -> None:
    """Say that a file belongs to an engram.

    :param person: whose file it is
    :param stored: the file
    :param saved: the engram
    """
    async with transaction_scope():
        await arm(caller_for(person).principal)
        await Attachment.update({Attachment.engram_id: saved.id}).where(
            Attachment.id == stored.id
        )


async def test_an_artifact_is_linked_to_the_engrams_it_was_made_from(api, world):
    """And says so, so that the line can differ from a link in a text."""
    alice, _, _ = world
    await engram(alice, "boiler.md")
    await engram(alice, "energy.md")
    kept = await made_from(alice, "Use", "energy.md", "boiler.md")
    _login(api, alice)
    assert (await graph(api))["artifacts"] == [
        {
            "space": "team",
            "artifact": kept,
            "title": "Use",
            "description": "-",
            "tags": [],
            "links": [
                {"path": "boiler.md", "how": "made"},
                {"path": "energy.md", "how": "made"},
            ],
        }
    ]


async def test_only_the_sources_of_the_latest_version_count(api, world):
    """An older version was made from something else."""
    alice, _, _ = world
    await engram(alice, "old.md")
    await engram(alice, "new.md")
    kept = await made_from(alice, "Use", "old.md")
    await made_from(alice, "Use", "new.md", artifact=kept, expected_version=1)
    _login(api, alice)
    (found,) = (await graph(api))["artifacts"]
    assert found["links"] == [{"path": "new.md", "how": "made"}]


async def test_a_file_is_linked_to_the_engram_it_is_attached_to(api, world):
    """With what the website needs to name and open it."""
    alice, _, _ = world
    saved = await engram(alice, "boiler.md")
    stored = await file(alice, "warranty.txt", "Until 2029")
    await attach(alice, stored, saved)
    _login(api, alice)
    assert (await graph(api))["files"] == [
        {
            "space": "team",
            "key": stored.object_key,
            "filename": "warranty.txt",
            "mime": "text/plain",
            "description": "Until 2029",
            "tags": [],
            "links": [{"path": "boiler.md", "how": "made"}],
        }
    ]


async def test_a_link_in_a_text_counts_and_goes_before_the_other(api, world):
    """Each engram counts once, however often its text names the thing."""
    alice, _, _ = world
    await engram(alice, "energy.md")
    stored = await file(alice, "contract.txt")
    kept = await made_from(alice, "Use", "energy.md")
    await engram(
        alice,
        "home.md",
        f"See [the contract]({stored.object_key}), [again]({stored.object_key}) "
        f"and [the chart](artifact/{kept}).",
    )
    await engram(alice, "energy.md", f"[Chart](artifact/{kept})", expected_version=1)
    _login(api, alice)
    found = await graph(api)
    assert found["files"][0]["links"] == [{"path": "home.md", "how": "text"}]
    assert found["artifacts"][0]["links"] == [
        {"path": "energy.md", "how": "text"},
        {"path": "home.md", "how": "text"},
    ]


async def test_what_has_no_connection_is_only_counted(api, world):
    """A link from another space, or to something that is gone, is none."""
    alice, _, _ = world
    stored = await file(alice, "loose.txt")
    kept = await artifact(alice, "Loose")
    await engram(
        alice,
        "elsewhere.md",
        f"[a]({stored.object_key}) [b](artifact/{kept})",
        space="personal",
    )
    await engram(alice, "gone.md", "[c](attachments/gone) [d](artifact/gone)")
    _login(api, alice)
    found = await graph(api)
    assert found["files"] == found["artifacts"] == []
    assert found["loose"] == 2


async def test_nobody_sees_what_is_in_a_space_they_are_not_in(api, world):
    """Not the thing, not its link, and not in the count."""
    alice, bob, _ = world
    await engram(alice, "own.md", space="personal")
    stored = await file(alice, "own.txt", space="personal")
    await engram(alice, "links.md", f"[a]({stored.object_key})", space="personal")
    await file(alice, "loose.txt", space="personal")
    _login(api, bob)
    found = await graph(api)
    assert found["files"] == found["artifacts"] == []
    assert found["loose"] == 0


async def test_it_names_what_the_reader_used_lately(api, world, monkeypatch):
    """Of all kinds, by the names the website uses, and only their own use."""

    async def signed_url(self, key: str, expires_in: int, **more) -> str:
        """Give a made-up address, without a real object store."""
        return f"https://files.test/{key}"

    monkeypatch.setattr(S3ObjectStore, "__init__", lambda self: None)
    monkeypatch.setattr(S3ObjectStore, "signed_url", signed_url)
    alice, bob, _ = world
    await engram(alice, "boiler.md")
    stored = await file(bob, "warranty.txt")
    kept = await artifact(alice, "Chart")
    _login(api, alice)
    await api.get("/api/engrams/team/boiler.md")
    await api.get(f"/api/artifacts/team/{kept}")
    used = (await graph(api))["used"]
    assert "team/boiler.md" in used
    assert f"team/artifact/{kept}" in used
    assert all(ref.startswith("team/") for ref in used)
    assert f"team/file/{stored.object_key}" not in used
    await find.open(caller_for(alice), "", [f"team/file/{stored.object_key}"])
    assert f"team/file/{stored.object_key}" in (await graph(api))["used"]
    _login(api, bob)
    # Storing it is using it, and what Alice did is not Bob's.
    assert (await graph(api))["used"] == [f"team/file/{stored.object_key}"]
