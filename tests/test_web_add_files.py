"""Files added in the web app, and the link an assistant gives for it."""

from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import MemoryStore, _login, caller_for

from reef import filetext
from reef.config import get_settings
from reef.methods import MethodError, capture

CSRF = {"X-Reef-Csrf": "1"}
PDF = ("policy.pdf", b"%PDF-1.7 policy", "application/pdf")


@pytest.fixture
def stored(monkeypatch) -> dict:
    """Keep the bytes of stored files in memory.

    :param monkeypatch: pytest's monkeypatch fixture
    :returns: the bytes by key
    """
    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    monkeypatch.setattr(filetext, "S3ObjectStore", MemoryStore)
    MemoryStore.objects.clear()
    return MemoryStore.objects


async def test_adding_a_file_keeps_it_where_and_as_asked(api, world, stored, seed):
    """The bytes, name, description, folder, engram and tags all arrive."""
    _login(api, world[0])
    await api.put(
        "/api/engrams/team/car.md",
        json={"body": "The car.", "message": "save"},
        headers=CSRF,
    )
    answer = await api.post(
        "/api/spaces/team/files",
        files={"file": PDF},
        data={
            "description": "Car insurance, Ethias, 2027.",
            "folder": "car/papers",
            "engram": "car.md",
            "tags": ["insurance", "car"],
        },
        headers=CSRF,
    )
    assert answer.status_code == 200, answer.text
    file = answer.json()
    assert file["filename"] == "policy.pdf"
    assert file["mime"] == "application/pdf"
    assert file["folder"] == "car/papers"
    assert set(file["tags"]) == {"insurance", "car"}
    assert stored[file["key"]] == PDF[1]
    row = await seed.fetchrow("SELECT description, engram_id, status FROM attachments")
    assert row["description"] == "Car insurance, Ethias, 2027."
    assert row["engram_id"] is not None
    assert row["status"] == "ready"


async def test_without_a_description_the_name_describes_the_file(
    api, world, stored, seed
):
    """A person need not describe a file; an assistant still finds it by name."""
    _login(api, world[0])
    answer = await api.post(
        "/api/spaces/personal/files", files={"file": PDF}, headers=CSRF
    )
    assert answer.status_code == 200, answer.text
    assert await seed.fetchval("SELECT description FROM attachments") == "policy.pdf"


async def test_an_upload_without_session_or_csrf_header_stores_nothing(
    api, world, stored, seed
):
    """Nobody can add a file for somebody else from another site."""
    refused = await api.post(
        "/api/spaces/personal/files", files={"file": PDF}, headers=CSRF
    )
    assert refused.status_code == 401
    _login(api, world[0])
    refused = await api.post("/api/spaces/personal/files", files={"file": PDF})
    assert refused.status_code == 403
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0
    assert not stored


async def test_who_may_not_write_cannot_add_a_file(api, world, graph, stored):
    """A viewer is refused, and an unknown space is not found."""
    viewer = await graph.person("viewer@example.test", "Viewer")
    await graph.personal_space(viewer, slug="viewer")
    await graph.add_membership(viewer, world[2], "viewer", alias="team")
    _login(api, viewer)
    refused = await api.post(
        "/api/spaces/team/files", files={"file": PDF}, headers=CSRF
    )
    assert refused.status_code == 403
    assert refused.json()["error"] == "read_only"
    refused = await api.post(
        "/api/spaces/nowhere/files", files={"file": PDF}, headers=CSRF
    )
    assert refused.status_code == 404
    assert not stored


