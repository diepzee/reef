"""Joining a document stored in parts back into one PDF, by the worker."""

import json
import sys
from pathlib import Path

import pytest
from conftest import MemoryStore, caller_for, store_as
from filefixtures import encrypted_pdf, text_pdf

from reef import filetext, joining, thumbnails
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.jobs import JOIN_PARTS
from reef.models import Job
from reef.reading import Unreadable
from reef.reading.pages import join_pdfs
from reef.worker import drain

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import join_parts

PDF = "application/pdf"
PAGES = [["Offerte gyproc", "Zolder"], ["Badkamer"], ["Totaal 4711 euro"]]
"""The pages of each part of the made-up document."""

COUNTS = {
    "queued": 0,
    "sets": 0,
    "files": 0,
    "joining": 0,
    "failed": 0,
    "covered_sets": 0,
    "covered_files": 0,
    "dropped_files": 0,
}
"""What the script prints when there is nothing to do."""


@pytest.fixture(autouse=True)
def reading(monkeypatch):
    """Switch reading on, keep files in memory, and leave embedding off.

    :returns: the reading settings, to change per test
    """
    settings = get_settings()
    monkeypatch.setattr(settings.reading, "enabled", True)
    monkeypatch.setattr(settings.embedding, "url", "")
    for module in (filetext, thumbnails, joining):
        monkeypatch.setattr(module, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    return settings.reading


async def _store_parts(caller, space="personal", name="offerte.pdf", pages=PAGES):
    """Store a made-up document in parts, each with its own description.

    :returns: the stored parts, first to last
    """
    total = len(pages)
    return [
        await store_as(
            caller,
            space,
            f"{name} (part{number}of{total})",
            text_pdf(texts),
            PDF,
            f"Offerte van de aannemer. Split part{number}of{total} of a 9MB file.",
        )
        for number, texts in enumerate(pages, start=1)
    ]


async def _files(principal) -> list[dict]:
    """Return the person's ready files, oldest name first."""
    async with transaction_scope():
        await arm(principal)
        return await Job.raw(
            "SELECT id, filename, description, pages, text_status, object_key, "
            "byte_size, created_at FROM attachments WHERE status = 'ready' "
            "ORDER BY filename"
        )


async def _join_jobs(principal) -> list[list]:
    """Return the subjects of the person's join jobs, oldest first."""
    async with transaction_scope():
        await arm(principal)
        rows = await Job.raw(
            "SELECT subject_ids FROM jobs WHERE kind = {} ORDER BY created_at",
            JOIN_PARTS,
        )
    return [row["subject_ids"] for row in rows]


def test_the_child_joins_pdfs_page_after_page():
    import pypdfium2 as pdfium

    parts = [text_pdf(texts) for texts in PAGES]
    answer = join_pdfs(b"".join(parts), [len(part) for part in parts])
    assert answer["pages"] == [2, 1, 1]
    joined = pdfium.PdfDocument(answer["pdf"])
    texts = [page.get_textpage().get_text_range() for page in joined]
    assert [text.strip() for text in texts] == [
        "Offerte gyproc",
        "Zolder",
        "Badkamer",
        "Totaal 4711 euro",
    ]


def test_the_child_refuses_lengths_that_do_not_fit_and_a_single_part():
    part = text_pdf(["Een pagina"])
    with pytest.raises(Unreadable):
        join_pdfs(part + part, [len(part), len(part) - 1])
    with pytest.raises(Unreadable):
        join_pdfs(part, [len(part)])
    with pytest.raises(Unreadable):
        join_pdfs(part + b"not a pdf", [len(part), 9])


async def test_a_complete_set_is_joined_into_one_file(household):
    me = caller_for(household["wouter"])
    parts = await _store_parts(me)
    await drain("test")
    async with transaction_scope():
        found = await joining.sets(me.principal)
        assert [one.ids for one in found] == [tuple(part.id for part in parts)]
        assert await joining.summary(me.principal) == {
            "sets": 1,
            "files": 3,
            "joining": 0,
            "failed": 0,
        }
        assert await joining.request(me.principal) == 1
        # Asking twice queues nothing new.
        assert await joining.request(me.principal) == 0
        assert (await joining.summary(me.principal))["joining"] == 1
    assert await _join_jobs(me.principal) == [[part.id for part in parts]]

    await drain("test")
    (joined,) = await _files(me.principal)
    assert joined["filename"] == "offerte.pdf"
    assert joined["description"] == "Offerte van de aannemer."
    assert joined["pages"] == 4
    assert joined["text_status"] == "read"
    assert joined["created_at"] == min(part.created_at for part in parts)
    assert MemoryStore.objects[joined["object_key"]].startswith(b"%PDF-")
    # The parts' rows are gone, and so are their bytes and thumbnails.
    for part in parts:
        assert part.object_key not in MemoryStore.objects
        assert thumbnails.key_of(part.object_key) not in MemoryStore.objects
    async with transaction_scope():
        assert await joining.sets(me.principal) == []
        # The joined file's text is found, with a page number that runs on.
        await arm(me.principal)
        pages = await Job.raw(
            "SELECT number FROM file_pages WHERE text LIKE '%4711%' ORDER BY number"
        )
    assert [row["number"] for row in pages] == [4]


async def test_an_incomplete_or_ambiguous_set_is_left_alone(household):
    me = caller_for(household["wouter"])
    # A part is missing.
    await _store_parts(me, name="a.pdf", pages=PAGES)
    async with transaction_scope():
        await arm(me.principal)
        await Job.raw("DELETE FROM attachments WHERE filename LIKE 'a.pdf (part2%'")
    # A part is there twice.
    await _store_parts(me, name="b.pdf", pages=PAGES[:2])
    await store_as(me, "personal", "b.pdf (part1of2)", text_pdf(["Dubbel"]), PDF, "x")
    # The joined name is taken already.
    await _store_parts(me, name="c.pdf", pages=PAGES[:2])
    await store_as(me, "personal", "c.pdf", text_pdf(["Heel"]), PDF, "x")
    # Not PDFs.
    for number in (1, 2):
        await store_as(
            me, "personal", f"d.txt (part{number}of2)", b"woorden", "text/plain", "x"
        )
    # Spread over two spaces.
    await store_as(me, "personal", "e.pdf (part1of2)", text_pdf(["Een"]), PDF, "x")
    await store_as(me, "household", "e.pdf (part2of2)", text_pdf(["Twee"]), PDF, "x")
    async with transaction_scope():
        assert await joining.sets(me.principal) == []
        assert await joining.request(me.principal) == 0


async def test_a_set_over_the_size_bound_is_left_alone(household, monkeypatch):
    me = caller_for(household["wouter"])
    parts = await _store_parts(me)
    size = sum(len(MemoryStore.objects[part.object_key]) for part in parts)
    monkeypatch.setattr(
        get_settings().files, "max_bytes", size // joining.MAX_SIZE_FACTOR - 1
    )
    async with transaction_scope():
        assert await joining.sets(me.principal) == []


async def test_a_part_that_cannot_be_opened_keeps_every_part(household):
    me = caller_for(household["wouter"])
    first = await store_as(
        me, "personal", "slot.pdf (part1of2)", text_pdf(["Open"]), PDF, "x"
    )
    second = await store_as(
        me, "personal", "slot.pdf (part2of2)", encrypted_pdf(), PDF, "x"
    )
    await drain("test")
    async with transaction_scope():
        assert await joining.request(me.principal) == 1
    await drain("test")
    names = [file["filename"] for file in await _files(me.principal)]
    assert names == ["slot.pdf (part1of2)", "slot.pdf (part2of2)"]
    assert first.object_key in MemoryStore.objects
    assert second.object_key in MemoryStore.objects
    # It is reported as failed and not offered again.
    async with transaction_scope():
        assert await joining.summary(me.principal) == {
            "sets": 0,
            "files": 0,
            "joining": 0,
            "failed": 1,
        }
        assert await joining.request(me.principal) == 0
    # Nothing of a joined file is left behind.
    assert (
        len([key for key in MemoryStore.objects if key.startswith("attachments/")]) == 2
    )


async def test_a_job_for_parts_that_changed_does_nothing(household):
    me = caller_for(household["wouter"])
    parts = await _store_parts(me)
    async with transaction_scope():
        assert await joining.request(me.principal) == 1
        await arm(me.principal)
        await Job.raw("DELETE FROM attachments WHERE id = {}", parts[1].id)
    await drain("test")
    names = [file["filename"] for file in await _files(me.principal)]
    assert names == ["offerte.pdf (part1of3)", "offerte.pdf (part3of3)"]


async def test_another_person_cannot_join_my_parts(household):
    me = caller_for(household["wouter"])
    partner = caller_for(household["partner"])
    parts = await _store_parts(me)
    ids = tuple(part.id for part in parts)
    async with transaction_scope():
        assert await joining.sets(partner.principal) == []
        assert await joining.join(partner.principal, ids) == "skipped"
    assert len(await _files(me.principal)) == 3


async def test_nothing_is_offered_with_reading_switched_off(
    household, reading, monkeypatch
):
    me = caller_for(household["wouter"])
    await _store_parts(me)
    monkeypatch.setattr(reading, "enabled", False)
    async with transaction_scope():
        assert await joining.sets(me.principal) == []
        assert await joining.request(me.principal) == 0


async def test_the_script_counts_and_queues_the_join(household):
    me = caller_for(household["wouter"])
    await _store_parts(me)
    email = household["wouter"].email
    counted = json.loads(await join_parts.run(["--email", email]))
    assert counted == {**COUNTS, "sets": 1, "files": 3}
    queued = json.loads(await join_parts.run(["--email", email, "--queue"]))
    assert queued == {**COUNTS, "queued": 1, "sets": 1, "files": 3, "joining": 1}
    await drain("test")
    assert json.loads(await join_parts.run(["--email", email]))["sets"] == 0


async def test_a_name_that_claims_a_huge_number_of_parts_costs_nothing(household):
    me = caller_for(household["wouter"])
    await store_as(
        me, "personal", "x.pdf (part1of2000000000)", text_pdf(["Een"]), PDF, "x"
    )
    async with transaction_scope():
        assert await joining.sets(me.principal) == []


async def test_parts_whose_whole_document_is_stored_are_dropped(household, monkeypatch):
    me = caller_for(household["wouter"])
    parts = await _store_parts(me)
    whole = [text for texts in PAGES for text in texts]
    await store_as(me, "personal", "offerte.pdf", text_pdf(whole), PDF, "Offerte.")
    # A second document, whose whole copy lacks a page: nothing to trust.
    await _store_parts(me, name="bestek.pdf")
    await store_as(me, "personal", "bestek.pdf", text_pdf(whole[:3]), PDF, "Bestek.")
    await drain("test")
    erased: list[str] = []

    async def erase(keys):
        erased.extend(keys)

    monkeypatch.setattr(join_parts, "erase_objects", erase)
    email = household["wouter"].email
    counted = json.loads(await join_parts.run(["--email", email]))
    assert (counted["sets"], counted["covered_sets"], counted["covered_files"]) == (
        0,
        1,
        3,
    )
    assert erased == []
    dropped = json.loads(await join_parts.run(["--email", email, "--drop-covered"]))
    assert (dropped["dropped_files"], dropped["covered_sets"]) == (3, 0)
    assert sorted(erased) == sorted(part.object_key for part in parts)
    names = [row["filename"] for row in await _files(me.principal)]
    assert names == [
        "bestek.pdf",
        "bestek.pdf (part1of3)",
        "bestek.pdf (part2of3)",
        "bestek.pdf (part3of3)",
        "offerte.pdf",
    ]
