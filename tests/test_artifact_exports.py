"""Text artifacts, member edits and inert server-side Office/PDF exports."""

# ruff: noqa: F811
import asyncio
import csv
import io
import json
import time
from pathlib import Path
from zipfile import ZipFile

import pytest
from conftest import _login, caller_for
from test_artifact_shares import app_role, make, shared_world  # noqa: F401

from reef.artifacts import save_artifact

CSRF = {"X-Reef-Csrf": "1"}
MARKDOWN = "# Field notes\n\nA **clear** plan.\n\n- First task\n- Second task\n\n| Metric | Value |\n| --- | --- |\n| Trees | 12 |\n"
SLIDES = "# Plan\n\n- First task\n- Second task\n\n---\n\n# Results\n\n| Metric | Value |\n| --- | --- |\n| Trees | 12 |\n"
SHEET = "Item,Amount\nTrees,12\nSeeds,8\nTotal,=SUM(B2:B3)\n"
SOURCES = {
    "html": "<p>First</p>",
    "svg": '<svg xmlns="http://www.w3.org/2000/svg"/>',
    "mermaid": "graph TD; A-->B",
    "markdown": MARKDOWN,
    "react": "export default function App(){return <p>First</p>}",
    "slides": SLIDES,
    "sheet": SHEET,
}


async def keep(person, kind):
    """Store invented source using production-equivalent rights.

    :param person: the writer
    :param kind: its source kind
    :returns: the stored artifact
    """
    async with app_role():
        return await save_artifact(
            caller_for(person).principal,
            "team",
            title="Field notes",
            kind=kind,
            source=SOURCES[kind],
            description="An invented plan",
            message="Kept",
            channel="assistant",
        )


@pytest.mark.parametrize("kind", SOURCES)
async def test_member_put_each_kind_uses_expected_version(api, shared_world, kind):
    """Member edits keep kind/source metadata and never overwrite a stale save."""
    alice, bob, guest, _, _ = shared_world
    item = await keep(alice, kind)
    path = f"/api/artifacts/team/{item.id}"
    payload = {
        "expected_version": 1,
        "title": "Revised",
        "description": "Revised plan",
        "source": SOURCES[kind] + "\n",
    }
    _login(api, bob)
    async with app_role():
        assert (await api.put(path, json=payload)).status_code == 403
        changed = await api.put(path, json=payload, headers=CSRF)
        assert changed.status_code == 200
        assert set(changed.json()) == {
            "title",
            "description",
            "kind",
            "source",
            "version",
            "created_at",
        }
        assert changed.json()["version"] == 2 and changed.json()["kind"] == kind
        assert changed.json()["source"] == payload["source"]
        assert changed.json()["created_at"].endswith("+00:00")
        assert (await api.put(path, json=payload, headers=CSRF)).status_code == 409
    _login(api, guest)
    async with app_role():
        assert (await api.put(path, json=payload, headers=CSRF)).status_code == 404


@pytest.mark.parametrize(
    "kind,format",
    [
        ("markdown", "docx"),
        ("markdown", "pdf"),
        ("slides", "pptx"),
        ("slides", "pdf"),
        ("sheet", "xlsx"),
        ("sheet", "csv"),
    ],
)
async def test_export_files_read_back_and_make_samples(kind, format):
    """Invented exports reopen with headings, lists, tables, slides and formulas."""
    from reef.artifact_exports import render_export

    result = await render_export(kind, SOURCES[kind], "Invented sample", format)
    folder = Path("/tmp/reef-stage4-samples")
    folder.mkdir(exist_ok=True)
    (folder / f"{kind}.{format}").write_bytes(result.data)
    assert 0 < result.peak_bytes < 256 * 1024 * 1024
    if format == "docx":
        from docx import Document

        document = Document(io.BytesIO(result.data))
        assert document.paragraphs[0].text == "Field notes"
        assert document.paragraphs[0].style.name == "Heading 1"
        assert any(
            p.text == "First task" and p.style.name == "List Bullet"
            for p in document.paragraphs
        )
        assert document.tables[0].cell(1, 0).text == "Trees"
    elif format == "pptx":
        from pptx import Presentation

        deck = Presentation(io.BytesIO(result.data))
        assert len(deck.slides) == 2
        assert [s.shapes.title.text for s in deck.slides] == ["Plan", "Results"]
        assert any(
            "First task" in shape.text
            for shape in deck.slides[0].shapes
            if shape.has_text_frame
        )
        table = next(shape.table for shape in deck.slides[1].shapes if shape.has_table)
        assert table.cell(1, 0).text == "Trees"
    elif format == "xlsx":
        from openpyxl import load_workbook

        sheet = load_workbook(io.BytesIO(result.data), data_only=False).active
        assert sheet["A2"].value == "Trees" and sheet["B2"].value == 12
        assert sheet["B4"].value == "=SUM(B2:B3)"
    elif format == "csv":
        rows = list(csv.reader(io.StringIO(result.data.decode())))
        assert rows[1] == ["Trees", "12"] and rows[3][1] == "'=SUM(B2:B3)"
    else:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(result.data))
        text = "\n".join(page.extract_text() for page in reader.pages)
        assert "First task" in text and "Trees" in text and "12" in text
        assert "Field notes" in text if kind == "markdown" else len(reader.pages) == 2


