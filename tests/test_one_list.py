"""The one list: engrams, files and artifacts together, as `GET /api/items` gives them."""

import pytest
from conftest import _login, caller_for, save_as, store_as
from test_folders import HEADERS, create

from reef.access import arm
from reef.db import transaction_scope
from reef.methods.artifacts import keep_artifact
from reef.models import FilePage


async def engram(person, path: str, body: str = "x", space: str = "team", **more):
    """Save an engram.

    :param person: who saves it
    :param path: its path
    :param body: its text
    :param space: the person's name for the space
    :param more: ``title`` and ``tags``
    :returns: the engram
    """
    return await save_as(caller_for(person), space, path, body, **more)


async def file(person, name: str, description: str = "", space: str = "team"):
    """Store a file.

    :param person: who stores it
    :param name: its name
    :param description: what it is
    :param space: the person's name for the space
    :returns: the file
    """
    return await store_as(
        caller_for(person), space, name, name.encode(), "text/plain", description or "-"
    )


async def artifact(person, title: str, description: str = "-", space: str = "team"):
    """Keep an artifact.

    :param person: who keeps it
    :param title: its title
    :param description: what it is
    :param space: the person's name for the space
    :returns: its id
    """
    kept = await keep_artifact(
        caller_for(person),
        "",
        space,
        kind="html",
        title=title,
        description=description,
        source="<p>one</p>",
    )
    return kept["artifact"]


def name_of(item: dict) -> str:
    """Return what a reader calls one item of an answer.

    :param item: the item
    :returns: its title or its file name
    """
    thing = item[item["kind"]]
    return thing["filename"] if item["kind"] == "file" else thing["title"]


