"""Publishing checks use temporary content and ASGI only, with no database.

Run independently of the database suite with:
uv run python -m unittest discover -s tests/publishing -v
The normal pytest run discovers these tests too.
"""

import hashlib
import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx
from fastmcp import FastMCP
from pypdf import PdfReader

from reef.config import get_settings
from reef.web.static import register_static_routes

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "build_publications", ROOT / "scripts/build_publications.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
MCP = FastMCP("Publication route test")
register_static_routes(MCP)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / "content", self.root / "content")
        shutil.copytree(ROOT / "site", self.root / "site")

    def records(self):
        return json.loads((self.root / "content/publications/pages.json").read_text())

    def save(self, records):
        (self.root / "content/publications/pages.json").write_text(json.dumps(records))

    def test_committed_outputs_are_current(self):
        self.assertEqual(builder.build(ROOT, check=True), [])

    def test_build_is_deterministic_and_drafts_never_ship(self):
        records = self.records()
        records.append(
            {
                "section": "guides",
                "slug": "unreviewed-draft",
                "status": "draft",
                "title": "Private draft marker",
            }
        )
        self.save(records)
        builder.build(self.root)
        self.assertEqual(builder.build(self.root, check=True), [])
        combined = "".join(
            file.read_text()
            for file in (self.root / "site/publications").rglob("*.*")
            if file.suffix in {".html", ".json"}
        )
        self.assertNotIn("Private draft marker", combined)
        self.assertNotIn("unreviewed-draft", combined)

    def test_withdrawing_an_article_removes_output_and_empty_category(self):
        records = self.records()
        records[1]["status"] = "draft"
        self.save(records)
        builder.build(self.root)
        self.assertFalse(
            (
                self.root / "site/publications/comparisons/evaluate-memory-tools.html"
            ).exists()
        )
        self.assertFalse(
            (self.root / "site/publications/comparisons/index.html").exists()
        )
        self.assertNotIn("/comparisons/", (self.root / "site/sitemap.xml").read_text())

    def test_missing_sample_stops_article_build(self):
        (self.root / "site/publications/samples/lantern-practice.pdf").unlink()
        with self.assertRaisesRegex(ValueError, "Unavailable public sample"):
            builder.build(self.root)

    def test_bad_metadata_fails_before_writing(self):
        for field, value in [
            ("entry", "private-title"),
            ("reviewer", ""),
            ("verified_on", "2999-01-01"),
            ("body", "../../README.md"),
            ("sources", []),
            ("slug", "../private"),
        ]:
            records = json.loads((ROOT / "content/publications/pages.json").read_text())
            records[0][field] = value
            self.save(records)
            with self.subTest(field=field), self.assertRaises((ValueError, KeyError)):
                builder.build(self.root)

    def test_broken_links_anchors_and_images_stop_a_build(self):
        source = self.root / "content/publications/check-an-answer.md"
        original = source.read_text()
        for bad in [
            "[broken](/guides/missing)",
            "[broken](/docs#missing)",
            "![](/site/og-card.png)",
            "[private](/app/connect?entry=private-filename)",
        ]:
            source.write_text(original + "\n" + bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                builder.build(self.root)

    def test_sitemap_routes_and_private_exclusion(self):
        routes = json.loads((ROOT / "site/publications/routes.json").read_text())
        xml = ElementTree.fromstring((ROOT / "site/sitemap.xml").read_text())
        urls = {node.text for node in xml.findall("{*}url/{*}loc")}
        self.assertEqual(
            urls, {builder.ORIGIN + path for path in (*builder.BASE_PATHS, *routes)}
        )
        self.assertFalse(
            any(
                re.search(r"/(app|api|s|a)(/|$|\?)", urlsplit(url).path) for url in urls
            )
        )
        self.assertIn(
            'name="robots" content="noindex, follow"',
            (ROOT / "frontend/index.html").read_text(),
        )
        for route, filename in routes.items():
            html = (ROOT / "site" / filename).read_text()
            self.assertEqual(html.count('<link rel="canonical"'), 1)
            self.assertIn(f'href="{builder.ORIGIN}{route}"', html)
            self.assertEqual(html.count("<h1>"), 1)
            self.assertNotIn(
                '<script type="application/ld+json">', html
            )  # No invented review ratings.

    def test_entry_vocabulary_matches_activation_helper(self):
        self.assertEqual(
            builder.action_path("example-trip"), "/app/example-trip?entry=example-trip"
        )
        source = (ROOT / "frontend/src/activationEntry.ts").read_text()
        tokens = re.search(
            r"ENTRY_TOKENS = \[(.*?)\] as const", source, re.DOTALL
        ).group(1)
        self.assertEqual(builder.ENTRIES, set(re.findall(r'"([a-z-]+)"', tokens)))


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.site = Path(self.tmp.name) / "site"
        shutil.copytree(ROOT / "site", self.site)
        self.settings = patch.object(get_settings().web, "site_dir", str(self.site))
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=MCP.http_app()),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_launch_article_discovery_handoff_and_withdrawal(self):
        route = "/guides/introducing-reef"
        response = await self.client.get(route)
        self.assertEqual(response.status_code, 200)
        self.assertIn('href="/app/connect?entry=home"', response.text)
        self.assertIn('href="/guides/pdf-later-answer"', response.text)
        self.assertIn("Signing up, saving a file", response.text)
        self.assertIn(route, (await self.client.get("/guides")).text)
        self.assertIn(
            "https://reefwith.me" + route, (self.site / "sitemap.xml").read_text()
        )
        inventory = self.site / "publications/routes.json"
        routes = json.loads(inventory.read_text())
        routes.pop(route)
        inventory.write_text(json.dumps(routes))
        self.assertEqual((await self.client.get(route)).status_code, 404)
        self.assertEqual(
            (
                await self.client.get("/site/publications/guides/introducing-reef.html")
            ).status_code,
            404,
        )

    async def test_pages_are_real_html_with_stable_canonical_redirects(self):
        routes = json.loads((self.site / "publications/routes.json").read_text())
        for route, filename in routes.items():
            with self.subTest(route=route):
                response = await self.client.get(route)
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/html", response.headers["content-type"])
                self.assertEqual(response.headers["cache-control"], "no-cache")
                self.assertIn("<h1>", response.text)
                for alias in (route + "/", "/site/" + filename):
                    redirect = await self.client.get(alias)
                    self.assertEqual(redirect.status_code, 301)
                    self.assertEqual(redirect.headers["location"], route)

    async def test_only_reviewed_synthetic_sample_downloads_and_is_not_indexed(self):
        path = "/guides/samples/lantern-practice.pdf"
        response = await self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertEqual(response.headers["x-robots-tag"], "noindex")
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertEqual(
            response.headers["content-disposition"],
            'attachment; filename="reef-lantern-practice.pdf"',
        )
        self.assertEqual(
            hashlib.sha256(response.content).hexdigest(),
            "5bc18d84fab886ea32917d2c8d046d96dfa1e51eb6028ed6d7398e5e269da9ad",
        )
        pdf = PdfReader(BytesIO(response.content))
        self.assertEqual(len(pdf.pages), 2)
        self.assertEqual(pdf.metadata.author, "Reef documentation synthetic fixture")
        self.assertEqual(pdf.metadata.title, "Lantern practice manual - synthetic")
        self.assertFalse(pdf.attachments)
        self.assertFalse({"/OpenAction", "/AA", "/Names"} & pdf.trailer["/Root"].keys())
        for page in pdf.pages:
            self.assertNotIn("/Annots", page)
            self.assertIn("synthetic", page.extract_text().lower())
        self.assertNotIn(path, (self.site / "sitemap.xml").read_text())
        alias = await self.client.get("/site/publications/samples/lantern-practice.pdf")
        self.assertEqual(alias.status_code, 301)
        self.assertEqual(alias.headers["location"], path)
        (self.site / "publications/samples/unreviewed.pdf").write_bytes(
            response.content
        )
        for denied in (
            "/guides/samples/",
            "/guides/samples/unreviewed.pdf",
            "/site/publications/samples/unreviewed.pdf",
            "/guides/samples/%2e%2e/%2e%2e/docs/content-wave/fixtures/lantern-scanned.pdf",
        ):
            self.assertEqual((await self.client.get(denied)).status_code, 404)
        # Withdrawing the article also withdraws the explicit sample and raw alias.
        routes_file = self.site / "publications/routes.json"
        routes = json.loads(routes_file.read_text())
        routes.pop("/guides/pdf-later-answer")
        routes_file.write_text(json.dumps(routes))
        self.assertEqual((await self.client.get(path)).status_code, 404)
        self.assertEqual(
            (
                await self.client.get("/site/publications/samples/lantern-practice.pdf")
            ).status_code,
            404,
        )

    async def test_sample_symlink_cannot_escape_the_site(self):
        sample = self.site / "publications/samples/lantern-practice.pdf"
        sample.unlink()
        outside = Path(self.tmp.name) / "private.pdf"
        outside.write_bytes(b"not public")
        sample.symlink_to(outside)
        self.assertEqual(
            (await self.client.get("/guides/samples/lantern-practice.pdf")).status_code,
            404,
        )

    async def test_unknown_draft_and_source_routes_are_not_public(self):
        for path in (
            "/guides/missing",
            "/comparisons/missing",
            "/guides/../../content/publications/pages.json",
            "/site/publications/routes.json",
            "/site/publications/guides/draft.html",
            "/content/publications/pages.json",
        ):
            with self.subTest(path=path):
                self.assertEqual((await self.client.get(path)).status_code, 404)

    async def test_practical_drafts_and_local_evidence_assets_are_not_served(self):
        records = json.loads((ROOT / "content/publications/pages.json").read_text())
        paths = []
        for page in records:
            if page["status"] == "draft":
                paths.extend(
                    [
                        f"/{page['section']}/{page['slug']}",
                        f"/site/publications/{page['section']}/{page['slug']}.html",
                        f"/content/publications/{page['body']}",
                    ]
                )
        for folder in ("assets", "fixtures", "evidence"):
            for file in (ROOT / "docs/content-wave" / folder).iterdir():
                paths.extend(
                    [
                        f"/docs/content-wave/{folder}/{file.name}",
                        f"/site/docs/content-wave/{folder}/{file.name}",
                    ]
                )
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual((await self.client.get(path)).status_code, 404)

    async def test_unlisted_files_and_poisoned_manifest_fail_closed(self):
        (self.site / "publications/guides/draft.html").write_text("Never public")
        self.assertEqual((await self.client.get("/guides/draft")).status_code, 404)
        self.assertEqual(
            (await self.client.get("/site/publications/guides/draft.html")).status_code,
            404,
        )
        self.assertEqual(
            (
                await self.client.get("/site/%2e/publications/guides/draft.html")
            ).status_code,
            404,
        )
        (self.site / "alias").symlink_to(
            self.site / "publications", target_is_directory=True
        )
        self.assertEqual(
            (await self.client.get("/site/alias/guides/draft.html")).status_code, 404
        )
        (self.site / "publications/routes.json").write_text(
            json.dumps({"/guides/leak": "../secret.html"})
        )
        self.assertEqual((await self.client.get("/guides/leak")).status_code, 404)

    async def test_missing_manifest_and_symlink_escape_are_404(self):
        page = self.site / "publications/guides/check-an-answer.html"
        page.unlink()
        outside = Path(self.tmp.name) / "secret.html"
        outside.write_text("Never public")
        page.symlink_to(outside)
        self.assertEqual(
            (await self.client.get("/guides/check-an-answer")).status_code, 404
        )
        (self.site / "publications/routes.json").unlink()
        self.assertEqual((await self.client.get("/guides")).status_code, 404)
