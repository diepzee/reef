"""The file library: what `GET /api/files` lists, and for whom."""

from conftest import Store, _login, caller_for, save_as

from reef.attachments import add_attachment


async def _store(person, space: str, name: str, description: str, **more):
    """Store one made-up file for a person.

    :param person: who stores it
    :param space: their name for the space
    :param name: the file name
    :param description: the description to find it by
    :param more: further arguments for ``add_attachment``
    :returns: the stored file
    """
    return await add_attachment(
        caller_for(person).principal,
        space,
        name.encode(),
        "text/plain",
        filename=name,
        description=description,
        store=Store(),
        **more,
    )


def _names(answer) -> list[str]:
    """Return the file names of a library answer, in order."""
    return [file["filename"] for file in answer.json()["files"]]


async def test_a_person_sees_their_spaces_and_nobody_elses(api, world):
    """Personal files stay personal; a shared space's files reach its members."""
    alice, bob, _ = world
    await _store(alice, "personal", "alice-own.txt", "Alice's own notes")
    await _store(alice, "team", "team-plan.txt", "The team plan")
    await _store(bob, "personal", "bob-own.txt", "Bob's own notes")

    _login(api, alice)
    hers = await api.get("/api/files")
    assert sorted(_names(hers)) == ["alice-own.txt", "team-plan.txt"]
    assert hers.json()["total"] == 2
    assert hers.json()["spaces"] == ["personal", "team"]

    _login(api, bob)
    assert sorted(_names(await api.get("/api/files"))) == [
        "bob-own.txt",
        "team-plan.txt",
    ]
    # Bob's "personal" is his own space, never Alice's.
    assert _names(await api.get("/api/files?space=personal")) == ["bob-own.txt"]


async def test_search_filter_and_paging(api, world):
    """Words match name or description literally; pages do not overlap."""
    alice, _bob, _ = world
    await _store(alice, "personal", "roof_100%.txt", "Quote for the roof")
    await _store(alice, "personal", "garden.txt", "Planting plan, 100 bulbs")
    await _store(alice, "team", "minutes.txt", "Minutes of the ROOF meeting")
    _login(api, alice)

    assert sorted(_names(await api.get("/api/files?q=roof"))) == [
        "minutes.txt",
        "roof_100%.txt",
    ]
    # A percent sign and an underscore are searched for as typed.
    assert _names(await api.get("/api/files", params={"q": "_100%"})) == [
        "roof_100%.txt"
    ]
    assert _names(await api.get("/api/files?q=roof&space=team")) == ["minutes.txt"]
    assert _names(await api.get("/api/files?space=nobody-has-this")) == []

    first = await api.get("/api/files?limit=2")
    second = await api.get("/api/files?limit=2&offset=2")
    assert first.json()["total"] == second.json()["total"] == 3
    assert len(_names(first)) == 2 and len(_names(second)) == 1
    assert not set(_names(first)) & set(_names(second))
    assert (await api.get("/api/files?limit=many")).status_code == 400


async def test_a_file_carries_its_engram_and_its_facts(api, world):
    """A file stored with an engram names it; nothing of the content is sent."""
    alice, _bob, _ = world
    await save_as(caller_for(alice), "team", "contracts/lease.md", "# Lease\n\nNotes.")
    await _store(
        alice, "team", "lease.txt", "The signed lease", engram_path="contracts/lease.md"
    )
    _login(api, alice)
    (file,) = (await api.get("/api/files")).json()["files"]
    assert file["engram"] == {"path": "contracts/lease.md", "title": "contracts/lease"}
    assert (file["space"], file["mime"], file["size"]) == ("team", "text/plain", 9)
    assert file["dropped"] is False
    assert set(file) == {
        "space", "key", "filename", "mime", "size", "description", "added",
        "text_status", "pages", "engram", "dropped",
    }  # fmt: skip


async def test_signed_out_is_refused(api):
    """The library needs a session."""
    assert (await api.get("/api/files")).status_code == 401


async def test_a_number_the_database_cannot_take_is_refused(api, world):
    """An absurd or malformed page position is a bad request, not a crash."""
    alice, _bob, _ = world
    _login(api, alice)
    for offset in ("99999999999999999999", "-1", "ten"):
        response = await api.get("/api/files", params={"offset": offset})
        assert response.status_code == 400, offset