@pytest.mark.parametrize(
    "formula",
    [
        '=WEBSERVICE("https://example.test")',
        '=HYPERLINK("file:///bin/sh")',
        "=cmd|' /C calc'!A0",
        "='[other.xlsx]Sheet1'!A1",
        '=INDIRECT("A1")',
    ],
)
async def test_external_or_dynamic_sheet_formulas_are_refused(formula):
    """Spreadsheet exports do not contain external connections or program launchers."""
    from reef.artifact_exports import ExportRefused, render_export

    text = io.StringIO()
    csv.writer(text).writerow([formula])
    with pytest.raises(ExportRefused) as refused:
        await render_export("sheet", text.getvalue(), "Unsafe", "xlsx")
    assert refused.value.code == "export_formula"


async def test_csv_is_inert_and_source_is_exact_text():
    """CSV neutralizes all active prefixes; the separate text source keeps formulas."""
    from reef.artifact_exports import render_export

    source = "=1+2,+run,-run,@run,\t=run,plain\n"
    csv_export = await render_export("sheet", source, "Cells", "csv")
    row = next(csv.reader(io.StringIO(csv_export.data.decode())))
    assert all(value.startswith("'") for value in row[:5]) and row[-1] == "plain"
    original = await render_export("sheet", source, "Cells", "source")
    assert original.data == source.encode() and original.extension == "txt"
    assert original.media_type == "text/plain; charset=utf-8"


async def test_member_and_named_export_only_the_authorized_version(api, shared_world):
    """Members may choose history; named exports stay on their covered version."""
    alice, _, guest, _, ids = shared_world
    fixed = await make(alice, ids["artifact"], email=guest.email, version=1)
    _login(api, alice)
    async with app_role():
        old = await api.get(
            f"/api/artifacts/team/{ids['artifact']}/export?format=source&version=1"
        )
        assert old.status_code == 200 and old.content == b"<p>1</p>"
        assert old.headers["content-disposition"].startswith("attachment;")
        assert old.headers["cache-control"] == "no-store"
        assert old.headers["x-content-type-options"] == "nosniff"
    _login(api, guest)
    async with app_role():
        named = await api.get(f"/api/shared/{fixed['id']}/export?format=source")
        assert named.status_code == 200 and named.content == b"<p>1</p>"
        assert (
            await api.get(f"/api/artifacts/team/{ids['artifact']}/export?format=source")
        ).status_code == 404
        assert (
            await api.get(f"/api/shared/{fixed['id']}/export?format=source&version=2")
        ).status_code == 400