async def test_a_file_over_the_limit_is_refused_while_it_arrives(
    api, world, stored, monkeypatch
):
    """The server stops reading at the limit, whatever length was announced."""
    monkeypatch.setattr(get_settings().files, "max_bytes", 1_000)
    _login(api, world[0])
    sent = 0

    async def endless():
        """Send a form whose file never ends, without saying how long it is."""
        nonlocal sent
        yield (
            b'--x\r\nContent-Disposition: form-data; name="file"; '
            b'filename="a.txt"\r\nContent-Type: text/plain\r\n\r\n'
        )
        for _ in range(1_000):
            sent += 10_000
            yield b"x" * 10_000

    refused = await api.post(
        "/api/spaces/personal/files",
        content=endless(),
        headers={**CSRF, "Content-Type": "multipart/form-data; boundary=x"},
    )
    assert refused.status_code == 400
    assert "1,000 bytes" in refused.json()["detail"]
    assert sent < 200_000
    assert not stored

    # Within the room left for the other fields, but a file over the limit.
    refused = await api.post(
        "/api/spaces/personal/files",
        files={"file": ("a.txt", b"x" * 1_001, "text/plain")},
        headers=CSRF,
    )
    assert refused.status_code == 400
    assert refused.json()["error"] == "file_too_large"
    assert not stored


@pytest.mark.parametrize("body", [b"nonsense", b"--x--\r\n"])
async def test_a_request_without_a_file_is_refused(api, world, stored, body):
    """What is not a form with a file gets a plain refusal, not a failure."""
    _login(api, world[0])
    refused = await api.post(
        "/api/spaces/personal/files",
        content=body,
        headers={**CSRF, "Content-Type": "multipart/form-data; boundary=x"},
    )
    assert refused.status_code == 400


async def test_the_app_learns_the_limit_before_it_sends(api, world):
    """The page can refuse a file that is too large without sending it."""
    _login(api, world[0])
    answer = (await api.get("/api/folders")).json()
    assert answer["max_file_bytes"] == get_settings().files.max_bytes


async def test_rejected_stream_closes_its_spooled_file(api, world, monkeypatch, stored):
    """An upload stopped mid-stream must release the temporary disk file."""
    import starlette.formparsers as forms

    opened = []
    original = forms.SpooledTemporaryFile

    def track(*args, **kwargs):
        file = original(*args, **kwargs)
        opened.append(file)
        return file

    monkeypatch.setattr(forms, "SpooledTemporaryFile", track)
    monkeypatch.setattr(get_settings().files, "max_bytes", 2_000_000)
    _login(api, world[0])

    async def body():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="large.bin"\r\n\r\n'
        for _ in range(4):
            yield b"x" * 750_000

    response = await api.post(
        "/api/spaces/personal/files",
        content=body(),
        headers={**CSRF, "Content-Type": "multipart/form-data; boundary=x"},
    )
    assert response.status_code == 400
    assert "2,000,000 bytes" in response.json()["detail"]
    assert len(opened) == 1 and opened[0].closed
    assert not stored


@pytest.mark.parametrize("route", ["app", "assistant"])
async def test_a_hundred_mb_file_is_kept_whole(api, world, stored, route):
    """Both upload routes accept the advertised ceiling without splitting bytes."""
    import base64

    data = b"large-file-fixture\x00".ljust(100_000_000, b"x")
    if route == "app":
        _login(api, world[0])
        limits = (await api.get("/api/folders")).json()
        assert limits["max_file_bytes"] == len(data)
        response = await api.post(
            "/api/spaces/personal/files",
            files={"file": ("original.bin", data, "application/octet-stream")},
            headers=CSRF,
        )
        assert response.status_code == 200, response.text
        file = response.json()
    else:
        file = await capture.store_file(
            caller_for(world[0]),
            "keep the original whole",
            "personal",
            filename="original.bin",
            mime="application/octet-stream",
            description="A synthetic large file.",
            data_base64=base64.b64encode(data).decode("ascii"),
        )
    assert file["size"] == len(data)
    assert file["filename"] == "original.bin"
    assert file["status"] == "ready"
    assert len(stored) == 1
    assert stored[file["key"]] == data


async def test_over_a_hundred_mb_is_refused_without_storing(world, stored, seed):
    """One byte above the new ceiling cannot create a row or object."""
    with pytest.raises(MethodError, match="100,000,000 bytes") as refused:
        await capture.keep_file(
            caller_for(world[0]).principal,
            "personal",
            b"x" * 100_000_001,
            filename="too-large.bin",
            mime="application/octet-stream",
            description="An oversized synthetic file.",
        )
    assert refused.value.code == "file_too_large"
    assert not stored
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0


