"""The website's artifact routes: list, history, going back and deleting."""

from uuid import uuid4

from conftest import _login, caller_for, save_as

from reef.methods.artifacts import keep_artifact
from reef.methods.maintain import correct

CSRF = {"X-Rif-Csrf": "1"}


async def keep(person, space: str = "team", title: str = "Chart", **more) -> str:
    """Keep an artifact as an assistant would.

    :param person: whose assistant
    :param space: the person's name for the space
    :param title: its title
    :param more: further arguments of ``keep_artifact``
    :returns: the artifact's id
    """
    kept = await keep_artifact(
        caller_for(person),
        "keep it",
        space,
        title,
        "svg",
        "<svg>one</svg>",
        "Spending",
        **more,
    )
    return kept["artifact"]


async def change(person, artifact: str) -> None:
    """Change one word, which adds version 2.

    :param person: whose assistant
    :param artifact: the artifact's id
    """
    await correct(
        caller_for(person),
        "change",
        "team",
        None,
        "one",
        "two",
        "One became two",
        artifact=artifact,
    )


async def test_the_list_holds_what_a_person_may_read_newest_first(api, world, graph):
    """All their spaces, never another person's, and no source."""
    alice, bob, _ = world
    carol = await graph.person("carol@x.com", "Carol")
    await keep(alice, "personal", "Private")
    first, second = await keep(alice, title="First"), await keep(alice, title="Second")
    await change(alice, first)
    assert (await api.get("/api/artifacts")).status_code == 401
    _login(api, bob)
    found = (await api.get("/api/artifacts")).json()["artifacts"]
    assert [item["artifact"] for item in found] == [first, second]
    updated = found[0].pop("updated_at")
    assert updated and found[0] == {
        "space": "team",
        "artifact": first,
        "artifact_kind": "svg",
        "title": "First",
        "description": "Spending",
        "version": 2,
        "tags": [],
        "folder": None,
    }
    _login(api, carol)
    assert (await api.get("/api/artifacts")).json() == {"artifacts": []}


async def test_history_names_each_version_newest_first(api, world, graph):
    """Who, when and why; an outsider gets the answer for a missing one."""
    alice, bob, _ = world
    carol = await graph.person("carol@x.com", "Carol")
    artifact = await keep(alice)
    await change(bob, artifact)
    address = f"/api/artifacts/team/{artifact}/versions"
    _login(api, alice)
    found = (await api.get(address)).json()["versions"]
    assert [(v["number"], v["message"], v["author"]) for v in found] == [
        (2, "One became two", "Bob"),
        (1, "Kept", "Alice"),
    ]
    assert all(v["created_at"] and "source" not in v for v in found)
    missing = await api.get(f"/api/artifacts/team/{uuid4()}/versions")
    _login(api, carol)
    refused = await api.get(address)
    assert (missing.status_code, refused.status_code) == (404, 404)
    assert missing.json() == refused.json()


async def test_going_back_adds_a_version(api, world, graph):
    """The old source returns as a new version; an outsider learns nothing."""
    alice, _, _ = world
    carol = await graph.person("carol@x.com", "Carol")
    artifact = await keep(alice)
    await change(alice, artifact)
    address = f"/api/artifacts/team/{artifact}"
    _login(api, alice)
    assert (
        await api.post(f"{address}/restore", json={"version": 1})
    ).status_code == 403
    done = await api.post(f"{address}/restore", json={"version": 1}, headers=CSRF)
    assert (done.status_code, done.json()["version"]) == (200, 3)
    assert (await api.get(address)).json()["source"] == "<svg>one</svg>"
    for wrong in ({"version": 9}, {"version": "1"}, {}):
        bad = await api.post(f"{address}/restore", json=wrong, headers=CSRF)
        assert bad.status_code == 400
    gone = await api.post(
        f"/api/artifacts/team/{uuid4()}/restore", json={"version": 1}, headers=CSRF
    )
    _login(api, carol)
    refused = await api.post(f"{address}/restore", json={"version": 1}, headers=CSRF)
    assert (gone.status_code, refused.status_code) == (404, 404)
    assert gone.json() == refused.json()


async def test_a_refusal_speaks_to_the_person(api, world):
    """The words an assistant gets would make no sense on the website."""
    alice, _, _ = world
    artifact = await keep(alice)
    await change(alice, artifact)
    _login(api, alice)
    same = await api.post(
        f"/api/artifacts/team/{artifact}/restore", json={"version": 2}, headers=CSRF
    )
    assert same.status_code == 400
    assert same.json()["detail"] == "This is already the current version."


async def test_deleting_removes_it(api, world, graph):
    """It needs the CSRF header; an outsider cannot, and it is gone after."""
    alice, _, _ = world
    carol = await graph.person("carol@x.com", "Carol")
    artifact = await keep(alice)
    address = f"/api/artifacts/team/{artifact}"
    _login(api, carol)
    assert (await api.delete(address, headers=CSRF)).status_code == 404
    _login(api, alice)
    assert (await api.delete(address)).status_code == 403
    assert (await api.delete(address, headers=CSRF)).status_code == 200
    assert (await api.get(address)).status_code == 404
    assert (await api.delete(address, headers=CSRF)).status_code == 404


async def test_a_viewer_reads_and_cannot_write(api, world, graph):
    """A viewer sees list and history; going back and deleting are refused."""
    alice, bob, team = world
    await graph.set_role(bob, team, "viewer")
    artifact = await keep(alice)
    await change(alice, artifact)
    address = f"/api/artifacts/team/{artifact}"
    _login(api, bob)
    assert len((await api.get("/api/artifacts")).json()["artifacts"]) == 1
    assert (await api.get(f"{address}/versions")).status_code == 200
    back = await api.post(f"{address}/restore", json={"version": 1}, headers=CSRF)
    assert (back.status_code, back.json()["error"]) == (403, "read_only")
    assert back.json()["detail"] == "You can read this space, but not change it."
    assert (await api.delete(address, headers=CSRF)).status_code == 403


async def test_an_engram_names_the_artifacts_made_from_it(api, world):
    """The engram's page can list them."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "Rent is 900", title="A")
    artifact = await keep(alice, based_on=[{"engram": "a.md"}])
    _login(api, alice)
    found = (await api.get("/api/engrams/team/a.md")).json()
    assert found["artifacts"] == [
        {"title": "Chart", "artifact": artifact, "ref": f"team/artifact/{artifact}"}
    ]