@pytest.mark.parametrize(
    "kind,format",
    [
        ("markdown", "docx"),
        ("markdown", "pdf"),
        ("slides", "pptx"),
        ("slides", "pdf"),
        ("sheet", "xlsx"),
        ("sheet", "csv"),
    ],
)
async def test_one_hundred_thousand_characters_export_within_budget(kind, format):
    """Each server format stays below the time and memory budgets at the source cap."""
    from reef.artifact_exports import render_export

    if kind == "sheet":
        unit = "Invented budget item with a clear description,12,=B2*2\n"
        source = unit * (100000 // len(unit))
        source += "x" * (100000 - len(source))
    elif kind == "slides":
        source = "\n---\n".join(
            "# Planning\n\n" + "An invented plan. " * 54 for _ in range(100)
        )
        source += "x" * (100000 - len(source))
    else:
        unit = "## Planning\n\nAn invented plan with plain text and no outside content.\n\n"
        source = (unit * (100000 // len(unit))) + "x" * (100000 % len(unit))
    assert len(source) == 100000
    start = time.monotonic()
    result = await render_export(kind, source, "Large invented sample", format)
    elapsed = time.monotonic() - start
    assert elapsed < 20 and result.peak_bytes < 256 * 1024 * 1024
    path = Path("/tmp/reef-stage4-measurements.json")
    measures = json.loads(path.read_text()) if path.exists() else {}
    measures[f"{kind}/{format}"] = {
        "seconds": elapsed,
        "peak_bytes": result.peak_bytes,
        "output_bytes": len(result.data),
    }
    path.write_text(json.dumps(measures, indent=2) + "\n")


async def test_exports_never_fetch_source_addresses():
    """A recording HTTP server sees no request from any export format."""
    from reef.artifact_exports import render_export

    requests = []

    async def record(reader, writer):
        """Record any attempted request and answer without outside network access."""
        requests.append(await reader.read(4096))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(record, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        url = f"http://127.0.0.1:{port}/must-not-load"
        markdown = f'# Links\n\n![Image]({url})\n\n[Run](file:///bin/sh)\n\n<img src="{url}">\n'
        for kind, format in (
            ("markdown", "docx"),
            ("markdown", "pdf"),
            ("slides", "pptx"),
            ("slides", "pdf"),
            ("sheet", "xlsx"),
            ("sheet", "csv"),
        ):
            source = url + "\n" if kind == "sheet" else markdown
            result = await render_export(kind, source, "No network", format)
            if format in {"docx", "pptx", "xlsx"}:
                with ZipFile(io.BytesIO(result.data)) as archive:
                    assert not any(
                        "vbaProject" in name or "/embeddings/" in name
                        for name in archive.namelist()
                    )
                    assert all(
                        b'TargetMode="External"' not in archive.read(name)
                        for name in archive.namelist()
                        if name.endswith(".rels")
                    )
            if format == "pdf":
                from pypdf import PdfReader

                assert all(
                    not page.get("/Annots")
                    for page in PdfReader(io.BytesIO(result.data)).pages
                )
        assert requests == []


async def test_export_is_off_loop_and_overflow_is_refused():
    """One active export does not block the loop or queue another large source."""
    from reef.artifact_exports import ExportRefused, render_export

    task = asyncio.create_task(
        render_export("markdown", "An invented paragraph.\n\n" * 4000, "Large", "pdf")
    )
    await asyncio.sleep(0.01)
    with pytest.raises(ExportRefused) as refused:
        await render_export("markdown", MARKDOWN, "Overflow", "docx")
    assert refused.value.code == "export_busy"
    ticks = 0
    while not task.done():
        await asyncio.sleep(0.01)
        ticks += 1
    assert ticks > 1
    assert (await task).data.startswith(b"%PDF")


@pytest.mark.parametrize(
    "kind,format,source",
    [
        ("markdown", "pdf", ">" * 50000 + "x"),
        ("sheet", "xlsx", "," * 99999),
        ("slides", "pptx", "# A\n---\n" * 10000),
    ],
)
async def test_hostile_structure_is_refused_within_the_budget(kind, format, source):
    """Deep nesting, huge rows and many slides do not exhaust the export process."""
    from reef.artifact_exports import ExportRefused, render_export

    start = time.monotonic()
    with pytest.raises(ExportRefused) as refused:
        await render_export(kind, source, "Hostile structure", format)
    assert refused.value.code == "export_complex"
    assert time.monotonic() - start < 20


@pytest.mark.parametrize("kind", ["slides", "sheet"])
async def test_new_kinds_through_mcp_search_open_and_shares(
    shared_world, monkeypatch, kind
):
    """Real tools keep and correct the text, and both share types read that text."""
    from fastmcp import Client

    from reef import server
    from reef.methods import find
    from reef.shares import read_by_token, read_shared

    alice, _, guest, _, _ = shared_world

    async def principal():
        """Use a real fixture principal with production-equivalent database rights."""
        return caller_for(alice).principal

    monkeypatch.setattr(server, "current_principal", principal)
    source = SOURCES[kind]
    async with app_role(), Client(server.mcp) as client:
        made = (
            await client.call_tool(
                "keep_artifact",
                {
                    "space": "team",
                    "title": "Invented planning",
                    "description": "Invented planting figures",
                    "kind": kind,
                    "source": source,
                },
            )
        ).data
        artifact = made["ref"].split("/")[-1]
        revised = (
            await client.call_tool(
                "correct",
                {
                    "space": "team",
                    "artifact": artifact,
                    "old_text": "12",
                    "new_text": "14",
                    "message": "Update the invented count",
                    "expected_version": 1,
                },
            )
        ).data
        assert revised["version"] == 2
        [opened] = (await client.call_tool("open", {"refs": [made["ref"]]})).data
        assert opened["source"] == source.replace("12", "14")
        assert opened["artifact_kind"] == kind
        recalled = await find.recall(caller_for(alice), "look", "Invented", "team")
        assert artifact in json.dumps(recalled)
        searched = (await client.call_tool("search", {"query": "Invented"})).data
        assert artifact in json.dumps(searched)
    link = await make(alice, artifact)
    named = await make(alice, artifact, email=guest.email)
    async with app_role():
        for row in [
            await read_by_token(link["token"]),
            await read_shared(caller_for(guest).principal, named["id"]),
        ]:
            assert row["kind"] == kind and row["source"] == source.replace("12", "14")


async def test_concurrent_member_saves_do_not_overwrite(api, shared_world):
    """Independent HTTP transactions leave one save and one stale-version refusal."""
    from unittest.mock import patch

    from conftest import probe_dsn

    from reef.db import DB

    alice, bob, _, _, _ = shared_world
    item = await keep(alice, "markdown")
    _login(api, alice)
    alice_cookie = "; ".join(f"{key}={value}" for key, value in api.cookies.items())
    _login(api, bob)
    bob_cookie = "; ".join(f"{key}={value}" for key, value in api.cookies.items())
    base = {
        "expected_version": 1,
        "title": "Concurrent",
        "description": "Concurrent",
        "source": "First writer",
    }
    with (
        patch.object(DB, "pool", None),
        patch.object(DB, "config", {"dsn": probe_dsn()}),
    ):
        first, second = await asyncio.gather(
            *(
                api.put(
                    f"/api/artifacts/team/{item.id}",
                    json=base | {"source": value},
                    headers=CSRF | {"Cookie": cookie},
                )
                for value, cookie in (
                    ("First writer", alice_cookie),
                    ("Second writer", bob_cookie),
                )
            )
        )
        assert sorted([first.status_code, second.status_code]) == [200, 409]
        current = await api.get(f"/api/artifacts/team/{item.id}")
    winner = first if first.status_code == 200 else second
    assert current.json()["source"] == winner.json()["source"]
    assert current.json()["version"] == 2


@pytest.mark.parametrize(
    "ending", ["stop", "expire", "block", "maker_left", "artifact_gone", "space_gone"]
)
async def test_named_export_rechecks_authority(api, shared_world, seed, ending):
    """Each new export checks the grant's current state and maker's rights."""
    alice, _, guest, team, ids = shared_world
    named = await make(alice, ids["artifact"], email=guest.email)
    _login(api, guest)
    path = f"/api/shared/{named['id']}/export?format=source"
    async with app_role():
        assert (await api.get(path)).status_code == 200
    if ending == "stop":
        await seed.execute(
            "UPDATE artifact_shares SET stopped_at=now() WHERE id=$1", named["id"]
        )
    elif ending == "expire":
        await seed.execute(
            "UPDATE artifact_shares SET expires_at=now()-interval '1 second' WHERE id=$1",
            named["id"],
        )
    elif ending == "block":
        await seed.execute(
            "UPDATE artifacts SET shares_blocked_at=now() WHERE id=$1", ids["artifact"]
        )
    elif ending == "maker_left":
        await seed.execute(
            "DELETE FROM memberships WHERE space_id=$1 AND person_id=$2",
            team.id,
            alice.id,
        )
    elif ending == "artifact_gone":
        await seed.execute("DELETE FROM artifacts WHERE id=$1", ids["artifact"])
    else:
        await seed.execute("DELETE FROM spaces WHERE id=$1", team.id)
    async with app_role():
        assert (await api.get(path)).status_code == 404


async def test_export_refusals_and_timeout_release_capacity(
    api, shared_world, monkeypatch
):
    """The route bounds formats; a timed-out child frees the sole export slot."""
    from reef import artifact_exports

    alice, _, _, _, ids = shared_world
    _login(api, alice)
    async with app_role():
        path = f"/api/artifacts/team/{ids['artifact']}/export"
        assert (await api.get(path + "?format=docx")).status_code == 400
        assert (await api.get(path + "?format=source&version=0")).status_code == 400
        assert (await api.get(path + "?format=source&version=99")).status_code == 404
        assert (
            await api.get("/api/shared/link/export?format=source")
        ).status_code == 404
    monkeypatch.setattr(artifact_exports, "DEADLINE", 0.001)
    with pytest.raises(artifact_exports.ExportRefused) as refused:
        await artifact_exports.render_export("markdown", MARKDOWN, "Timeout", "pdf")
    assert refused.value.code == "export_timeout"
    monkeypatch.setattr(artifact_exports, "DEADLINE", 19)
    assert (
        await artifact_exports.render_export(
            "markdown", MARKDOWN, "After timeout", "docx"
        )
    ).data.startswith(b"PK")


async def test_busy_export_does_not_hold_a_database_transaction(
    api, shared_world, monkeypatch
):
    """An occupied renderer leaves normal reads available and holds no database lock."""
    from unittest.mock import patch

    from conftest import probe_dsn

    from reef import artifact_exports
    from reef.db import DB
    from reef.web import routes_artifact_exports

    alice, _, _, _, ids = shared_world
    entered, finish = asyncio.Event(), asyncio.Event()
    original = routes_artifact_exports.render_export

    async def hold(*args):
        """Hold only the export slot, after its short authorization transaction."""
        assert DB.current_transaction.get() is None
        entered.set()
        await finish.wait()
        return await original(*args)

    monkeypatch.setattr(routes_artifact_exports, "render_export", hold)
    _login(api, alice)
    with (
        patch.object(DB, "pool", None),
        patch.object(DB, "config", {"dsn": probe_dsn()}),
    ):
        task = asyncio.create_task(
            api.get(f"/api/artifacts/team/{ids['artifact']}/export?format=source")
        )
        try:
            await asyncio.wait_for(entered.wait(), 2)
            assert (
                await api.get(f"/api/artifacts/team/{ids['artifact']}")
            ).status_code == 200
            monkeypatch.setattr(artifact_exports, "_active", True)
            with pytest.raises(artifact_exports.ExportRefused) as refused:
                await original("html", "hello", "Title", "source")
            assert refused.value.code == "export_busy"
            monkeypatch.setattr(artifact_exports, "_active", False)
        finally:
            finish.set()
            response = await task
        assert response.status_code == 200


async def test_csv_control_prefixes_are_inert():
    """Spreadsheet importers cannot strip control bytes to reveal an active cell."""
    from reef.artifact_exports import render_export

    values = ["\0=1+2", "\x1f+run", "\ufeff\t@run", "\u2003-run"]
    source = io.StringIO()
    csv.writer(source).writerow(values)
    result = await render_export("sheet", source.getvalue(), "Controls", "csv")
    row = next(csv.reader(io.StringIO(result.data.decode())))
    assert row == ["'" + value for value in values]


async def test_export_cancellation_collects_its_child(monkeypatch):
    """A disconnected export leaves neither a child nor an occupied slot."""
    from reef import artifact_exports

    original = asyncio.create_subprocess_exec
    children = []
    started = asyncio.Event()

    async def record(*args, **kwargs):
        """Capture only the child this test starts."""
        child = await original(*args, **kwargs)
        children.append(child)
        started.set()
        return child

    monkeypatch.setattr(artifact_exports.asyncio, "create_subprocess_exec", record)
    task = asyncio.create_task(
        artifact_exports.render_export("markdown", MARKDOWN * 500, "Cancel", "pdf")
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert children[0].returncode is not None
    assert not artifact_exports._active


def test_image_has_a_separate_unprivileged_exporter():
    """Reader cleanup cannot kill an export, and the child never needs root."""
    from test_docker_context import _commands

    assert ["groupadd", "--system", "--gid", "48272", "exporter"] in _commands()
    assert [
        "useradd",
        "--system",
        "--uid",
        "48272",
        "--gid",
        "48272",
        "--no-create-home",
        "--shell",
        "/usr/sbin/nologin",
        "exporter",
    ] in _commands()


async def test_source_export_keeps_one_hundred_thousand_unicode_characters():
    """The limit counts characters, including four-byte Unicode, not JSON escapes."""
    from reef.artifact_exports import render_export

    source = "🐟" * 100_000
    result = await render_export("markdown", source, "Unicode", "source")
    assert result.data == source.encode()