async def listed(api, **params) -> dict:
    """Ask for the list.

    :param api: the web client, signed in
    :param params: the query parameters
    :returns: the answer
    """
    answer = await api.get("/api/items", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


async def names(api, **params) -> list[str]:
    """Ask for the list and keep the names, in order.

    :param api: the web client, signed in
    :param params: the query parameters
    :returns: the names
    """
    return [name_of(item) for item in (await listed(api, **params))["items"]]


async def test_all_kinds_come_in_one_list_newest_first(api, world):
    """Each carries what its row needs, and the counts are of the whole list."""
    alice, _, _ = world
    await engram(alice, "tram.md", "Line 1 goes north.", title="Trams", tags=["city"])
    stored = await file(alice, "times.txt", "The times")
    kept = await artifact(alice, "Chart", "A chart")
    _login(api, alice)
    found = await listed(api)
    assert [name_of(item) for item in found["items"]] == ["Chart", "times.txt", "Trams"]
    assert found["total"] == 3
    assert found["kind_counts"] == {"engram": 1, "file": 1, "artifact": 1}
    chart, times, trams = found["items"]
    assert chart["artifact"]["artifact"] == kept
    assert chart["artifact"]["artifact_kind"] == "html"
    assert times["file"]["key"] == stored.object_key
    assert times["file"]["kind"] == "text"
    trams["engram"].pop("updated")
    assert trams == {
        "kind": "engram",
        "match": None,
        "page": None,
        "engram": {
            "space": "team",
            "path": "tram.md",
            "folder": None,
            "title": "Trams",
            "description": "Line 1 goes north.",
            "tags": ["city"],
        },
    }


async def test_a_person_sees_their_spaces_and_nobody_elses(api, world):
    """Of every kind, also when searching."""
    alice, bob, _ = world
    for person, name in ((alice, "Alice"), (bob, "Bob")):
        await engram(person, "own.md", "secret", "personal", title=f"{name} engram")
        await file(person, f"{name} file.txt", "secret", "personal")
        await artifact(person, f"{name} chart", "secret", "personal")
    _login(api, alice)
    for params in ({}, {"q": "secret"}, {"space": "personal"}):
        assert sorted(await names(api, **params)) == [
            "Alice chart",
            "Alice engram",
            "Alice file.txt",
        ]
    assert (await listed(api, space="nobody-has-this"))["total"] == 0


async def test_signed_out_is_refused(api):
    """The list needs a session."""
    assert (await api.get("/api/items")).status_code == 401


async def test_the_kind_narrows_the_list_and_not_its_counts(api, world):
    """So the page can say how many there are of each other kind."""
    alice, _, _ = world
    await engram(alice, "a.md", title="A")
    await file(alice, "b.txt")
    _login(api, alice)
    found = await listed(api, kind="file")
    assert [name_of(item) for item in found["items"]] == ["b.txt"]
    assert found["total"] == 1
    assert found["kind_counts"] == {"engram": 1, "file": 1, "artifact": 0}


async def test_pages_do_not_overlap(api, world):
    """Together they are the whole list, in its order."""
    alice, _, _ = world
    for number in range(5):
        await engram(alice, f"{number}.md", title=f"E{number}")
    _login(api, alice)
    first, second = await listed(api, limit=3), await listed(api, limit=3, offset=3)
    assert first["total"] == second["total"] == 5
    assert [name_of(item) for item in first["items"] + second["items"]] == [
        "E4",
        "E3",
        "E2",
        "E1",
        "E0",
    ]


@pytest.mark.parametrize(
    "wrong",
    [
        {"limit": "many"},
        {"limit": "0"},
        {"offset": "-1"},
        {"kind": "page"},
        {"sort": "random"},
        {"folder": "house"},
    ],
)
async def test_what_it_cannot_read_is_refused(api, world, wrong):
    """A bad request, never a crash."""
    _login(api, world[0])
    assert (await api.get("/api/items", params=wrong)).status_code == 400


async def test_names_sort_whatever_their_capitals(api, world):
    """An engram without a title goes by its path."""
    alice, _, _ = world
    await engram(alice, "z.md", title="bravo")
    await file(alice, "/tmp/Alpha.txt")
    await artifact(alice, "Charlie")
    _login(api, alice)
    assert await names(api, sort="name") == ["Alpha.txt", "bravo", "Charlie"]
    assert await names(api, sort="oldest") == ["bravo", "Alpha.txt", "Charlie"]


async def test_the_best_match_comes_first_whatever_the_kind(api, world):
    """Name, then tag, then description, then path, then text."""
    alice, _, _ = world
    read = await file(alice, "scan.txt", "A letter")
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        for number, text in ((1, "Nothing."), (2, "The boiler was serviced.")):
            await FilePage(
                attachment_id=read.id, number=number, text=text, reader="plain"
            ).save()
    await artifact(alice, "Energy use", "What the boiler burns")
    await engram(alice, "tagged.md", "Call them.", title="Installer", tags=["boiler"])
    await engram(alice, "named.md", "Every October.", title="Boiler service")
    await engram(alice, "boiler/costs.md", "Per year.", title="Costs")
    await engram(alice, "other.md", "The roof.", title="Roof")
    await file(alice, "boiler-manual.txt", "From the shop")
    _login(api, alice)
    found = (await listed(api, q="boiler"))["items"]
    assert [(name_of(item), item["match"], item["page"]) for item in found[:2]] in (
        [("boiler-manual.txt", "name", None), ("Boiler service", "name", None)],
        [("Boiler service", "name", None), ("boiler-manual.txt", "name", None)],
    )
    assert [(name_of(item), item["match"], item["page"]) for item in found[2:]] == [
        ("Installer", "tag", None),
        ("Energy use", "description", None),
        ("Costs", "path", None),
        ("scan.txt", "text", 2),
    ]


async def test_every_word_must_be_found_in_any_order(api, world):
    """Also when one is in the name and another in the text."""
    alice, _, _ = world
    await engram(alice, "a.md", "Serviced in October.", title="Boiler")
    await engram(alice, "b.md", "Bought in May.", title="Boiler shop")
    _login(api, alice)
    assert await names(api, q="october boiler") == ["Boiler"]
    assert await names(api, q="october dishwasher") == []


async def test_a_file_is_found_by_its_name_and_a_page_together(api, world):
    """As an engram is by its title and body, and a word to leave out counts too."""
    alice, _, _ = world
    read = await file(alice, "boiler-manual.txt", "From the shop")
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        for number, text in ((1, "For the kitchen."), (2, "Serviced in October.")):
            await FilePage(
                attachment_id=read.id, number=number, text=text, reader="plain"
            ).save()
    _login(api, alice)
    [found] = (await listed(api, q="boiler october"))["items"]
    assert (found["match"], found["page"]) == ("text", 2)
    assert await names(api, q="boiler november") == []
    assert await names(api, q="october -kitchen") == ["boiler-manual.txt"]
    assert await names(api, q="october -manual") == []


async def test_part_of_a_word_is_enough_in_a_name(api, world):
    """Somebody who is still typing sees the list narrow, and signs are literal."""
    alice, _, _ = world
    await engram(alice, "insurance/car.md", title="Verzekeringspolis")
    await file(alice, "roof_100%.txt")
    await artifact(alice, "Packing list")
    _login(api, alice)
    assert await names(api, q="zekerings") == ["Verzekeringspolis"]
    assert await names(api, q="list pack") == ["Packing list"]
    assert await names(api, q="f_1") == ["roof_100%.txt"]
    assert await names(api, q="%") == ["roof_100%.txt"]
    # The path of an engram counts too: a person may only remember that.
    assert await names(api, q="insurance/c") == ["Verzekeringspolis"]


async def test_the_path_a_file_came_from_is_not_its_name(api, world):
    """Only the name a reader sees is searched."""
    alice, _, _ = world
    await file(alice, "Screenshots/2026/fuse box.txt")
    _login(api, alice)
    assert await names(api, q="screenshots") == []
    assert await names(api, q="box fuse") == ["fuse box.txt"]


async def test_a_phrase_and_a_word_left_out(api, world):
    """As the assistant's search reads them."""
    alice, _, _ = world
    await engram(alice, "a.md", "The state of the art.", title="Art")
    await engram(alice, "b.md", "The art of the state.", title="Art office")
    _login(api, alice)
    assert await names(api, q='"state of the art"') == ["Art"]
    assert await names(api, q="art -office") == ["Art"]


async def test_a_tag_finds_exactly_what_has_it(api, world):
    """Of all kinds, and words choose among them."""
    alice, _, _ = world
    await engram(alice, "a.md", "About insurance.", title="Not tagged")
    await engram(alice, "b.md", title="Policy", tags=["insurance"])
    stored = await file(alice, "scan.txt")
    kept = await artifact(alice, "Chart")
    _login(api, alice)
    things = [f"team/file/{stored.object_key}", f"team/artifact/{kept}"]
    await api.post(
        "/api/tags", headers=HEADERS, json={"refs": things, "add": ["insurance"]}
    )
    assert await names(api, q="#insurance") == ["Chart", "scan.txt", "Policy"]
    assert await names(api, q="#insurance scan") == ["scan.txt"]
    assert await names(api, q="#insurance bicycle") == []


async def test_a_folder_holds_what_is_below_it_too(api, world):
    """Subfolders count, and Unsorted includes every kind."""
    alice, _, _ = world
    _login(api, alice)
    top = await create(api, "House", "team")
    below = await create(api, "Contracts", "team", parent=top["id"])
    await engram(alice, "a.md", title="A")
    stored = await file(alice, "lease.txt")
    kept = await artifact(alice, "Costs")
    await file(alice, "loose.txt")
    for what, body in (
        ("files", {"keys": [stored.object_key], "folder_id": below["id"]}),
        ("artifacts", {"artifacts": [kept], "folder_id": top["id"]}),
    ):
        await api.post(f"/api/{what}/move", headers=HEADERS, json=body)
    found = await listed(api, folder=str(top["id"]))
    assert {name_of(item) for item in found["items"]} == {"lease.txt", "Costs"}
    assert found["kind_counts"] == {"engram": 0, "file": 1, "artifact": 1}
    assert await names(api, folder=str(below["id"])) == ["lease.txt"]
    assert set(await names(api, folder="unsorted")) == {"loose.txt", "A"}
    assert await names(api, folder=str(stored.id)) == []


async def test_reefs_own_engrams_only_show_in_a_search(api, world):
    """They steer the assistant; nobody comes to a space to see them."""
    alice, _, _ = world
    await engram(
        alice,
        "meta/persona.md",
        "Be brief.",
        "personal",
        title="Persona",
        allow_protected=True,
    )
    _login(api, alice)
    assert (await listed(api))["total"] == 0
    assert await names(api, q="persona") == ["Persona"]


async def test_the_sidebar_learns_how_many_people_are_in_a_space(api, world):
    """With the index, so it needs no request of its own."""
    _login(api, world[0])
    spaces = (await api.get("/api/index")).json()["spaces"]
    assert {item["alias"]: item["people"] for item in spaces} == {
        "personal": 1,
        "team": 2,
    }
