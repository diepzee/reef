"""What the website shows of a stored file, and of the text read from it."""

import pytest
from conftest import Store, _login, caller_for, save_as, things_of

from reef.access import arm
from reef.attachments import add_attachment
from reef.db import transaction_scope
from reef.library import kind_of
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


async def test_a_file_carries_its_engram_and_its_facts(api, world):
    """A file stored with an engram names it; nothing of the content is sent."""
    alice, _bob, _ = world
    await save_as(caller_for(alice), "team", "contracts/lease.md", "# Lease\n\nNotes.")
    await _store(
        alice, "team", "lease.txt", "The signed lease", engram_path="contracts/lease.md"
    )
    _login(api, alice)
    (file,) = await things_of(api, "file")
    assert file["engram"] == {"path": "contracts/lease.md", "title": "contracts/lease"}
    assert (file["space"], file["mime"], file["size"]) == ("team", "text/plain", 9)
    assert file["kind"] == "text"
    assert file["folder"] is None
    assert file["dropped"] is False
    assert set(file) == {
        "space", "key", "filename", "kind", "mime", "size", "description", "tags", "added",
        "text_status", "pages", "engram", "folder", "dropped", "thumbnail",
    }  # fmt: skip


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

    files = await things_of(api, "file")
    by_desc = {entry["description"]: entry for entry in files}

    assert by_desc["Receipt scan"]["filename"] == ""
    assert by_desc["Receipt scan"]["key"] == unnamed.object_key
    assert (
        unnamed.object_key.rsplit("/", 1)[-1] not in by_desc["Receipt scan"]["filename"]
    )
    assert by_desc["Lease PDF"]["filename"] == "lease.pdf"
    assert by_desc["Annual budget"]["filename"] == "budget.xlsx"
    assert by_desc["Key passed as filename"]["filename"] == ""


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


@pytest.mark.parametrize(
    ("mime", "name", "kind"),
    [
        ("application/pdf", "lease.pdf", "pdf"),
        ("image/png", "scan.png", "image"),
        ("application/octet-stream", "budget.xlsx", "document"),
        ("application/octet-stream", "notes.md", "text"),
        ("application/zip", "backup.zip", "other"),
    ],
)
def test_a_type_or_else_a_name_gives_the_kind(mime, name, kind):
    """Browsers often send a file without its type."""
    assert kind_of(mime, name) == kind
