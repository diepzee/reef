"""The file library: what `GET /api/files` lists, and for whom."""

from conftest import Store, _login, caller_for, save_as

from reef.access import arm
from reef.attachments import add_attachment
from reef.db import transaction_scope
from reef.models import FilePage


async def _store(
    person,
    space: str,
    name: str,
    description: str,
    *,
    mime: str = "text/plain",
    data: bytes | None = None,
    **more,
):
    """Store one made-up file for a person.

    :param person: who stores it
    :param space: their name for the space
    :param name: the file name
    :param description: the description to find it by
    :param mime: content type, defaulting to ``text/plain``
    :param data: raw bytes, defaulting to the name encoded as UTF-8
    :param more: further arguments for ``add_attachment``
    :returns: the stored file
    """
    payload = data if data is not None else (name or "x").encode()
    return await add_attachment(
        caller_for(person).principal,
        space,
        payload,
        mime,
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
    """Words match name or description; pages do not overlap."""
    alice, _bob, _ = world
    await _store(alice, "personal", "roof_100%.txt", "Quote for the roof")
    await _store(alice, "personal", "garden.txt", "Planting plan, 100 bulbs")
    await _store(alice, "team", "minutes.txt", "Minutes of the ROOF meeting")
    _login(api, alice)

    assert sorted(_names(await api.get("/api/files?q=roof"))) == [
        "minutes.txt",
        "roof_100%.txt",
    ]
    # A percent sign and an underscore are searched for as typed, never as
    # wildcards; the word "100" also finds the description that holds it.
    assert sorted(_names(await api.get("/api/files", params={"q": "_100%"}))) == [
        "garden.txt",
        "roof_100%.txt",
    ]
    assert _names(await api.get("/api/files", params={"q": "f_1"})) == ["roof_100%.txt"]
    assert _names(await api.get("/api/files", params={"q": "%"})) == ["roof_100%.txt"]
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
    assert file["kind"] == "text"
    assert file["folder"] is None
    assert file["dropped"] is False
    assert set(file) == {
        "space", "key", "filename", "kind", "mime", "size", "description", "tags", "added",
        "text_status", "pages", "engram", "folder", "dropped",
            "match", "match_page", "thumbnail",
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


async def test_filenames_never_expose_storage_keys_or_paths(api, world):
    """Empty names stay empty, and Unix/Windows paths reduce to their basename."""
    alice, _bob, _ = world
    unnamed = await _store(
        alice, "personal", "", "Receipt scan", mime="image/png", data=b"png"
    )
    await _store(
        alice,
        "personal",
        "/Users/alice/Documents/Taxes 2025/lease.pdf",
        "Lease PDF",
        mime="application/pdf",
    )
    await _store(
        alice,
        "personal",
        r"C:\Users\alice\Desktop\budget.xlsx",
        "Annual budget",
        mime="application/octet-stream",
    )
    await _store(
        alice,
        "personal",
        "attachments/0123456789abcdef0123456789abcdef-0123456789abcdef",
        "Key passed as filename",
        mime="application/pdf",
    )
    _login(api, alice)

    files = (await api.get("/api/files")).json()["files"]
    by_desc = {entry["description"]: entry for entry in files}

    assert by_desc["Receipt scan"]["filename"] == ""
    assert by_desc["Receipt scan"]["key"] == unnamed.object_key
    assert (
        unnamed.object_key.rsplit("/", 1)[-1] not in by_desc["Receipt scan"]["filename"]
    )
    assert by_desc["Lease PDF"]["filename"] == "lease.pdf"
    assert by_desc["Annual budget"]["filename"] == "budget.xlsx"
    assert by_desc["Key passed as filename"]["filename"] == ""


async def test_kind_filtering_and_facet_counts(api, world):
    """Files are classified by kind, filtered cleanly, and counted per space and kind."""
    alice, bob, _ = world
    await _store(
        alice, "personal", "lease.pdf", "Lease", mime="application/pdf", data=b"a" * 10
    )
    await _store(
        alice,
        "personal",
        "scan.png",
        "Photo",
        mime="image/png",
        data=b"b" * 20,
    )
    await _store(
        alice,
        "personal",
        "budget.xlsx",
        "Budget",
        mime="application/octet-stream",
        data=b"c" * 30,
    )
    await _store(
        alice,
        "team",
        "notes.md",
        "Meeting notes",
        mime="application/octet-stream",
        data=b"d" * 40,
    )
    await _store(
        alice,
        "team",
        "backup.zip",
        "Archive",
        mime="application/zip",
        data=b"e" * 50,
    )
    # Bob's personal PDF must never enter Alice's results or counts.
    await _store(
        bob, "personal", "bob.pdf", "Bob's PDF", mime="application/pdf", data=b"f" * 60
    )

    _login(api, alice)
    all_files = (await api.get("/api/files")).json()
    assert all_files["total"] == 5
    assert all_files["space_counts"] == {"personal": 3, "team": 2}
    assert all_files["kind_counts"] == {
        "pdf": 1,
        "image": 1,
        "document": 1,
        "text": 1,
        "other": 1,
    }

    pdfs = (await api.get("/api/files?kind=pdf")).json()
    assert [f["filename"] for f in pdfs["files"]] == ["lease.pdf"]
    assert pdfs["total"] == 1
    # Space counts reflect the active kind filter so tabs stay accurate.
    assert pdfs["space_counts"] == {"personal": 1, "team": 0}
    # Kind counts stay unnarrowed by kind so the user can switch kinds directly.
    assert pdfs["kind_counts"]["image"] == 1

    team = (await api.get("/api/files?space=team")).json()
    assert team["total"] == 2
    assert team["kind_counts"] == {
        "pdf": 0,
        "image": 0,
        "document": 0,
        "text": 1,
        "other": 1,
    }
    assert team["space_counts"] == {"personal": 3, "team": 2}

    assert (await api.get("/api/files?kind=video")).status_code == 400


async def test_sorting_orders_files_consistently(api, world):
    """Sort supports newest, oldest, name (cleaned, unnamed last), and largest."""
    alice, _bob, _ = world
    await _store(
        alice,
        "personal",
        "/tmp/Zebra.txt",
        "Zebra",
        data=b"x" * 100,
    )
    await _store(
        alice,
        "personal",
        "",
        "Unnamed file",
        data=b"x" * 500,
    )
    await _store(
        alice,
        "personal",
        "alpha.txt",
        "Alpha",
        data=b"x" * 20,
    )
    _login(api, alice)

    by_name = await api.get("/api/files?sort=name")
    assert _names(by_name) == ["alpha.txt", "Zebra.txt", ""]

    by_size = await api.get("/api/files?sort=largest")
    assert _names(by_size) == ["", "Zebra.txt", "alpha.txt"]

    newest = _names(await api.get("/api/files?sort=newest"))
    oldest = _names(await api.get("/api/files?sort=oldest"))
    assert newest == list(reversed(oldest))

    assert (await api.get("/api/files?sort=random")).status_code == 400


async def test_search_finds_words_in_any_order_and_in_read_text(api, world):
    """Words match the name, the description and the text read from a file."""
    alice, bob, _ = world
    await _store(alice, "personal", "boiler-manual.pdf", "From the installer")
    await _store(alice, "personal", "scan_0042.txt", "Signed lease for the flat")
    read = await _store(alice, "personal", "notes.txt", "Loose notes")
    await _store(bob, "personal", "bob-boiler.txt", "Bob's boiler manual")
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        await FilePage(
            attachment_id=read.id, number=1, text="Nothing here.", reader="plain"
        ).save()
        await FilePage(
            attachment_id=read.id,
            number=2,
            text="The chimney sweep comes every autumn.",
            reader="plain",
        ).save()
    _login(api, alice)

    def found(answer) -> dict[str, tuple]:
        return {
            file["filename"]: (file["match"], file["match_page"])
            for file in answer.json()["files"]
        }

    # A hyphenated name is found by its words, in any order.
    assert found(await api.get("/api/files?q=manual boiler")) == {
        "boiler-manual.pdf": ("name", None)
    }
    assert found(await api.get("/api/files?q=lease signed")) == {
        "scan_0042.txt": ("description", None)
    }
    assert found(await api.get("/api/files?q=chimney sweep")) == {
        "notes.txt": ("text", 2)
    }
    # Part of a name still matches as typed.
    assert found(await api.get("/api/files?q=_004")) == {
        "scan_0042.txt": ("name", None)
    }
    assert found(await api.get("/api/files?q=dishwasher")) == {}
    # Without a search there is nothing to report.
    plain = (await api.get("/api/files")).json()["files"]
    assert {file["match"] for file in plain} == {None}


async def test_search_ignores_the_path_in_front_of_a_name(api, world):
    """A folder a file once came from is not part of its name."""
    alice, _bob, _ = world
    await _store(alice, "personal", "Screenshots/2026/fuse box.png", "The fuse box")
    _login(api, alice)
    assert (await api.get("/api/files?q=screenshots")).json()["total"] == 0
    assert (await api.get("/api/files?q=box fuse")).json()["total"] == 1


async def test_read_text_comes_page_by_page_and_only_to_who_may_see_it(api, world):
    """The preview panel gets one page of a file's text; a stranger gets none."""
    alice, bob, _ = world
    stored = await _store(alice, "personal", "notes.txt", "Loose notes")
    bare = await _store(alice, "personal", "bare.txt", "Never read")
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        for number, text in ((1, "First page."), (2, "Second page.")):
            await FilePage(
                attachment_id=stored.id, number=number, text=text, reader="plain"
            ).save()
    _login(api, alice)

    def ask(key: str, **more) -> dict:
        return {"space": "personal", "key": key, **more}

    first = await api.get("/api/files/text", params=ask(stored.object_key))
    assert first.json() == {"page": 1, "pages": 2, "text": "First page."}
    second = await api.get("/api/files/text", params=ask(stored.object_key, page=2))
    assert second.json() == {"page": 2, "pages": 2, "text": "Second page."}
    beyond = await api.get("/api/files/text", params=ask(stored.object_key, page=9))
    assert beyond.json() == {"page": 0, "pages": 2, "text": ""}
    unread = await api.get("/api/files/text", params=ask(bare.object_key))
    assert unread.json() == {"page": 0, "pages": 0, "text": ""}
    bad = await api.get("/api/files/text", params=ask(stored.object_key, page="x"))
    assert bad.status_code == 400

    _login(api, bob)
    theirs = await api.get("/api/files/text", params=ask(stored.object_key))
    assert theirs.status_code == 404