# --- the link --------------------------------------------------------------------


async def test_store_file_without_bytes_gives_a_link(
    household, stored, seed, monkeypatch
):
    """The link carries what the assistant knows, where no server logs it."""
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example/")
    answer = await capture.store_file(
        caller_for(household["wouter"]),
        "keep the policy",
        "household",
        description="Auto & brand: 100% gedekt, Ethias — 2027",
        engram="car.md",
        folder="car/papers",
        tags=["insurance", "car"],
    )
    assert answer["status"] == "needs_upload"
    link = urlsplit(answer["upload_url"])
    assert (link.netloc, link.path, link.query) == ("reef.example", "/app/add", "")
    assert " " not in answer["upload_url"]
    assert parse_qs(link.fragment) == {
        "space": ["household"],
        "description": ["Auto & brand: 100% gedekt, Ethias — 2027"],
        "engram": ["car.md"],
        "folder": ["car/papers"],
        "tag": ["insurance", "car"],
    }
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0


async def test_no_link_to_where_the_person_may_not_write(
    household, graph, stored, monkeypatch
):
    """The assistant hears it now, not the person after choosing a file."""
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    person = await graph.person("viewer@example.test", "Viewer")
    await graph.personal_space(person, slug="viewer")
    await graph.add_membership(person, household["shared"], "viewer", alias="household")
    for space, code in (("household", "read_only"), ("nowhere", "unknown_space")):
        with pytest.raises(MethodError) as refused:
            await capture.store_file(
                caller_for(person), "", space, description="A policy."
            )
        assert refused.value.code == code


async def test_a_link_needs_a_description_and_an_address(
    household, stored, monkeypatch
):
    """Without either there is no useful link to give."""
    me = caller_for(household["wouter"])
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    with pytest.raises(MethodError) as refused:
        await capture.store_file(me, "", "personal")
    assert refused.value.code == "description_required"
    monkeypatch.setattr(get_settings().web, "base_url", "")
    with pytest.raises(MethodError) as refused:
        await capture.store_file(me, "", "personal", description="A policy.")
    assert refused.value.code == "file_bytes_required"


async def test_empty_bytes_are_a_file_and_no_request_for_a_link(household, stored):
    """An empty file was sent, however odd; only leaving bytes out asks for a link."""
    answer = await capture.store_file(
        caller_for(household["wouter"]),
        "",
        "personal",
        "empty.txt",
        "",
        "text/plain",
        "An empty file.",
    )
    assert answer["status"] == "ready"


async def test_selected_folder_uses_its_id_and_never_recreates_a_deleted_path(
    api, world, stored, seed
):
    from test_folders import create

    _login(api, world[0])
    folder = await create(api, "Before")
    await api.patch(
        f"/api/folders/{folder['id']}", headers=CSRF, json={"name": "After"}
    )
    result = await api.post(
        "/api/spaces/personal/files",
        files={"file": PDF},
        data={"folder_id": folder["id"]},
        headers=CSRF,
    )
    assert result.status_code == 200, result.text
    assert result.json()["folder"] == "After"
    await api.delete(f"/api/folders/{folder['id']}", headers=CSRF)
    refused = await api.post(
        "/api/spaces/personal/files",
        files={"file": PDF},
        data={"folder_id": folder["id"]},
        headers=CSRF,
    )
    assert refused.status_code == 404
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 1
    assert await seed.fetchval("SELECT count(*) FROM folders") == 0


async def test_selected_folder_cannot_send_a_personal_file_to_a_shared_space(
    api, world, stored, seed
):
    from test_folders import create

    _login(api, world[0])
    shared = await create(api, "Team", "team")
    refused = await api.post(
        "/api/spaces/personal/files",
        files={"file": PDF},
        data={"folder_id": shared["id"]},
        headers=CSRF,
    )
    assert refused.status_code == 400
    assert not stored
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 0
