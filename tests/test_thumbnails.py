"""Thumbnails: a small picture of a stored PDF or image, made by the app."""

import asyncio
import io

import pytest
from conftest import MemoryStore, _login, caller_for, store_as
from filefixtures import encrypted_pdf, scan_image, text_pdf
from PIL import Image

from reef import filetext, thumbnails
from reef.access import arm
from reef.attachments import delete_attachment, key_of
from reef.config import get_settings
from reef.db import transaction_scope
from reef.jobs import MAKE_THUMBNAIL
from reef.models import Job
from reef.reading import SandboxUnavailable, local, sandbox
from reef.worker import drain

DESCRIPTION = "A made-up file"


@pytest.fixture(autouse=True)
def reading(monkeypatch):
    """Switch reading on, keep files in memory, and leave embedding off.

    :returns: the reading settings, to change per test
    """
    settings = get_settings()
    monkeypatch.setattr(settings.reading, "enabled", True)
    monkeypatch.setattr(settings.embedding, "url", "")
    for module in (filetext, thumbnails):
        monkeypatch.setattr(module, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    return settings.reading


async def _state(principal, file) -> str | None:
    """Return a file's thumbnail status as its person sees it."""
    async with transaction_scope():
        await arm(principal)
        rows = await Job.raw(
            "SELECT thumbnail_status FROM attachments WHERE id = {}", file
        )
    return rows[0]["thumbnail_status"]


async def _jobs(principal) -> list[list]:
    """Return the subjects of the person's thumbnail jobs, oldest first."""
    async with transaction_scope():
        await arm(principal)
        rows = await Job.raw(
            "SELECT subject_ids FROM jobs WHERE kind = {} ORDER BY created_at",
            MAKE_THUMBNAIL,
        )
    return [row["subject_ids"] for row in rows]


def _picture(key: str) -> Image.Image:
    """Open the stored thumbnail of a file."""
    data = MemoryStore.objects[key_of(key)]
    picture = Image.open(io.BytesIO(data))
    assert picture.format == "WEBP"
    return picture


async def test_a_photo_gets_a_small_colour_picture(household):
    me = caller_for(household["wouter"])
    photo = io.BytesIO()
    Image.new("RGB", (2400, 1200), "#c0392b").save(photo, "JPEG")
    file = await store_as(
        me, "personal", "muur.jpg", photo.getvalue(), "image/jpeg", DESCRIPTION
    )
    assert await _jobs(me.principal) == [[file.id]]
    assert await _state(me.principal, file.id) is None

    await drain("test")
    assert key_of(file.object_key) not in MemoryStore.objects
    assert await drain("thumbnail:test") == 1
    assert await _state(me.principal, file.id) == "ready"
    picture = _picture(file.object_key)
    assert picture.size == (thumbnails.SIDE, thumbnails.SIDE // 2)
    assert picture.mode == "RGB"
    red, green, blue = picture.getpixel((10, 10))
    assert red > 150 and green < 100 and blue < 100
    # Pixels only: nothing of the original's metadata comes along.
    assert not {"exif", "icc_profile", "xmp"}.intersection(picture.info)


async def test_a_pdf_gets_a_picture_of_its_first_page(household, monkeypatch):
    from reef.server import _lifespan, mcp

    monkeypatch.setenv("PORT", "8000")
    me = caller_for(household["wouter"])
    data = text_pdf(["Polisnummer 4711", "Tweede pagina"])
    file = await store_as(
        me, "personal", "polis.pdf", data, "application/pdf", DESCRIPTION
    )
    async with _lifespan(mcp), asyncio.timeout(15):
        while await _state(me.principal, file.id) is None:
            await asyncio.sleep(0.05)
    assert await _state(me.principal, file.id) == "ready"
    picture = _picture(file.object_key)
    assert max(picture.size) == thumbnails.SIDE
    # A page is taller than wide, and mostly white paper.
    assert picture.size[1] > picture.size[0]
    assert picture.getpixel((5, 5)) == (255, 255, 255)


async def test_a_file_without_a_picture_is_marked_none_and_left_alone(household):
    me = caller_for(household["wouter"])
    note = await store_as(
        me, "personal", "note.txt", b"Just words.", "text/plain", DESCRIPTION
    )
    locked = await store_as(
        me, "personal", "slot.pdf", encrypted_pdf(), "application/pdf", DESCRIPTION
    )
    # A text file never gets a job; a PDF that cannot be opened gets "none".
    assert await _jobs(me.principal) == [[locked.id]]
    await drain("test")
    await drain("thumbnail:test")
    assert await _state(me.principal, note.id) is None
    assert await _state(me.principal, locked.id) == "none"
    assert not any(key.startswith("thumbnails/") for key in MemoryStore.objects)
    async with transaction_scope():
        assert await thumbnails.lacking(me.principal) == []
        assert await thumbnails.make(me.principal, locked.id) == "none"


async def test_nothing_is_queued_with_reading_switched_off(
    household, reading, monkeypatch
):
    me = caller_for(household["wouter"])
    monkeypatch.setattr(reading, "enabled", False)
    data = scan_image(["Een foto"], "PNG")
    file = await store_as(me, "personal", "foto.png", data, "image/png", DESCRIPTION)
    assert await _jobs(me.principal) == []
    async with transaction_scope():
        assert await thumbnails.make(me.principal, file.id) is None
        assert await thumbnails.lacking(me.principal) == []


async def test_older_files_are_picked_up_by_the_backfill(
    household, reading, monkeypatch
):
    me = caller_for(household["wouter"])
    monkeypatch.setattr(reading, "enabled", False)
    data = scan_image(["Een oude foto"], "PNG")
    old = await store_as(me, "personal", "oud.png", data, "image/png", DESCRIPTION)
    monkeypatch.setattr(reading, "enabled", True)
    async with transaction_scope():
        assert await thumbnails.lacking(me.principal) == [old.id]
        assert await filetext.request_backfill(me.principal) is True
    await drain("test")
    await drain("thumbnail:test")
    assert await _state(me.principal, old.id) == "ready"
    async with transaction_scope():
        assert await thumbnails.lacking(me.principal) == []


async def test_a_missing_sandbox_fails_the_job_and_settles_nothing(
    household, monkeypatch
):
    me = caller_for(household["wouter"])
    data = scan_image(["Een foto"], "PNG")
    file = await store_as(me, "personal", "foto.png", data, "image/png", DESCRIPTION)

    async def unavailable(*args, **kwargs):
        raise SandboxUnavailable

    monkeypatch.setattr(local, "run_child", unavailable)
    monkeypatch.setattr(sandbox, "kill_reader_processes", lambda: 0)
    await drain("test")
    await drain("thumbnail:test")
    assert await _state(me.principal, file.id) is None
    assert key_of(file.object_key) not in MemoryStore.objects
    # The backfill leaves it alone for a day, so a file that makes the
    # worker fail cannot be queued again by every load of the index.
    async with transaction_scope():
        assert await thumbnails.lacking(me.principal) == []
        assert await filetext.request_backfill(me.principal) is False
    # Once the job has failed for good, the file waits out the day.
    async with transaction_scope():
        await arm(me.principal)
        await Job.raw(
            "UPDATE jobs SET status = 'failed' WHERE kind = {}", MAKE_THUMBNAIL
        )
        assert await thumbnails.lacking(me.principal) == []
        await Job.raw(
            "UPDATE jobs SET created_at = created_at - interval '25 hours' "
            "WHERE kind = {}",
            MAKE_THUMBNAIL,
        )
        assert await thumbnails.lacking(me.principal) == [file.id]


async def test_a_see_through_picture_is_shown_on_white(household):
    me = caller_for(household["wouter"])
    drawing = io.BytesIO()
    Image.new("RGBA", (800, 400), (0, 0, 0, 0)).save(drawing, "PNG")
    file = await store_as(
        me, "personal", "logo.png", drawing.getvalue(), "image/png", DESCRIPTION
    )
    await drain("test")
    await drain("thumbnail:test")
    picture = _picture(file.object_key)
    assert picture.size == (640, 320)
    assert picture.getpixel((10, 10)) == (255, 255, 255)


async def test_another_persons_job_makes_nothing(household):
    me = caller_for(household["wouter"])
    other = caller_for(household["partner"])
    data = scan_image(["Een foto"], "PNG")
    file = await store_as(me, "personal", "foto.png", data, "image/png", DESCRIPTION)
    async with transaction_scope():
        assert await thumbnails.make(other.principal, file.id) is None
    assert key_of(file.object_key) not in MemoryStore.objects


async def test_deleting_a_file_erases_its_thumbnail(household):
    me = caller_for(household["wouter"])
    data = scan_image(["Een foto"], "PNG")
    file = await store_as(me, "personal", "foto.png", data, "image/png", DESCRIPTION)
    await drain("test")
    await drain("thumbnail:test")
    assert key_of(file.object_key) in MemoryStore.objects
    await delete_attachment(me.principal, "personal", file.object_key, MemoryStore())
    assert key_of(file.object_key) not in MemoryStore.objects
    assert file.object_key not in MemoryStore.objects


async def test_the_page_gets_the_thumbnail_only_for_who_may_see_the_file(
    api, household, monkeypatch
):
    import reef.web.routes_api as routes

    monkeypatch.setattr(routes, "S3ObjectStore", MemoryStore)
    me = caller_for(household["wouter"])
    data = scan_image(["Een foto"], "PNG")
    file = await store_as(me, "personal", "foto.png", data, "image/png", DESCRIPTION)
    ask = {"space": "personal", "key": file.object_key}

    _login(api, household["wouter"])
    listed = (await api.get("/api/files")).json()["files"]
    assert [entry["thumbnail"] for entry in listed] == [False]
    assert (await api.get("/api/files/thumbnail", params=ask)).status_code == 404

    await drain("test")
    await drain("thumbnail:test")
    listed = (await api.get("/api/files")).json()["files"]
    assert [entry["thumbnail"] for entry in listed] == [True]
    answer = await api.get("/api/files/thumbnail", params=ask)
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "image/webp"
    assert answer.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert answer.headers["vary"] == "Cookie"
    assert answer.content == MemoryStore.objects[key_of(file.object_key)]

    _login(api, household["partner"])
    assert (await api.get("/api/files/thumbnail", params=ask)).status_code == 404


async def test_files_recovers_an_old_storage_failure(api, household):
    me = caller_for(household["wouter"])
    file = await store_as(
        me, "personal", "old.pdf", text_pdf(["Policy"]), "application/pdf", DESCRIPTION
    )
    async with transaction_scope():
        await arm(me.principal)
        await Job.raw(
            "UPDATE jobs SET status = 'failed', error = 'AccessDenied', "
            "created_at = created_at - interval '25 hours' WHERE kind = {}",
            MAKE_THUMBNAIL,
        )
    _login(api, household["wouter"])
    assert (await api.get("/api/files")).status_code == 200
    await drain("test")
    assert await _jobs(me.principal) == [[file.id], [file.id]]
    assert await _state(me.principal, file.id) is None
    await drain("thumbnail:test")
    assert await _state(me.principal, file.id) == "ready"
